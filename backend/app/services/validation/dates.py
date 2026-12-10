from dataclasses import dataclass
from datetime import date
import re

MONTHS: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


@dataclass
class ParsedDate:
    iso_date: date | None
    raw: str
    ambiguous: bool = False
    learned_convention: str | None = None
    reason: str | None = None


def _valid_date(y: int, m: int, d: int) -> date | None:
    if y < 1900 or y > 2100:
        return None
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(raw: str | None, convention: str | None = None) -> ParsedDate:
    if not raw or not raw.strip():
        return ParsedDate(iso_date=None, raw=raw or "", reason="unparseable")
    s = raw.strip()

    # ISO: YYYY-MM-DD
    m_iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m_iso:
        dt = _valid_date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        if not dt:
            return ParsedDate(iso_date=None, raw=s, reason="out_of_range")
        return ParsedDate(iso_date=dt, raw=s, learned_convention="ISO")

    # Named month: "March 14, 2026" or "14 Mar 2026"
    m_named1 = re.search(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b", s)
    if m_named1:
        mo = MONTHS.get(m_named1.group(1).lower())
        if mo:
            dt = _valid_date(int(m_named1.group(3)), mo, int(m_named1.group(2)))
            if dt:
                return ParsedDate(iso_date=dt, raw=s)

    m_named2 = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9}),?\s+(\d{4})\b", s)
    if m_named2:
        mo = MONTHS.get(m_named2.group(2).lower())
        if mo:
            dt = _valid_date(int(m_named2.group(3)), mo, int(m_named2.group(1)))
            if dt:
                return ParsedDate(iso_date=dt, raw=s)

    # Numeric slash/dot/dash: DD/MM/YYYY or MM/DD/YYYY
    m_num = re.search(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b", s)
    if m_num:
        a = int(m_num.group(1))
        b = int(m_num.group(2))
        y = int(m_num.group(3))
        if y < 100:
            y += 2000 if y < 50 else 1900

        if a > 12 and b <= 12:
            dt = _valid_date(y, b, a)
            if not dt:
                return ParsedDate(iso_date=None, raw=s, reason="out_of_range")
            return ParsedDate(iso_date=dt, raw=s, learned_convention="DMY")
        if b > 12 and a <= 12:
            dt = _valid_date(y, a, b)
            if not dt:
                return ParsedDate(iso_date=None, raw=s, reason="out_of_range")
            return ParsedDate(iso_date=dt, raw=s, learned_convention="MDY")

        if convention == "DMY":
            dt = _valid_date(y, b, a)
            return ParsedDate(iso_date=dt, raw=s, ambiguous=True, reason=None if dt else "out_of_range")
        if convention in {"MDY", "ISO"}:
            dt = _valid_date(y, a, b)
            return ParsedDate(iso_date=dt, raw=s, ambiguous=True, reason=None if dt else "out_of_range")
        return ParsedDate(iso_date=None, raw=s, ambiguous=True, reason="ambiguous_no_convention")

    return ParsedDate(iso_date=None, raw=s, reason="unparseable")


def check_date_sanity(dt: date, birth_date: date | None = None) -> tuple[bool, str | None]:
    today = date.today()
    if dt > today:
        return False, "future"
    if birth_date and dt < birth_date:
        return False, "before_birth"
    return True, None
