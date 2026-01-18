from __future__ import annotations
import datetime as dt

def iso_utc_now() -> str:
    return dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat().replace("+00:00", "Z")

def iso_to_int(iso_str: str) -> int:
    try:
        # Check if already int/float string
        return int(float(iso_str))
    except (ValueError, TypeError):
        pass
    if not iso_str: return 0
    s = iso_str.replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
        return int(d.timestamp())
    except Exception:
        return 0

def timestamp_now() -> int:
    return int(dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).timestamp())
