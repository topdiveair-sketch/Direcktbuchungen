"""Authenticated, fail-closed OS occupancy snapshot. No guest or payment data."""
import hashlib
import hmac
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import jsonify, request

MAX_AGE = 180
ROOM = 'Bachblick'


def local_today():
    return datetime.now(ZoneInfo('Europe/Vienna')).date()


def validate(payload, now=None, today=None):
    now = time.time() if now is None else now
    today = local_today() if today is None else today
    if not isinstance(payload, dict) or set(payload) != {'room','publisher','captured_at','coverage_start','coverage_end','blocked_nights','complete'}:
        raise ValueError('invalid_shape')
    if payload['room'] != ROOM or payload['complete'] is not True:
        raise ValueError('incomplete')
    publisher = payload['publisher']
    if not isinstance(publisher, str) or not re.fullmatch(r'[0-9a-f]{32}', publisher):
        raise ValueError('publisher')
    captured = datetime.fromisoformat(payload['captured_at'])
    if captured.tzinfo is None or not -30 <= now - captured.timestamp() <= 90:
        raise ValueError('capture_age')
    start = date.fromisoformat(payload['coverage_start'])
    end = date.fromisoformat(payload['coverage_end'])
    if start != today or end != start + timedelta(days=365):
        raise ValueError('coverage')
    blocked = payload['blocked_nights']
    if not isinstance(blocked, list) or len(blocked) > 365 or blocked != sorted(set(blocked)):
        raise ValueError('blocked_nights')
    if any(not start <= date.fromisoformat(day) < end for day in blocked):
        raise ValueError('blocked_date')
    return captured.timestamp()


def read(conn, now=None, today=None):
    now = time.time() if now is None else now
    today = local_today() if today is None else today
    row = conn.execute('SELECT payload, received, captured FROM zab_os_occupancy WHERE id=1').fetchone()
    if not row or not 0 <= now - row[1] <= MAX_AGE or not -30 <= now - row[2] <= MAX_AGE:
        raise ValueError('snapshot_missing_or_stale')
    payload = json.loads(row[0])
    if payload['coverage_start'] != today.isoformat():
        raise ValueError('snapshot_day_changed')
    return payload


def availability(conn, arrival, departure, now=None, today=None):
    payload = read(conn, now, today)
    if not date.fromisoformat(payload['coverage_start']) <= arrival < departure <= date.fromisoformat(payload['coverage_end']):
        raise ValueError('outside_coverage')
    blocked = set(payload['blocked_nights'])
    return not any((arrival + timedelta(days=i)).isoformat() in blocked for i in range((departure-arrival).days))


def install(app, db, token_getter):
    with db() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS zab_os_occupancy (id INTEGER PRIMARY KEY CHECK(id=1), publisher TEXT NOT NULL, payload TEXT NOT NULL, captured REAL NOT NULL, received REAL NOT NULL)')

    @app.post('/api/os/calendar-snapshot')
    def os_calendar_snapshot_ingest():
        expected = token_getter() or ''
        supplied = request.headers.get('X-OS-Sync-Token', '')
        if not expected or not supplied or not hmac.compare_digest(expected.encode(), supplied.encode()):
            return jsonify(ok=False, error='unauthorized'), 401
        if request.content_length is None or request.content_length > 24000:
            return jsonify(ok=False, error='invalid_length'), 413
        payload = request.get_json(silent=True)
        now = time.time()
        try:
            captured = validate(payload, now)
        except (ValueError, TypeError, KeyError, OverflowError):
            return jsonify(ok=False, error='invalid_snapshot'), 400
        with db() as conn:
            conn.execute('BEGIN IMMEDIATE')
            previous = conn.execute('SELECT publisher,captured FROM zab_os_occupancy WHERE id=1').fetchone()
            if previous and (previous[0] != payload['publisher'] or captured <= previous[1]):
                return jsonify(ok=False, error='publisher_or_order_conflict'), 409
            conn.execute('INSERT INTO zab_os_occupancy(id,publisher,payload,captured,received) VALUES(1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,captured=excluded.captured,received=excluded.received', (payload['publisher'],json.dumps(payload,separators=(',',':')),captured,now))
        return jsonify(ok=True, count=len(payload['blocked_nights']), captured_at=payload['captured_at'])

    @app.get('/health/os-calendar-snapshot')
    def os_calendar_snapshot_health():
        try:
            with db() as conn:
                payload = read(conn)
            result = jsonify(ok=True, count=len(payload['blocked_nights']), blocked_sha256=hashlib.sha256('\n'.join(payload['blocked_nights']).encode()).hexdigest(), captured_at=payload['captured_at'], coverage_start=payload['coverage_start'], coverage_end=payload['coverage_end'])
            result.headers['Cache-Control'] = 'no-store'
            return result
        except Exception:
            result = jsonify(ok=False, error='snapshot_not_confirmed')
            result.headers['Cache-Control'] = 'no-store'
            return result, 503
