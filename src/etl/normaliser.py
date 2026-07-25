"""
src/etl/normaliser.py
Sprint 1 — Day 2

Two core normalisation functions used by every loader and analytics module:
  - normalize_year()   : converts any date/year string to YYYY-MM format
  - normalize_ticker() : strips and uppercases NSE ticker symbols

All financial data from Excel files has inconsistent formats.
These functions standardise them before anything goes into the database.

Usage:
    from src.etl.normaliser import normalize_year, normalize_ticker

    normalize_year("Mar-23")       # → "2023-03"
    normalize_year("FY24")         # → "2024-03"
    normalize_year("Dec-22")       # → "2022-12"
    normalize_ticker(" tcs ")      # → "TCS"
    normalize_ticker("bajaj-auto") # → "BAJAJ-AUTO"
"""

import re
import logging
import pandas as pd

logger = logging.getLogger(__name__)

# ── Month name → zero-padded month number ─────────────────────────────────
MONTH_MAP: dict[str, str] = {
    # Abbreviations (3-letter)
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "may": "05", "jun": "06", "jul": "07", "aug": "08",
    "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    # Full names
    "january": "01", "february": "02", "march": "03",  "april": "04",
    "june":    "06", "july":     "07", "august": "08",
    "september": "09", "october": "10", "november": "11", "december": "12",
}

# Sentinel value returned when a year string cannot be parsed
PARSE_ERROR = "PARSE_ERROR"


def _expand_year(yr_str: str) -> str:
    """Convert 2-digit year string to 4-digit (e.g. '23' → '2023')."""
    if len(yr_str) == 2:
        return "20" + yr_str
    return yr_str


def normalize_year(raw) -> str:
    """
    Convert any year/date representation from source Excel files
    into the canonical format YYYY-MM used throughout the platform.

    Handles all formats seen in source data:
      "Mar-23"      → "2023-03"   (most common — Screener.in format)
      "Mar 23"      → "2023-03"   (space separator variant)
      "Mar-2023"    → "2023-03"   (4-digit year variant)
      "March-2023"  → "2023-03"   (full month name)
      "march-2023"  → "2023-03"   (lowercase)
      "FY23"        → "2023-03"   (financial year prefix)
      "FY2023"      → "2023-03"   (FY with 4-digit year)
      "2023"        → "2023-03"   (bare year → assume March FY close)
      2023          → "2023-03"   (integer from Excel cell)
      "Dec-22"      → "2022-12"   (December year-end company)
      "Jun-23"      → "2023-06"   (June year-end company)
      "2023-03"     → "2023-03"   (already normalised — pass through)
      "garbage"     → "PARSE_ERROR"
      None / NaN    → "PARSE_ERROR"

    Args:
        raw: The raw year value from an Excel cell. Can be str, int, float, or None.

    Returns:
        str: Normalised "YYYY-MM" string, or "PARSE_ERROR" if unparseable.
    """
    # ── Handle None and NaN ───────────────────────────────────────────────
    if raw is None:
        return PARSE_ERROR
    if isinstance(raw, float) and pd.isna(raw):
        return PARSE_ERROR

    ## ── Convert to string and clean ───────────────────────────────────────
    # Handle float years from Excel e.g. 2023.0 → "2023"
    if isinstance(raw, float) and not pd.isna(raw):
        raw = int(raw)
    s = str(raw).strip()
    if not s:
        return PARSE_ERROR

    # ── CASE 1: Already in correct YYYY-MM format ─────────────────────────
    if re.match(r'^\d{4}-\d{2}$', s):
        return s

    # ── CASE 2: Bare 4-digit year e.g. "2023" or integer 2023 ────────────
    if re.match(r'^\d{4}$', s):
        return f"{s}-03"   # assume March financial year close

    # ── CASE 3: FY prefix e.g. "FY23", "FY2023", "fy24" ─────────────────
    fy_match = re.match(r'^fy(\d{2,4})$', s, re.IGNORECASE)
    if fy_match:
        yr = _expand_year(fy_match.group(1))
        return f"{yr}-03"

    # ── CASE 4: Month-Year e.g. "Mar-23", "Mar 23", "March-2023" ─────────
    # Separator can be dash, space, or nothing
    month_year_match = re.match(
        r'^([A-Za-z]+)[\s\-](\d{2,4})$', s
    )
    if month_year_match:
        month_str = month_year_match.group(1).lower()
        yr        = _expand_year(month_year_match.group(2))
        month_num = MONTH_MAP.get(month_str)
        if month_num:
            return f"{yr}-{month_num}"
        else:
            logger.warning("normalize_year: unknown month token '%s' in '%s'",
                           month_str, raw)
            return PARSE_ERROR

    # ── Fallthrough: unrecognised format ──────────────────────────────────
    logger.warning("normalize_year: could not parse '%s' — returning PARSE_ERROR", raw)
    return PARSE_ERROR


def normalize_ticker(raw) -> str:
    """
    Normalise an NSE ticker symbol to uppercase stripped string.

    Rules:
      - Strip leading/trailing whitespace
      - Convert to UPPERCASE
      - Preserve hyphens (BAJAJ-AUTO) and ampersands (M&M)
      - Raise ValueError if input is None, NaN, or empty after strip

    Args:
        raw: Raw ticker value from Excel. Expected str but handles edge cases.

    Returns:
        str: Normalised uppercase ticker e.g. "TCS", "BAJAJ-AUTO", "M&M"

    Raises:
        ValueError: If raw is None, NaN, or empty string.

    Examples:
        normalize_ticker("tcs")        → "TCS"
        normalize_ticker(" HDFC ")     → "HDFC"
        normalize_ticker("bajaj-auto") → "BAJAJ-AUTO"
        normalize_ticker("m&m")        → "M&M"
    """
    # ── Handle None and NaN ───────────────────────────────────────────────
    if raw is None:
        raise ValueError("normalize_ticker: received None — expected a ticker string")
    if isinstance(raw, float) and pd.isna(raw):
        raise ValueError("normalize_ticker: received NaN — expected a ticker string")

    # ── Convert and clean ─────────────────────────────────────────────────
    result = str(raw).strip().upper()

    if not result:
        raise ValueError("normalize_ticker: empty string after strip — no ticker found")

    # ── Validate length (NSE tickers are 2–12 characters) ─────────────────
    if len(result) > 12:
        logger.warning("normalize_ticker: ticker '%s' is unusually long (%d chars)",
                       result, len(result))

    return result


def normalize_company_id_series(series: pd.Series) -> pd.Series:
    """
    Apply normalize_ticker() to an entire pandas Series.
    Used by the loader to normalise company_id columns in bulk.

    Invalid values (None, NaN) are replaced with the string "INVALID"
    and logged as warnings rather than raising exceptions.

    Args:
        series: pandas Series of raw ticker strings.

    Returns:
        pandas Series of normalised uppercase ticker strings.
    """
    def _safe_normalize(val):
        try:
            return normalize_ticker(val)
        except ValueError:
            logger.warning("normalize_ticker: invalid value '%s' → replaced with INVALID", val)
            return "INVALID"

    return series.apply(_safe_normalize)


def normalize_year_series(series: pd.Series) -> pd.Series:
    """
    Apply normalize_year() to an entire pandas Series.
    Used by the loader to normalise year columns in bulk.

    Args:
        series: pandas Series of raw year values.

    Returns:
        pandas Series of normalised "YYYY-MM" strings or "PARSE_ERROR".
    """
    return series.apply(normalize_year)