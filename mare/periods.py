"""Periods as strings, one canonical form per frequency.

    D, W  '2026-11-20'  the observation's date
    M     '2026-10'
    Q     '2026-Q3'
    A     '2026'

`due` gives the date by which the value for the period after `p` should be out:
the end of that next period plus the series' lag in days.
"""

import calendar
import re
from datetime import date, timedelta

PT_MONTHS = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}

FORMS = {
    "D": re.compile(r"\d{4}-\d{2}-\d{2}"),
    "W": re.compile(r"\d{4}-\d{2}-\d{2}"),
    "M": re.compile(r"\d{4}-\d{2}"),
    "Q": re.compile(r"\d{4}-Q[1-4]"),
    "S": re.compile(r"\d{4}-S[12]"),  # half-years, as Eurostat writes them
    "A": re.compile(r"\d{4}"),
}


def check(p: str, freq: str) -> str:
    if not FORMS[freq].fullmatch(p):
        raise ValueError(f"period {p!r} is not in the {freq} form")
    return p


def from_date(d: str, freq: str) -> str:
    """A date string such as '2026-10-31' to the canonical period of that frequency."""
    y, m, _ = d[:10].split("-")
    if freq in ("D", "W"):
        return d[:10]
    if freq == "M":
        return f"{y}-{m}"
    if freq == "Q":
        return f"{y}-Q{(int(m) - 1) // 3 + 1}"
    if freq == "S":
        return f"{y}-S{1 if int(m) <= 6 else 2}"
    if freq == "A":
        return y
    raise ValueError(f"unknown frequency {freq!r}")


def from_ine_label(label: str, freq: str) -> str:
    """INE's Portuguese period labels: 'Outubro de 2026', '3.º Trimestre de 2026', '2026'."""
    s = label.strip().lower()
    if m := re.fullmatch(r"([a-zç]+) de (\d{4})", s):
        if m.group(1) not in PT_MONTHS:
            raise ValueError(f"unknown month in INE label {label!r}")
        p = f"{m.group(2)}-{PT_MONTHS[m.group(1)]:02d}"
    elif m := re.fullmatch(r"([1-4])\.?º trimestre de (\d{4})", s):
        p = f"{m.group(2)}-Q{m.group(1)}"
    elif re.fullmatch(r"\d{4}", s):
        p = s
    else:
        raise ValueError(f"unrecognised INE period label {label!r}")
    return check(p, freq)


def end(p: str, freq: str) -> date:
    check(p, freq)
    if freq in ("D", "W"):
        return date.fromisoformat(p)
    if freq == "M":
        y, m = int(p[:4]), int(p[5:7])
        return date(y, m, calendar.monthrange(y, m)[1])
    if freq == "Q":
        y, q = int(p[:4]), int(p[6])
        m = 3 * q
        return date(y, m, calendar.monthrange(y, m)[1])
    if freq == "S":
        return date(int(p[:4]), 6, 30) if p[6] == "1" else date(int(p[:4]), 12, 31)
    return date(int(p), 12, 31)


def next_end(p: str, freq: str) -> date:
    e = end(p, freq)
    if freq == "D":
        return e + timedelta(days=1)
    if freq == "W":
        return e + timedelta(days=7)
    if freq == "M":
        return end(from_date((e + timedelta(days=1)).isoformat(), "M"), "M")
    if freq in ("Q", "S"):
        return end(from_date((e + timedelta(days=1)).isoformat(), freq), freq)
    return date(e.year + 1, 12, 31)


def due(p: str, freq: str, lag: int) -> date:
    return next_end(p, freq) + timedelta(days=lag)
