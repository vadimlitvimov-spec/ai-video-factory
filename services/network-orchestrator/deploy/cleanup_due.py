#!/usr/bin/python3
"""Gate the daily 04:30 Moscow timer to alternate dates across month boundaries.

Owner 2026-10-12: cleanup every two days. A day-of-month /2 calendar resets
each month, so use parity of elapsed days since the owner's decision instead.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from network import common


def due(date=None):
    day = dt.date.fromisoformat(date or common.msk_date())
    return (day - dt.date(2026, 10, 12)).days % 2 == 0


if __name__ == '__main__':
    raise SystemExit(0 if due() else 1)
