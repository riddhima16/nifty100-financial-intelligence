"""
src/etl/validator.py
Sprint 1 — Day 3

Runs all 16 Data Quality rules against loaded DataFrames.
Writes output/validation_failures.csv with every violation.

Severity levels:
    CRITICAL : Load must be halted. Data is unusable. Fix before Day 5.
    WARNING  : Flag the row. Continue load. Analyst review required.
    INFO     : Informational. Log only.

DQ Rules:
    DQ-01  Company PK uniqueness               CRITICAL
    DQ-02  (company_id, year) PK uniqueness    CRITICAL
    DQ-03  FK integrity                         CRITICAL
    DQ-04  Balance sheet balance (<1% diff)     WARNING
    DQ-05  OPM cross-check (<1% diff)           WARNING
    DQ-06  Positive sales                       WARNING
    DQ-07  Year format after normalisation      CRITICAL
    DQ-08  Ticker format (2-12 chars)           CRITICAL
    DQ-09  Net cash flow = CFO+CFI+CFF ±10 Cr  WARNING
    DQ-10  Fixed assets >= 0                    WARNING
    DQ-11  Tax rate 0-60%                       WARNING
    DQ-12  Dividend payout <= 200%              WARNING
    DQ-13  Annual report URL validity           WARNING
    DQ-14  EPS sign matches net profit          WARNING
    DQ-15  total_assets == total_liabilities    INFO
    DQ-16  Company has >= 5 years coverage      WARNING

Run:
    python src/etl/validator.py

Output:
    output/validation_failures.csv
"""

import csv
import logging
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.etl.loader import load_all

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

OUTPUT_DIR = ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ── Violation record ───────────────────────────────────────────────────────

@dataclass
class Violation:
    rule_id:    str
    rule_name:  str
    severity:   str          # CRITICAL / WARNING / INFO
    table:      str
    company_id: str = ""
    year:       str = ""
    field:      str = ""
    value:      str = ""
    issue:      str = ""


# ── Individual DQ rule functions ───────────────────────────────────────────

def dq01_company_pk_uniqueness(dfs: dict) -> list[Violation]:
    """DQ-01 CRITICAL: No duplicate tickers in companies table."""
    violations = []
    if "companies" not in dfs:
        return violations

    df = dfs["companies"]
    id_col = "id" if "id" in df.columns else "company_id"
    dupes = df[df.duplicated(subset=[id_col], keep=False)]

    for _, row in dupes.iterrows():
        violations.append(Violation(
            rule_id="DQ-01", rule_name="Company PK Uniqueness",
            severity="CRITICAL", table="companies",
            company_id=str(row.get(id_col, "")),
            field=id_col,
            value=str(row.get(id_col, "")),
            issue=f"Duplicate ticker in companies table",
        ))
    return violations


def dq02_annual_pk_uniqueness(dfs: dict) -> list[Violation]:
    """DQ-02 CRITICAL: No duplicate (company_id, year) in P&L, BS, CF."""
    violations = []
    tables_to_check = ["profitandloss", "balancesheet", "cashflow"]

    for table in tables_to_check:
        if table not in dfs:
            continue
        df = dfs[table]
        if "company_id" not in df.columns or "year" not in df.columns:
            continue

        dupes = df[df.duplicated(subset=["company_id", "year"], keep=False)]
        for _, row in dupes.iterrows():
            violations.append(Violation(
                rule_id="DQ-02", rule_name="Annual PK Uniqueness",
                severity="CRITICAL", table=table,
                company_id=str(row["company_id"]),
                year=str(row["year"]),
                field="(company_id, year)",
                value=f"{row['company_id']} | {row['year']}",
                issue="Duplicate (company_id, year) pair",
            ))
    return violations


