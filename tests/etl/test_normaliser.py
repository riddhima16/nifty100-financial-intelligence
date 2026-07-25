"""
tests/etl/test_normaliser.py
Sprint 1 — Day 2

35+ unit tests for normalize_year() and normalize_ticker().
Covers every edge case documented in the project spec.

Run:
    pytest tests/etl/test_normaliser.py -v
    pytest tests/etl/test_normaliser.py -v --tb=short   (compact output)
"""

import math
import pytest
from src.etl.normaliser import normalize_year, normalize_ticker, PARSE_ERROR


# ══════════════════════════════════════════════════════════════════════════
# normalize_year() — 20 tests
# ══════════════════════════════════════════════════════════════════════════

class TestNormalizeYear:
    """Tests for normalize_year() — all date/year format variants."""

    # ── Already correct format ────────────────────────────────────────────

    def test_already_normalised_march(self):
        """YYYY-MM format should pass through unchanged."""
        assert normalize_year("2023-03") == "2023-03"

    def test_already_normalised_december(self):
        """December year-end format should pass through unchanged."""
        assert normalize_year("2022-12") == "2022-12"

    # ── Most common: Screener.in Mar-YY format ────────────────────────────

    def test_mar_dash_2digit_year(self):
        """'Mar-23' is the most common format in source files."""
        assert normalize_year("Mar-23") == "2023-03"

    def test_mar_space_2digit_year(self):
        """'Mar 23' uses space instead of dash."""
        assert normalize_year("Mar 23") == "2023-03"

    def test_mar_dash_4digit_year(self):
        """'Mar-2023' uses 4-digit year."""
        assert normalize_year("Mar-2023") == "2023-03"

    def test_march_full_name(self):
        """Full month name 'March-2023'."""
        assert normalize_year("March-2023") == "2023-03"

    def test_march_lowercase(self):
        """Lowercase full month name 'march-2023'."""
        assert normalize_year("march-2023") == "2023-03"

    def test_mar_uppercase(self):
        """Uppercase 'MAR-23' should still parse."""
        assert normalize_year("MAR-23") == "2023-03"

    # ── Non-March year-end companies ──────────────────────────────────────

    def test_december_year_end(self):
        """'Dec-22' → '2022-12' (e.g. NESTLEIND uses Dec year-end)."""
        assert normalize_year("Dec-22") == "2022-12"

    def test_june_year_end(self):
        """'Jun-23' → '2023-06' (some companies use June year-end)."""
        assert normalize_year("Jun-23") == "2023-06"

    def test_september_year_end(self):
        """'Sep-23' → '2023-09'."""
        assert normalize_year("Sep-23") == "2023-09"

    def test_december_full_name(self):
        """'December-2022' with full month name."""
        assert normalize_year("December-2022") == "2022-12"

    # ── FY prefix formats ─────────────────────────────────────────────────

    def test_fy_2digit(self):
        """'FY23' → '2023-03' (financial year shorthand)."""
        assert normalize_year("FY23") == "2023-03"

    def test_fy_4digit(self):
        """'FY2023' → '2023-03' (FY with full year)."""
        assert normalize_year("FY2023") == "2023-03"

    def test_fy_lowercase(self):
        """'fy24' lowercase → '2024-03'."""
        assert normalize_year("fy24") == "2024-03"

    def test_fy_mixed_case(self):
        """'Fy23' mixed case → '2023-03'."""
        assert normalize_year("Fy23") == "2023-03"

    # ── Bare year ─────────────────────────────────────────────────────────

    def test_bare_4digit_year_string(self):
        """'2023' as string → '2023-03' (assume March FY close)."""
        assert normalize_year("2023") == "2023-03"

    def test_bare_4digit_year_integer(self):
        """2023 as integer (from Excel cell) → '2023-03'."""
        assert normalize_year(2023) == "2023-03"

    # ── Error cases ───────────────────────────────────────────────────────

    def test_none_returns_parse_error(self):
        """None input → PARSE_ERROR."""
        assert normalize_year(None) == PARSE_ERROR

    def test_nan_returns_parse_error(self):
        """float NaN (from pandas empty cell) → PARSE_ERROR."""
        assert normalize_year(float("nan")) == PARSE_ERROR

    def test_empty_string_returns_parse_error(self):
        """Empty string → PARSE_ERROR."""
        assert normalize_year("") == PARSE_ERROR

    def test_whitespace_only_returns_parse_error(self):
        """String with only spaces → PARSE_ERROR."""
        assert normalize_year("   ") == PARSE_ERROR

    def test_garbage_string_returns_parse_error(self):
        """Completely unrecognisable string → PARSE_ERROR."""
        assert normalize_year("garbage") == PARSE_ERROR

    def test_random_text_returns_parse_error(self):
        """Non-date text → PARSE_ERROR."""
        assert normalize_year("N/A") == PARSE_ERROR

    def test_mar_24_returns_correct(self):
        """Additional year to confirm 2-digit expansion: 'Mar-24' → '2024-03'."""
        assert normalize_year("Mar-24") == "2024-03"


