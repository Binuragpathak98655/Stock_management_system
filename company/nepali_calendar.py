"""Bikram Sambat (BS) <-> Gregorian (AD) date conversion.

The BS calendar is a solar calendar where every month can have 29-32 days
and the layout is published yearly by the Government of Nepal. Conversion
is done with a lookup table of month lengths per BS year, anchored at
BS 2000-01-01 == AD 1943-04-14.

Month lengths for 2081-2084 have been corrected against the officially
published calendars (the widely-copied "codesansar" table is off by one
day for those years). Years after 2084 use the standard published
projection and should be reviewed when the government publishes the
official calendar.
"""
from datetime import date, timedelta

# (BS year, days in Baisakh..Chaitra)
MONTH_LENGTHS = {
    2000: (30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2001: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2002: (31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30),
    2003: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31),
    2004: (30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2005: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2006: (31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30),
    2007: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31),
    2008: (31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31),
    2009: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2010: (31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30),
    2011: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31),
    2012: (31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30),
    2013: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2014: (31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30),
    2015: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31),
    2016: (31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30),
    2017: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2018: (31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30),
    2019: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2020: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2021: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2022: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2023: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2024: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2025: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2026: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2027: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2028: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2029: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2030: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2031: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2032: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2033: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2034: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2035: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2036: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2037: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2038: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2039: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2040: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2041: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2042: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2043: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2044: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2045: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2046: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2047: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2048: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2049: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2050: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2051: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2052: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2053: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2054: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2055: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2056: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2057: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2058: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2059: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2060: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2061: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2062: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2063: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2064: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2065: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2066: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2067: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2068: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2069: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2070: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2071: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2072: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2073: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2074: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2075: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2076: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2077: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2078: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2079: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2080: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    # Corrected against officially published calendars (codesansar is off by a day):
    2081: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 31),  # 366 days; Chaitra 31 = AD 2025-04-13
    2082: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),  # Shrawan 1 = AD 2025-07-17
    2083: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),  # Shrawan 31 = AD 2026-08-16
    2084: (31, 31, 32, 31, 31, 31, 30, 30, 29, 30, 30, 30),  # Ashwin 3 = AD 2027-09-19
    # Projected (published estimates; review when official calendars are released):
    2085: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2086: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2087: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2088: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2089: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2090: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2091: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
    2092: (31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30),
    2093: (31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30),
    2094: (31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30),
    2095: (31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31),
}

BS_START_YEAR = min(MONTH_LENGTHS)
BS_END_YEAR = max(MONTH_LENGTHS)

# BS 2000-01-01 (Baisakh 1, 2000) == AD 1943-04-14
ANCHOR_BS_YEAR = 2000
ANCHOR_AD_DATE = date(1943, 4, 14)

MONTH_NAMES = [
    "Baisakh",
    "Jestha",
    "Ashadh",
    "Shrawan",
    "Bhadra",
    "Ashwin",
    "Kartik",
    "Mangsir",
    "Poush",
    "Magh",
    "Falgun",
    "Chaitra",
]

MONTH_NAMES_NEPALI = [
    "बैशाख",
    "जेठ",
    "असार",
    "साउन",
    "भदौ",
    "असोज",
    "कार्तिक",
    "मंसिर",
    "पुस",
    "माघ",
    "फागुन",
    "चैत",
]

WEEKDAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def _days_in_bs_year(year):
    return sum(MONTH_LENGTHS[year])


def _days_in_bs_month(year, month):
    return MONTH_LENGTHS[year][month - 1]


def _days_before_bs_date(year, month, day):
    """Total days from BS anchor (year 2000, month 1, day 1) up to but not including (year, month, day)."""
    days = 0
    for y in range(ANCHOR_BS_YEAR, year):
        days += _days_in_bs_year(y)
    for m in range(1, month):
        days += _days_in_bs_month(year, m)
    days += day - 1
    return days