def dq03_fk_integrity(dfs: dict) -> list[Violation]:
    """DQ-03 CRITICAL: All company_id values in child tables exist in companies."""
    violations = []
    if "companies" not in dfs:
        logger.warning("DQ-03: companies table not loaded — skipping FK check")
        return violations

    companies_df = dfs["companies"]
    id_col = "id" if "id" in companies_df.columns else "company_id"
    valid_ids = set(companies_df[id_col].dropna().unique())

    child_tables = [
        "profitandloss", "balancesheet", "cashflow",
        "analysis", "documents", "prosandcons",
        "sectors", "stock_prices", "market_cap",
        "financial_ratios", "peer_groups",
    ]

    for table in child_tables:
        if table not in dfs:
            continue
        df = dfs[table]
        if "company_id" not in df.columns:
            continue

        orphans = df[~df["company_id"].isin(valid_ids)]
        for _, row in orphans.iterrows():
            violations.append(Violation(
                rule_id="DQ-03", rule_name="FK Integrity",
                severity="CRITICAL", table=table,
                company_id=str(row["company_id"]),
                field="company_id",
                value=str(row["company_id"]),
                issue=f"company_id not found in companies table",
            ))
    return violations


def dq04_balance_sheet_balance(dfs: dict) -> list[Violation]:
    """DQ-04 WARNING: |total_assets - total_liabilities| / total_assets < 1%."""
    violations = []
    if "balancesheet" not in dfs:
        return violations

    df = dfs["balancesheet"]
    required = ["company_id", "year", "total_assets", "total_liabilities"]
    if not all(c in df.columns for c in required):
        logger.warning("DQ-04: Missing columns in balancesheet — skipping")
        return violations

    for _, row in df.iterrows():
        assets = pd.to_numeric(row["total_assets"], errors="coerce")
        liabs  = pd.to_numeric(row["total_liabilities"], errors="coerce")

        if pd.isna(assets) or pd.isna(liabs) or assets == 0:
            continue

        diff_pct = abs(assets - liabs) / abs(assets)
        if diff_pct >= 0.01:
            violations.append(Violation(
                rule_id="DQ-04", rule_name="Balance Sheet Balance",
                severity="WARNING", table="balancesheet",
                company_id=str(row["company_id"]),
                year=str(row["year"]),
                field="total_assets vs total_liabilities",
                value=f"assets={assets:.0f}, liab={liabs:.0f}",
                issue=f"Imbalance: {diff_pct*100:.2f}% (threshold 1%)",
            ))
    return violations


def dq05_opm_cross_check(dfs: dict) -> list[Violation]:
    """DQ-05 WARNING: Computed OPM vs opm_percentage source field within 1%."""
    violations = []
    if "profitandloss" not in dfs:
        return violations

    df = dfs["profitandloss"]
    required = ["company_id", "year", "sales", "operating_profit", "opm_percentage"]
    if not all(c in df.columns for c in required):
        logger.warning("DQ-05: Missing columns in profitandloss — skipping OPM check")
        return violations

    for _, row in df.iterrows():
        sales    = pd.to_numeric(row["sales"], errors="coerce")
        op_prof  = pd.to_numeric(row["operating_profit"], errors="coerce")
        src_opm  = pd.to_numeric(row["opm_percentage"], errors="coerce")

        if pd.isna(sales) or pd.isna(op_prof) or pd.isna(src_opm) or sales == 0:
            continue

        computed_opm = (op_prof / sales) * 100
        diff = abs(computed_opm - src_opm)

        if diff > 1.0:
            violations.append(Violation(
                rule_id="DQ-05", rule_name="OPM Cross-Check",
                severity="WARNING", table="profitandloss",
                company_id=str(row["company_id"]),
                year=str(row["year"]),
                field="opm_percentage",
                value=f"source={src_opm:.2f}%, computed={computed_opm:.2f}%",
                issue=f"OPM mismatch: {diff:.2f}% (threshold 1%)",
            ))
    return violations


def dq06_positive_sales(dfs: dict) -> list[Violation]:
    """DQ-06 WARNING: Sales > 0 for all non-bank companies."""
    violations = []
    if "profitandloss" not in dfs:
        return violations

    df = dfs["profitandloss"]
    if "sales" not in df.columns:
        return violations

    # Get financial sector companies to exclude from this check
    financial_ids: set = set()
    if "sectors" in dfs and "company_id" in dfs["sectors"].columns:
        sec_df = dfs["sectors"]
        if "broad_sector" in sec_df.columns:
            fin = sec_df[sec_df["broad_sector"] == "Financials"]
            financial_ids = set(fin["company_id"].unique())

    for _, row in df.iterrows():
        cid   = str(row.get("company_id", ""))
        if cid in financial_ids:
            continue   # Banks/NBFCs — skip sales check

        sales = pd.to_numeric(row["sales"], errors="coerce")
        if pd.notna(sales) and sales <= 0:
            violations.append(Violation(
                rule_id="DQ-06", rule_name="Positive Sales",
                severity="WARNING", table="profitandloss",
                company_id=cid,
                year=str(row.get("year", "")),
                field="sales",
                value=str(sales),
                issue=f"Sales <= 0 for non-financial company",
            ))
    return violations


