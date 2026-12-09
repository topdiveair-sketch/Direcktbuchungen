"""Read-only cutover audit. Never authorizes bookings or changes database rows."""
from datetime import date, timedelta
import json

def audit(conn, today, required_sources, now):
    end = today + timedelta(days=365)
    def expand(rows):
        result = set()
        for start, stop in rows:
            a, b = date.fromisoformat(start), date.fromisoformat(stop)
            if b <= a:
                raise ValueError("invalid interval")
            for i in range(max(0, (min(b,end)-max(a,today)).days)):
                result.add((max(a,today)+timedelta(days=i)).isoformat())
        return result
    cloud = set()
    for sql in (
        "SELECT arrival,departure FROM bookings WHERE room=? AND status IN ('pending','confirmed')",
        "SELECT start_date,end_date FROM external_blocks WHERE room=?",
        "SELECT start_date,end_date FROM zab_master_blocks WHERE room=?",
    ):
        cloud |= expand(conn.execute(sql, ("Bachblick",)).fetchall())
    cloud |= {r[0] for r in conn.execute(
        "SELECT day FROM central_overrides WHERE room=? AND availability=0 AND day>=? AND day<?",
        ("Bachblick",today.isoformat(),end.isoformat()))}
    states = {r[0]:r[1:] for r in conn.execute(
        "SELECT source,last_success,error FROM calendar_fetch_state WHERE room=?",("Bachblick",))}
    bad = sorted(s for s in required_sources if s not in states or
        not states[s][0] or not 0 <= now-states[s][0] <= 1800 or states[s][1])
    row = conn.execute("SELECT payload,received,captured FROM zab_os_occupancy WHERE id=1").fetchone()
    if not row:
        return dict(status="missing_os_snapshot",provider_errors=bad,ready=False)
    payload=json.loads(row[0])
    os_nights=set(payload["blocked_nights"])
    fresh=(0 <= now-row[1] <= 180 and -30 <= now-row[2] <= 180
        and payload.get("complete") is True and payload.get("room")=="Bachblick"
        and payload.get("coverage_start")==today.isoformat()
        and payload.get("coverage_end")==end.isoformat())
    return dict(status="comparison_only", snapshot_fresh=fresh,
        provider_errors=bad, missing_on_cloud=sorted(os_nights-cloud),
        cloud_only=sorted(cloud-os_nights),ready=False,
        note="Independent channel coverage and local-only data must be verified before cutover.")