def _bs_date_from_days(days):
    """BS date for `days` elapsed since BS anchor day 0 (2000-01-01)."""
    year = ANCHOR_BS_YEAR
    while days >= _days_in_bs_year(year):
        days -= _days_in_bs_year(year)
        year += 1
    for month in range(1, 13):
        dm = _days_in_bs_month(year, month)
        if days < dm:
            return (year, month, days + 1)
        days -= dm
    raise ValueError(f"Date out of range for BS year {year}.")


def bs_to_ad(year, month, day):
    """Convert BS date (year, month, day) to an AD datetime.date."""
    if year not in MONTH_LENGTHS:
        raise ValueError(f"BS year {year} is outside the supported range {BS_START_YEAR}-{BS_END_YEAR}.")
    if not 1 <= month <= 12:
        raise ValueError(f"BS month must be between 1 and 12 (got {month}).")
    if not 1 <= day <= _days_in_bs_month(year, month):
        raise ValueError(f"BS day {day} is invalid for {MONTH_NAMES[month - 1]} {year} (max {_days_in_bs_month(year, month)}).")
    return ANCHOR_AD_DATE + timedelta(days=_days_before_bs_date(year, month, day))


def ad_to_bs(ad_date):
    """Convert an AD datetime.date to a (year, month, day) tuple in BS."""
    days = (ad_date - ANCHOR_AD_DATE).days
    if days < 0:
        raise ValueError(f"AD date {ad_date} is before the supported range (BS {BS_START_YEAR}-01-01).")
    return _bs_date_from_days(days)


def today_bs():
    """Today's date as a (year, month, day) BS tuple."""
    from django.utils import timezone

    return ad_to_bs(timezone.localdate())


def bs_to_str(year, month, day, separator="-"):
    return f"{year:04d}{separator}{month:02d}{separator}{day:02d}"


def bs_date_to_str(bs_date, separator="-"):
    """bs_date may be a tuple (y, m, d) or a 'YYYY-MM-DD' string."""
    if isinstance(bs_date, str):
        return bs_date
    return bs_to_str(*bs_date, separator=separator)


def parse_bs_date(value):
    """Parse 'YYYY-MM-DD' (or 'YYYY-MM-DD' with any separator) into a BS (y, m, d) tuple."""
    if isinstance(value, (tuple, list)):
        year, month, day = (int(v) for v in value)
    else:
        parts = str(value).strip().replace("/", "-").replace(".", "-").split("-")
        if len(parts) != 3:
            raise ValueError(f"Invalid BS date '{value}'. Use YYYY-MM-DD.")
        year, month, day = (int(p) for p in parts)
    if year not in MONTH_LENGTHS:
        raise ValueError(f"BS year {year} is outside the supported range {BS_START_YEAR}-{BS_END_YEAR}.")
    if not 1 <= month <= 12:
        raise ValueError("BS month must be between 1 and 12.")
    if not 1 <= day <= _days_in_bs_month(year, month):
        raise ValueError(
            f"BS day {day} is invalid for {MONTH_NAMES[month - 1]} {year} (max {_days_in_bs_month(year, month)})."
        )
    return (year, month, day)


def bs_month_name(month, nepal=False):
    names = MONTH_NAMES_NEPALI if nepal else MONTH_NAMES
    return names[month - 1] if 1 <= month <= 12 else ""


def format_bs(bs_date, nepal=False, weekday=False):
    """Human display: '1 Baisakh 2082' (optionally with Nepali month name and weekday)."""
    year, month, day = bs_date
    text = f"{day} {bs_month_name(month, nepal)} {year}"
    if weekday:
        ad = bs_to_ad(*bs_date)
        text += f", {WEEKDAY_NAMES[ad.weekday()]}"
    return text


def format_bs_display(value, nepal=False):
    """Accept a tuple or a 'YYYY-MM-DD' string and format it for display."""
    if isinstance(value, str) and value:
        try:
            value = parse_bs_date(value)
        except ValueError:
            return value
    if value:
        return format_bs(value, nepal=nepal)
    return ""