def dq07_year_format(dfs: dict) -> list[Violation]:
    """DQ-07 CRITICAL: All year values match YYYY-MM after normalisation."""
    violations = []
    pattern = re.compile(r'^\d{4}-\d{2}$')
    tables_with_year = ["profitandloss", "balancesheet", "cashflow", "financial_ratios"]

    for table in tables_with_year:
        if table not in dfs:
            continue
        df = dfs[table]
        if "year" not in df.columns:
            continue

        bad = df[~df["year"].astype(str).str.match(pattern)]
        for _, row in bad.iterrows():
            violations.append(Violation(
                rule_id="DQ-07", rule_name="Year Format",
                severity="CRITICAL", table=table,
                company_id=str(row.get("company_id", "")),
                year=str(row.get("year", "")),
                field="year",
                value=str(row.get("year", "")),
                issue="Year does not match YYYY-MM format after normalisation",
            ))
    return violations


def dq08_ticker_format(dfs: dict) -> list[Violation]:
    """DQ-08 CRITICAL: Ticker length 2-12 chars."""
    violations = []
    all_tables = list(dfs.keys())

    for table in all_tables:
        df = dfs[table]
        # companies uses 'id', all others use 'company_id'
        id_col = "id" if (table == "companies" and "id" in df.columns) else "company_id"
        if id_col not in df.columns:
            continue

        for _, row in df.iterrows():
            ticker = str(row.get(id_col, "")).strip()
            if ticker in ("", "INVALID", "nan"):
                continue
            if not (2 <= len(ticker) <= 12):
                violations.append(Violation(
                    rule_id="DQ-08", rule_name="Ticker Format",
                    severity="CRITICAL", table=table,
                    company_id=ticker,
                    field=id_col,
                    value=ticker,
                    issue=f"Ticker length {len(ticker)} is outside 2-12 char range",
                ))
    return violations


def dq09_net_cash_check(dfs: dict) -> list[Violation]:
    """DQ-09 WARNING: net_cash_flow = CFO + CFI + CFF within ±10 Cr."""
    violations = []
    if "cashflow" not in dfs:
        return violations

    df = dfs["cashflow"]
    required = ["company_id", "year",
                "operating_activity", "investing_activity",
                "financing_activity", "net_cash_flow"]
    if not all(c in df.columns for c in required):
        logger.warning("DQ-09: Missing columns in cashflow — skipping")
        return violations

    for _, row in df.iterrows():
        cfo = pd.to_numeric(row["operating_activity"],  errors="coerce")
        cfi = pd.to_numeric(row["investing_activity"],  errors="coerce")
        cff = pd.to_numeric(row["financing_activity"],  errors="coerce")
        ncf = pd.to_numeric(row["net_cash_flow"],       errors="coerce")

        if any(pd.isna(v) for v in [cfo, cfi, cff, ncf]):
            continue

        computed = cfo + cfi + cff
        diff     = abs(computed - ncf)

        if diff > 10:
            violations.append(Violation(
                rule_id="DQ-09", rule_name="Net Cash Flow Check",
                severity="WARNING", table="cashflow",
                company_id=str(row["company_id"]),
                year=str(row["year"]),
                field="net_cash_flow",
                value=f"source={ncf:.1f}, computed={computed:.1f}",
                issue=f"Net cash mismatch: ₹{diff:.1f} Cr (threshold ₹10 Cr)",
            ))
    return violations