# ══════════════════════════════════════════════════════════════════════════
# normalize_ticker() — 15 tests
# ══════════════════════════════════════════════════════════════════════════

class TestNormalizeTicker:
    """Tests for normalize_ticker() — NSE ticker normalisation."""

    # ── Standard cases ────────────────────────────────────────────────────

    def test_already_uppercase(self):
        """Already uppercase ticker passes through unchanged."""
        assert normalize_ticker("TCS") == "TCS"

    def test_lowercase_converted(self):
        """Lowercase → uppercase."""
        assert normalize_ticker("tcs") == "TCS"

    def test_mixed_case_converted(self):
        """Mixed case → uppercase."""
        assert normalize_ticker("Infy") == "INFY"

    # ── Whitespace handling ───────────────────────────────────────────────

    def test_leading_trailing_spaces_stripped(self):
        """Leading and trailing spaces removed."""
        assert normalize_ticker("  TCS  ") == "TCS"

    def test_leading_space_stripped(self):
        """Leading space only."""
        assert normalize_ticker(" HDFCBANK") == "HDFCBANK"

    def test_trailing_space_stripped(self):
        """Trailing space only."""
        assert normalize_ticker("SBIN ") == "SBIN"

    def test_lowercase_with_spaces(self):
        """Combined: lowercase + spaces."""
        assert normalize_ticker(" sbin ") == "SBIN"

    # ── Special characters preserved ──────────────────────────────────────

    def test_hyphen_preserved(self):
        """Hyphens in tickers like BAJAJ-AUTO must be preserved."""
        assert normalize_ticker("BAJAJ-AUTO") == "BAJAJ-AUTO"

    def test_hyphen_lowercase(self):
        """Lowercase ticker with hyphen → uppercase, hyphen preserved."""
        assert normalize_ticker("bajaj-auto") == "BAJAJ-AUTO"

    def test_ampersand_preserved(self):
        """Ampersand in M&M must be preserved."""
        assert normalize_ticker("M&M") == "M&M"

    def test_ampersand_lowercase(self):
        """Lowercase m&m → M&M."""
        assert normalize_ticker("m&m") == "M&M"

    # ── Real Nifty 100 tickers ────────────────────────────────────────────

    def test_real_ticker_reliance(self):
        """RELIANCE — most traded stock in Nifty."""
        assert normalize_ticker("reliance") == "RELIANCE"

    def test_real_ticker_hdfcbank(self):
        """HDFCBANK — largest private bank."""
        assert normalize_ticker("hdfcbank") == "HDFCBANK"

    # ── Error cases ───────────────────────────────────────────────────────

    def test_none_raises_value_error(self):
        """None input must raise ValueError."""
        with pytest.raises(ValueError, match="None"):
            normalize_ticker(None)

    def test_nan_raises_value_error(self):
        """NaN input must raise ValueError."""
        with pytest.raises(ValueError, match="NaN"):
            normalize_ticker(float("nan"))

    def test_empty_string_raises_value_error(self):
        """Empty string after strip must raise ValueError."""
        with pytest.raises(ValueError, match="empty"):
            normalize_ticker("")

    def test_whitespace_only_raises_value_error(self):
        """Whitespace-only string raises ValueError after strip."""
        with pytest.raises(ValueError, match="empty"):
            normalize_ticker("   ")


# ══════════════════════════════════════════════════════════════════════════
# Edge case combinations
# ══════════════════════════════════════════════════════════════════════════

class TestEdgeCases:
    """
    Tests for tricky combinations and boundary conditions.
    These reflect real data issues found in Screener.in exports.
    """

    def test_year_with_extra_whitespace(self):
        """Year value with leading/trailing spaces should still parse."""
        assert normalize_year("  Mar-23  ") == "2023-03"

    def test_ticker_integer_input(self):
        """Some Excel cells may give an integer where ticker is expected."""
        # An integer NSE code should be converted to string
        result = normalize_ticker(12345)
        assert result == "12345"   # not ideal but handled gracefully

    def test_year_float_not_nan(self):
        """Float year like 2023.0 from Excel → should parse as 2023."""
        assert normalize_year(2023.0) == "2023-03"

    def test_parse_error_constant_value(self):
        """PARSE_ERROR sentinel must be the string 'PARSE_ERROR'."""
        assert PARSE_ERROR == "PARSE_ERROR"

    def test_multiple_years_consistent(self):
        """Same year in different formats all produce the same output."""
        results = {
            normalize_year("Mar-23"),
            normalize_year("Mar 23"),
            normalize_year("FY23"),
            normalize_year("March-2023"),
            normalize_year("march-2023"),
        }
        # All five formats should produce exactly one unique output
        assert results == {"2023-03"}, \
            f"Expected all to be '2023-03', got: {results}"

    def test_ticker_numbers_in_name(self):
        """Some tickers contain numbers (e.g. SBI if renamed). Should work."""
        assert normalize_ticker("3MINDIA") == "3MINDIA"