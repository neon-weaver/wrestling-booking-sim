"""
date_utils.py
──────────────
Small date-arithmetic helper. No third-party dependency (no dateutil) --
calendar-month addition with day clamping is simple enough to write by hand.
"""

import calendar
from datetime import date


def add_months(d: date, months: int) -> date:
    """Adds calendar months to a date, clamping the day if the target month
    is shorter (e.g. Jan 31 + 1 month -> Feb 28/29, not an overflow into March)."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)