def dq10_non_negative_fixed_assets(dfs: dict) -> list[Violation]:
    """DQ-10 WARNING: fixed_assets >= 0."""
    violations = []
    if "balancesheet" not in dfs:
        return violations

    df = dfs["balancesheet"]
    if "fixed_assets" not in df.columns:
        return violations

    for _, row in df.iterrows():
        fa = pd.to_numeric(row["fixed_assets"], errors="coerce")
        if pd.notna(fa) and fa < 0:
            violations.append(Violation(
                rule_id="DQ-10", rule_name="Non-Negative Fixed Assets",
                severity="WARNING", table="balancesheet",
                company_id=str(row.get("company_id", "")),
                year=str(row.get("year", "")),
                field="fixed_assets",
                value=str(fa),
                issue=f"Fixed assets is negative: {fa}",
            ))
    return violations


def dq11_tax_rate_range(dfs: dict) -> list[Violation]:
    """DQ-11 WARNING: 0 <= tax_percentage <= 60."""
    violations = []
    if "profitandloss" not in dfs:
        return violations

    df = dfs["profitandloss"]
    if "tax_percentage" not in df.columns:
        return violations

    for _, row in df.iterrows():
        tax = pd.to_numeric(row["tax_percentage"], errors="coerce")
        if pd.notna(tax) and not (0 <= tax <= 60):
            violations.append(Violation(
                rule_id="DQ-11", rule_name="Tax Rate Range",
                severity="WARNING", table="profitandloss",
                company_id=str(row.get("company_id", "")),
                year=str(row.get("year", "")),
                field="tax_percentage",
                value=str(tax),
                issue=f"Tax rate {tax}% outside valid range 0-60%",
            ))
    return violations


def dq12_dividend_payout_cap(dfs: dict) -> list[Violation]:
    """DQ-12 WARNING: dividend_payout <= 200%."""
    violations = []
    if "profitandloss" not in dfs:
        return violations

    df = dfs["profitandloss"]
    if "dividend_payout" not in df.columns:
        return violations

    for _, row in df.iterrows():
        div = pd.to_numeric(row["dividend_payout"], errors="coerce")
        if pd.notna(div) and div > 200:
            violations.append(Violation(
                rule_id="DQ-12", rule_name="Dividend Payout Cap",
                severity="WARNING", table="profitandloss",
                company_id=str(row.get("company_id", "")),
                year=str(row.get("year", "")),
                field="dividend_payout",
                value=str(div),
                issue=f"Dividend payout {div}% exceeds 200% cap (possible data entry error)",
            ))
    return violations


def dq13_url_validity(dfs: dict, sample_size: int = 10) -> list[Violation]:
    """
    DQ-13 WARNING: Annual report URLs return HTTP 200.
    Checks a sample only (all 1,585 would take too long).
    Set sample_size=0 to skip entirely.
    """
    violations = []
    if sample_size == 0:
        logger.info("DQ-13: URL validation skipped (sample_size=0)")
        return violations

    if "documents" not in dfs:
        return violations

    df = dfs["documents"]
    if "Annual_Report" not in df.columns:
        return violations

    try:
        import requests
    except ImportError:
        logger.warning("DQ-13: requests not available — skipping URL check")
        return violations

    url_df = df[df["Annual_Report"].notna()].head(sample_size)
    logger.info("DQ-13: Checking %d URLs (sample of %d total)",
                len(url_df), len(df))

    for _, row in url_df.iterrows():
        url = str(row["Annual_Report"]).strip()
        if not url.startswith("http"):
            continue
        try:
            resp = requests.head(url, timeout=8, allow_redirects=True)
            if resp.status_code != 200:
                violations.append(Violation(
                    rule_id="DQ-13", rule_name="URL Validity",
                    severity="WARNING", table="documents",
                    company_id=str(row.get("company_id", "")),
                    year=str(row.get("Year", "")),
                    field="Annual_Report",
                    value=url[:80],
                    issue=f"HTTP {resp.status_code} — URL may be broken",
                ))
        except Exception as e:
            violations.append(Violation(
                rule_id="DQ-13", rule_name="URL Validity",
                severity="WARNING", table="documents",
                company_id=str(row.get("company_id", "")),
                year=str(row.get("Year", "")),
                field="Annual_Report",
                value=url[:80],
                issue=f"Request failed: {type(e).__name__}",
            ))
    return violations


