from datetime import datetime, date, timedelta
from persiantools.jdatetime import JalaliDate


def gregorian_to_jalali(value: date | datetime):
    """
    Convert Gregorian date/datetime to Jalali date.
    """

    if isinstance(value, datetime):
        return JalaliDate(value.date())

    return JalaliDate(value)


def jalali_to_gregorian(
    year: int,
    month: int,
    day: int
) -> date:
    """
    Convert Jalali date to Gregorian date.
    """

    jalali_date = JalaliDate(year, month, day)

    return jalali_date.to_gregorian()


def format_gregorian(value: date | datetime) -> str:
    """
    Format Gregorian date for display.
    """

    if isinstance(value, datetime):
        value = value.date()

    return value.strftime("%Y-%m-%d")


def format_jalali(value: date | datetime) -> str:
    """
    Format Jalali date for display.
    """

    jalali_date = gregorian_to_jalali(value)

    return (
        f"{jalali_date.year:04d}-"
        f"{jalali_date.month:02d}-"
        f"{jalali_date.day:02d}"
    )
# =========================================
# Simple Project Working Calendar
# Monday = 0 ... Sunday = 6
# =========================================

DEFAULT_WORKING_WEEKDAYS = (0, 1, 2, 3, 5, 6)


def _validate_working_weekdays(working_weekdays):
    days = frozenset(working_weekdays)

    if not days or any(
        type(day) is not int or not 0 <= day <= 6
        for day in days
    ):
        raise ValueError(
            "Working weekdays must contain days from 0 to 6."
        )

    return days


def is_working_day(
    value: date,
    working_weekdays=DEFAULT_WORKING_WEEKDAYS,
) -> bool:

    days = _validate_working_weekdays(working_weekdays)

    return value.weekday() in days


def calculate_finish_date(
    start_date: date,
    duration: int,
    working_weekdays=DEFAULT_WORKING_WEEKDAYS,
) -> date:

    if type(duration) is not int or duration < 1:
        raise ValueError("Duration must be a positive integer.")

    days = _validate_working_weekdays(working_weekdays)

    current_date = start_date
    remaining = duration

    while True:
        if current_date.weekday() in days:
            remaining -= 1

            if remaining == 0:
                return current_date

        current_date += timedelta(days=1)


# =========================================
# Relative working-day schedule reference
# =========================================

def date_from_working_day_offset(
    project_start: date,
    day_offset: int,
    working_weekdays=DEFAULT_WORKING_WEEKDAYS,
) -> date:
    """Map zero-based working-day offsets to calendar dates.

    Day 0 is the first working day on or after the project start.
    The actual project start date itself is never changed.
    """
    if type(day_offset) is not int or day_offset < 0:
        raise ValueError("Day offset must be a non-negative integer.")

    days = _validate_working_weekdays(working_weekdays)

    current = project_start
    while current.weekday() not in days:
        current += timedelta(days=1)

    # Skip complete working weeks rather than looping over every day.
    weeks, remaining = divmod(day_offset, len(days))
    current += timedelta(days=weeks * 7)

    while remaining:
        current += timedelta(days=1)
        if current.weekday() in days:
            remaining -= 1

    return current


def working_day_offset_from_date(
    project_start: date,
    calendar_date: date,
    working_weekdays=DEFAULT_WORKING_WEEKDAYS,
) -> int:
    """Inverse of date_from_working_day_offset for valid working dates.

    A non-working target or a target before project start has no offset.
    Do not silently round such input to a different calendar date.
    """
    days = _validate_working_weekdays(working_weekdays)
    elapsed = (calendar_date - project_start).days

    if elapsed < 0 or calendar_date.weekday() not in days:
        raise ValueError("Date must be a working day on or after project start.")

    weeks, remaining = divmod(elapsed, 7)
    return weeks * len(days) + sum(
        (project_start.weekday() + index) % 7 in days
        for index in range(remaining)
    )


def project_day_from_planned_date(
    project_start: date | None,
    planned_date: date | str | None,
) -> int | None:
    """Read-only projection of a stored calendar date onto the simple calendar.

    Missing reference/dates, non-working targets and dates before the
    reference have no valid offset. Do not shift dates or mutate a task.
    Use the same default working week as calculate_finish_date; custom
    calendars and holiday exceptions are not yet active.
    """
    if project_start is None or planned_date is None:
        return None

    try:
        if isinstance(planned_date, str):
            planned_date = date.fromisoformat(planned_date)
        return working_day_offset_from_date(project_start, planned_date)
    except ValueError:
        return None


def count_working_days(
    start: date,
    finish: date,
    working_weekdays=DEFAULT_WORKING_WEEKDAYS,
) -> int:
    """Inclusive working-day span, not the sum of overlapping activities."""
    days = _validate_working_weekdays(working_weekdays)
    if finish < start:
        raise ValueError("Finish cannot precede start.")
    weeks, remaining = divmod((finish - start).days + 1, 7)
    return weeks * len(days) + sum(
        (start.weekday() + index) % 7 in days
        for index in range(remaining)
    )
