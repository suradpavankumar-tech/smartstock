from datetime import datetime, timezone


def utc_now() -> datetime:
    """Returns naive UTC datetime without triggering Python 3.12+ datetime.utcnow() deprecation warnings."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
