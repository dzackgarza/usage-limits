"""Server-directed HTTP request deadlines."""

from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime


def retry_after_deadline(raw: str | None, now: datetime) -> datetime | None:
    if raw is None:
        return None
    raw = raw.strip()
    try:
        if raw.isascii() and raw.isdecimal():
            retry_at = now + timedelta(seconds=int(raw))
        else:
            retry_at = parsedate_to_datetime(raw)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
    except (ValueError, OverflowError):
        return None
    return retry_at if retry_at > now else None