def dq14_eps_sign_consistency(dfs: dict) -> list[Violation]:
    """DQ-14 WARNING: EPS > 0 if net_profit > 0."""
    violations = []
    if "profitandloss" not in dfs:
        return violations

    df = dfs["profitandloss"]
    if "eps" not in df.columns or "net_profit" not in df.columns:
        return violations

    for _, row in df.iterrows():
        eps    = pd.to_numeric(row["eps"],        errors="coerce")
        profit = pd.to_numeric(row["net_profit"], errors="coerce")

        if pd.isna(eps) or pd.isna(profit):
            continue

        if profit > 0 and eps <= 0:
            violations.append(Violation(
                rule_id="DQ-14", rule_name="EPS Sign Consistency",
                severity="WARNING", table="profitandloss",
                company_id=str(row.get("company_id", "")),
                year=str(row.get("year", "")),
                field="eps",
                value=f"eps={eps}, net_profit={profit}",
                issue="EPS is non-positive but net_profit is positive",
            ))
    return violations


def dq15_strict_bs_balance(dfs: dict) -> list[Violation]:
    """DQ-15 INFO: total_assets == total_liabilities (strict, informational)."""
    violations = []
    if "balancesheet" not in dfs:
        return violations

    df = dfs["balancesheet"]
    if "total_assets" not in df.columns or "total_liabilities" not in df.columns:
        return violations

    for _, row in df.iterrows():
        assets = pd.to_numeric(row["total_assets"],      errors="coerce")
        liabs  = pd.to_numeric(row["total_liabilities"], errors="coerce")

        if pd.isna(assets) or pd.isna(liabs):
            continue

        if assets != liabs:
            violations.append(Violation(
                rule_id="DQ-15", rule_name="Strict BS Balance",
                severity="INFO", table="balancesheet",
                company_id=str(row.get("company_id", "")),
                year=str(row.get("year", "")),
                field="total_assets vs total_liabilities",
                value=f"assets={assets}, liab={liabs}",
                issue=f"Strict balance mismatch: diff={abs(assets-liabs):.1f}",
            ))
    return violations


def dq16_coverage_check(dfs: dict) -> list[Violation]:
    """DQ-16 WARNING: Each company has >= 5 years of P&L, BS, CF records."""
    violations = []
    if "companies" not in dfs:
        return violations

    companies_df = dfs["companies"]
    id_col       = "id" if "id" in companies_df.columns else "company_id"
    all_companies = set(companies_df[id_col].dropna().unique())

    tables_to_check = ["profitandloss", "balancesheet", "cashflow"]
    for table in tables_to_check:
        if table not in dfs:
            continue
        df = dfs[table]
        if "company_id" not in df.columns:
            continue

        year_counts = df.groupby("company_id")["year"].nunique()

        for company in all_companies:
            count = year_counts.get(company, 0)
            if count < 5:
                violations.append(Violation(
                    rule_id="DQ-16", rule_name="Coverage Check",
                    severity="WARNING", table=table,
                    company_id=str(company),
                    field="year",
                    value=str(count),
                    issue=f"Only {count} years of data (minimum 5 required for CAGR)",
                ))
    return violations


# ── Run all 16 rules ───────────────────────────────────────────────────────

ALL_RULES = [
    dq01_company_pk_uniqueness,
    dq02_annual_pk_uniqueness,
    dq03_fk_integrity,
    dq04_balance_sheet_balance,
    dq05_opm_cross_check,
    dq06_positive_sales,
    dq07_year_format,
    dq08_ticker_format,
    dq09_net_cash_check,
    dq10_non_negative_fixed_assets,
    dq11_tax_rate_range,
    dq12_dividend_payout_cap,
    dq13_url_validity,
    dq14_eps_sign_consistency,
    dq15_strict_bs_balance,
    dq16_coverage_check,
]


