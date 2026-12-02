"""Bilingual text and numbers as Maré writes them.

Portuguese: decimal comma, a non-breaking space as thousands separator from five
digits; English: decimal point, comma separators from four digits. Negatives take
the minus sign (−), as the pieces do.
"""

import math

NBSP = " "
MINUS = "−"


def T(pt: str, en: str) -> dict:
    """A text in both languages."""
    if not isinstance(pt, str) or not isinstance(en, str) or not pt.strip() or not en.strip():
        raise ValueError(f"T needs two non-empty strings, got {pt!r}, {en!r}")
    return {"pt": pt, "en": en}


def _digits(v: float, digits: int, lang: str) -> str:
    s = f"{abs(v):,.{digits}f}"  # 12,345.6
    whole, _, frac = s.partition(".")
    plain = whole.replace(",", "")
    if lang == "pt":
        whole = whole.replace(",", NBSP) if len(plain) >= 5 else plain
        return whole + ("," + frac if frac else "")
    whole = whole if len(plain) >= 4 else plain
    return whole + ("." + frac if frac else "")


UNITS = {
    None: ("{n}", "{n}"),
    "%": ("{n}%", "{n}%"),
    "pp": ("{n} p.p.", "{n} pp"),
    "€": ("{n} €", "€{n}"),
    "M€": ("{n} M€", "€{n}m"),
    "mM€": ("{n} mil M€", "€{n}bn"),
    "x": ("{n}×", "{n}×"),
}


def fmt(v: float, digits: int = 0, unit=None, sign: bool = False) -> dict:
    """A number in both languages. unit: one of UNITS's keys, or T(pt, en) for a word after it."""
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"fmt needs a finite number, got {v!r}")
    v = round(float(v), digits)
    if v == 0:
        v = 0.0  # no "−0"
    out = {}
    for lang in ("pt", "en"):
        n = _digits(v, digits, lang)
        n = (MINUS if v < 0 else "+" if sign and v > 0 else "") + n
        if isinstance(unit, dict):
            out[lang] = f"{n} {unit[lang]}"
        else:
            if unit not in UNITS:
                raise ValueError(f"unit {unit!r} is not one of {list(UNITS)} or a T(pt, en)")
            tmpl = UNITS[unit][0 if lang == "pt" else 1]
            if lang == "en" and tmpl.startswith("€") and n.startswith((MINUS, "+")):
                out[lang] = n[0] + tmpl.format(n=n[1:])  # −€7.5
            else:
                out[lang] = tmpl.format(n=n)
    return out


def year(v: float) -> dict:
    """A year as a tick label: no separators."""
    return {"pt": str(int(v)), "en": str(int(v))}
