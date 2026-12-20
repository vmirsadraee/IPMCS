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