def run_all_rules(dfs: dict,
                  skip_urls: bool = True) -> list[Violation]:
    """
    Run all 16 DQ rules and return combined list of violations.

    Args:
        dfs       : Dictionary of {table_name: DataFrame} from loader.
        skip_urls : If True, skip DQ-13 URL check (saves ~30 seconds).
                    Set False on Day 6 manual review.

    Returns:
        list[Violation]: All violations found across all rules.
    """
    all_violations: list[Violation] = []

    print("\n" + "="*60)
    print("  NIFTY 100 — Schema Validator (16 DQ Rules)")
    print("="*60)

    for rule_fn in ALL_RULES:
        rule_name = rule_fn.__name__.upper()

        # Skip URL check if requested
        if rule_fn == dq13_url_validity and skip_urls:
            logger.info("%-35s SKIPPED (skip_urls=True)", rule_name)
            continue

        start = time.time()
        try:
            if rule_fn == dq13_url_validity:
                violations = rule_fn(dfs, sample_size=10)
            else:
                violations = rule_fn(dfs)
        except Exception as e:
            logger.error("%-35s ERROR: %s", rule_name, e)
            violations = []

        elapsed = time.time() - start
        count   = len(violations)

        # Determine status for display
        has_critical = any(v.severity == "CRITICAL" for v in violations)
        status = "✗ CRITICAL" if has_critical else ("⚠ WARNING" if count > 0 else "✓ PASS")

        logger.info("%-35s %-12s %3d violations  (%.2fs)",
                    rule_name, status, count, elapsed)
        all_violations.extend(violations)

    return all_violations


# ── Write validation_failures.csv ─────────────────────────────────────────

def write_failures_csv(violations: list[Violation]) -> Path:
    """Write all violations to output/validation_failures.csv."""
    out_path = OUTPUT_DIR / "validation_failures.csv"

    fieldnames = [
        "rule_id", "rule_name", "severity", "table",
        "company_id", "year", "field", "value", "issue",
    ]

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for v in violations:
            writer.writerow({
                "rule_id":    v.rule_id,
                "rule_name":  v.rule_name,
                "severity":   v.severity,
                "table":      v.table,
                "company_id": v.company_id,
                "year":       v.year,
                "field":      v.field,
                "value":      v.value,
                "issue":      v.issue,
            })

    return out_path


# ── Summary ────────────────────────────────────────────────────────────────

def print_summary(violations: list[Violation]) -> bool:
    """
    Print a summary table of violations by severity.
    Returns True if there are no CRITICAL violations (safe to proceed).
    """
    critical = [v for v in violations if v.severity == "CRITICAL"]
    warnings = [v for v in violations if v.severity == "WARNING"]
    info     = [v for v in violations if v.severity == "INFO"]

    print(f"\n{'='*60}")
    print(f"  VALIDATION SUMMARY")
    print(f"{'='*60}")
    print(f"  CRITICAL  : {len(critical):>5}  {'← MUST FIX BEFORE LOADING DB' if critical else '✓ None'}")
    print(f"  WARNING   : {len(warnings):>5}  {'⚠ Review before Sprint 2' if warnings else '✓ None'}")
    print(f"  INFO      : {len(info):>5}")
    print(f"  {'─'*40}")
    print(f"  TOTAL     : {len(violations):>5}")

    if critical:
        print(f"\n  CRITICAL violations by rule:")
        from collections import Counter
        for rule_id, count in Counter(v.rule_id for v in critical).items():
            print(f"    {rule_id}: {count} violations")
        print(f"\n  ✗ LOAD BLOCKED — resolve CRITICAL violations first")
        print(f"    See output/validation_failures.csv for details")
    else:
        print(f"\n  ✓ No CRITICAL violations — safe to proceed to Day 4 (schema.sql)")

    if warnings:
        print(f"\n  Top WARNING rules:")
        from collections import Counter
        for rule_id, count in Counter(v.rule_id for v in warnings).most_common(5):
            print(f"    {rule_id}: {count} violations")

    return len(critical) == 0


# ── Main ──────────────────────────────────────────────────────────────────

def main():
    print("Loading data files...")
    dfs = load_all()

    violations = run_all_rules(dfs, skip_urls=True)

    csv_path = write_failures_csv(violations)
    print(f"\n  Failures written → {csv_path}")

    safe = print_summary(violations)

    print(f"\n{'='*60}")
    if safe:
        print("  Next: python src/etl/schema.py  (Day 4 — create SQLite DB)")
    else:
        print("  Fix CRITICAL violations then re-run validator before Day 4")
    print(f"{'='*60}\n")

    return violations


if __name__ == "__main__":
    main()