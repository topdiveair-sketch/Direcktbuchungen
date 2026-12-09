"""Opt-in cloud calendar authority. No writes, no automatic cutover."""
import hashlib
import json
import time
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

REQUIRED = {"booking_ical", "beds24_ical", "airbnb_ical"}
ROOM = "Bachblick"

def read_cloud(conn, sources, now=None, today=None):
    now = time.time() if now is None else now
    today = datetime.now(ZoneInfo("Europe/Vienna")).date() if today is None else today
    horizon = today + timedelta(days=365)
    configured = {source: hashlib.sha256(url.encode()).hexdigest()
                  for source, label, url in sources}
    if not REQUIRED.issubset(configured):
        raise ValueError("required_provider_missing")
    states = {r[0]:r[1:] for r in conn.execute(
        "SELECT source,fingerprint,last_success,error FROM calendar_fetch_state WHERE room=?", (ROOM,))}
    for source, fingerprint in configured.items():
        state = states.get(source)
        if not state or state[0] != fingerprint or not state[1] or not 0 <= now-state[1] <= 1800 or state[2]:
            raise ValueError("provider_not_confirmed")
    # Keep every last authenticated OS block until explicitly migrated/reconciled.
    row = conn.execute("SELECT payload,captured FROM zab_os_occupancy WHERE id=1").fetchone()
    if not row:
        raise ValueError("missing_migration_baseline")
    payload = json.loads(row[0])
    if payload.get("complete") is not True or payload.get("room") != ROOM:
        raise ValueError("invalid_migration_baseline")
    start = date.fromisoformat(payload["coverage_start"])
    end = date.fromisoformat(payload["coverage_end"])
    if not start <= today < end or end != start + timedelta(days=365):
        raise ValueError("baseline_outside_coverage")
    horizon = min(horizon, end)
    blocked = set()
    for day in payload["blocked_nights"]:
        parsed = date.fromisoformat(day)
        if not start <= parsed < end:
            raise ValueError("invalid_baseline_day")
        if today <= parsed < horizon:
            blocked.add(day)
    for sql in (
        "SELECT arrival,departure FROM bookings WHERE room=? AND status IN ('pending','confirmed')",
        "SELECT start_date,end_date FROM external_blocks WHERE room=?",
        "SELECT start_date,end_date FROM zab_master_blocks WHERE room=?",
    ):
        for a,b in conn.execute(sql,(ROOM,)):
            a,b = date.fromisoformat(a),date.fromisoformat(b)
            if b <= a:
                raise ValueError("invalid_server_interval")
            current = max(a,today)
            while current < min(b,horizon):
                blocked.add(current.isoformat())
                current += timedelta(days=1)
    blocked.update(r[0] for r in conn.execute(
        "SELECT day FROM central_overrides WHERE room=? AND availability=0 AND day>=? AND day<?",
        (ROOM,today.isoformat(),horizon.isoformat())))
    # Channel-specific controls remain mandatory in the existing final master guard.
    return dict(room=ROOM,complete=True,coverage_start=today.isoformat(),
                coverage_end=horizon.isoformat(),blocked_nights=sorted(blocked),
                captured_at=datetime.fromtimestamp(min(states[s][1] for s in configured),timezone.utc).isoformat(),
                source="Railway HYBRID Kalender")
