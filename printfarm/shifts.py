"""Shift calendar: workdays Mon-Fri 8-17 h, excluding public holidays of Lower Saxony."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import holidays


class ShiftCalendar:
    def __init__(self, shift_start_hour: int = 8, shift_end_hour: int = 17):
        self._start = time(shift_start_hour, 0)
        self._end = time(shift_end_hour, 0)
        self._hol: dict[int, holidays.HolidayBase] = {}

    def _is_holiday(self, d: date) -> bool:
        cal = self._hol.get(d.year)
        if cal is None:
            cal = holidays.country_holidays("DE", subdiv="NI", years=d.year)
            self._hol[d.year] = cal
        return d in cal

    def is_workday(self, d: date) -> bool:
        return d.weekday() < 5 and not self._is_holiday(d)

    def in_shift(self, now: datetime) -> bool:
        return self.is_workday(now.date()) and self._start <= now.time() <= self._end

    def minutes_to_next_shift(self, now: datetime, printer_id: int = 0) -> int:
        """Minutes until the next shift starts (8:00 + a small deterministic offset)."""
        day = now.date()
        if now.time() >= self._start:
            day += timedelta(days=1)
        while not self.is_workday(day):
            day += timedelta(days=1)
        # deterministic per day/printer -> independent of the policy being simulated
        offset = (day.toordinal() * 7919 + printer_id * 31) % 60
        start = datetime.combine(day, time(self._start.hour, offset))
        return max(1, int((start - now).total_seconds() // 60))
