from datetime import datetime, timedelta, timezone

import pytest

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def s(seconds: float) -> timedelta:
    return timedelta(seconds=seconds)
