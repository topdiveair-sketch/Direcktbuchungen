"""Read-only comparison of the public Bachblick calendar and its stored imports."""

import argparse
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


BASE_URL = "https://www.zuhauseambach-wachau.at"
ROOM = "Bachblick"
REQUIRED_PROVIDERS = {"booking_ical", "beds24_ical", "airbnb_ical"}
BLOCKED = {"booking", "direct", "pending"}
DAY_STATES = BLOCKED | {"free", "unknown"}


def fetch_json(url):
    status = None
    try:
        request = Request(url, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        with urlopen(request, timeout=12) as response:
            status = response.status
            data = json.load(response)
    except HTTPError as error:
        error.close()
        return error.code, {}
    except (OSError, ValueError):
        return status, {}
    return status, data if isinstance(data, dict) else {}


def check_calendar(calendar, import_health, snapshot, now):
    """Return definite mismatches and evidence gaps separately."""
    today = now.astimezone(ZoneInfo("Europe/Vienna")).date()
    errors = []
    warnings = []
    occupied = set()

    def retain_dates(items):
        if not isinstance(items, list):
            errors.append("Belegungsdaten fehlen oder sind ungültig.")
            return
        try:
            occupied.update(date.fromisoformat(item) for item in items)
        except (TypeError, ValueError):
            errors.append("Belegungsdaten enthalten ein ungültiges Datum.")

    if calendar.get("live") is not True:
        errors.append("Der öffentliche Kalender meldet keinen Live-Stand.")
    if import_health.get("ok") is not True:
        errors.append("Der Status der gespeicherten Importe ist nicht bestätigt.")

    providers = import_health.get("providers")
    if not isinstance(providers, list):
        providers = []
    confirmed_providers = set()
    for provider in providers:
        if not isinstance(provider, dict) or not isinstance(provider.get("source"), str):
            errors.append("Importquelle fehlt oder ist ungültig.")
            continue
        if provider.get("fresh") is not True or provider.get("error"):
            errors.append(f"Import nicht aktuell oder fehlerhaft: {provider['source']}.")
            continue
        confirmed_providers.add(provider["source"])
        retain_dates(provider.get("occupied_nights"))
    if missing := REQUIRED_PROVIDERS - confirmed_providers:
        errors.append(f"Erforderliche Importe ohne Bestätigung: {', '.join(sorted(missing))}.")
    retain_dates(import_health.get("direct_occupied_nights"))

    days = calendar.get("days")
    try:
        year, month = calendar.get("year"), calendar.get("month")
        first = date(year, month, 1)
        end = first + timedelta(days=monthrange(year, month)[1])
        if calendar.get("roomTechnical") != ROOM or not isinstance(days, dict):
            raise ValueError
    except (OverflowError, TypeError, ValueError):
        errors.append("Der Kalender enthält keinen gültigen Monat für Bachblick.")
    else:
        day = max(first, today)
        unknown = []
        mismatches = []
        while day < end:
            state = days.get(day.isoformat())
            if not isinstance(state, str) or state not in DAY_STATES or state == "unknown":
                unknown.append(day.isoformat())
            elif day in occupied and state == "free":
                mismatches.append(day.isoformat())
            day += timedelta(days=1)
        if unknown:
            errors.append(f"Künftiger Kalenderstatus ungeklärt: {', '.join(unknown)}.")
        if mismatches:
            errors.append(f"Belegung importiert und öffentlich frei: {', '.join(mismatches)}.")

    try:
        captured = datetime.fromisoformat(snapshot["captured_at"])
        snapshot_age = (now - captured).total_seconds()
        snapshot_current = snapshot.get("ok") is True and 0 <= snapshot_age <= 180
    except (KeyError, TypeError, ValueError):
        snapshot_current = False
    if not snapshot_current:
        warnings.append("Der separate Windows-Kalenderstand ist nicht aktuell bestätigt.")
    return list(dict.fromkeys(errors)), warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=BASE_URL, help="Alternativer Testserver")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    today = datetime.now(ZoneInfo("Europe/Vienna")).date()
    this_month = today.replace(day=1)
    next_month = (this_month + timedelta(days=32)).replace(day=1)

    calendars = []
    http_status = {}
    for requested in (this_month, next_month):
        query = f"room={ROOM}&year={requested.year}&month={requested.month}"
        code, calendar = fetch_json(f"{base_url}/api/calendar?{query}")
        http_status[f"calendar_{requested:%Y-%m}"] = code
        if (calendar.get("year"), calendar.get("month")) != (requested.year, requested.month):
            calendar = {}
        calendars.append(calendar)

    http_status["calendar_sync"], import_health = fetch_json(f"{base_url}/health/calendar-sync")
    http_status["windows_snapshot"], snapshot = fetch_json(f"{base_url}/health/os-calendar-snapshot")
    now = datetime.now(timezone.utc)
    errors = []
    warnings = []
    for requested, calendar in zip((this_month, next_month), calendars):
        month_errors, month_warnings = check_calendar(calendar, import_health, snapshot, now)
        errors.extend(f"{requested:%Y-%m}: {message}" for message in month_errors)
        warnings.extend(month_warnings)

    status = "kritisch" if errors else "warnung" if warnings else "ok"
    print(json.dumps({
        "status": status,
        "checked_at": now.isoformat(),
        "http_status": http_status,
        "errors": errors,
        "warnings": list(dict.fromkeys(warnings)),
        "scope": "Öffentlicher Kalender und gespeicherte Importe. "
                 "Checkout, Zahlungen und Übertragung zu Portalen ungeprüft.",
    }, ensure_ascii=False))
    return 2 if errors else 1 if warnings else 0


if __name__ == "__main__":
    raise SystemExit(main())
