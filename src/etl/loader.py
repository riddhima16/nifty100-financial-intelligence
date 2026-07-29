"""
src/etl/loader.py
Sprint 1 — Day 2

Loads all 12 Excel source files into pandas DataFrames with correct
header settings, normalises company_id and year on every load.

CRITICAL RULE:
    Core files (7):        pd.read_excel(path, header=1)
    Supporting files (5):  pd.read_excel(path, header=0)

Row 0 in core files is metadata — not column headers.
Row 1 in core files is the actual column header row.

Run:
    python src/etl/loader.py    (or: make load)

Output:
    DataFrames ready for the schema validator (Day 3)
    and SQLite loader (Day 5).
"""

import logging
import sys
import time
from pathlib import Path

import pandas as pd

# Allow running directly OR importing as module
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.etl.normaliser import (
    normalize_company_id_series,
    normalize_year_series,
)

# ── Logging setup ──────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────
RAW_DIR        = ROOT / "data" / "raw"
SUPPORTING_DIR = ROOT / "data" / "supporting"
OUTPUT_DIR     = ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ── File registry ──────────────────────────────────────────────────────────
# Format: table_name → (filename, directory, header_row, id_col, year_col)
#   id_col   : column that holds the NSE ticker (None = skip ticker normalise)
#   year_col : column that holds the year label (None = skip year normalise)

CORE_FILES: dict[str, dict] = {
    "companies": {
        "file":     "companies.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "id",         # PK in companies table
        "year_col": None,
    },
    "profitandloss": {
        "file":     "profitandloss.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "company_id",
        "year_col": "year",
    },
    "balancesheet": {
        "file":     "balancesheet.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "company_id",
        "year_col": "year",
    },
    "cashflow": {
        "file":     "cashflow.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "company_id",
        "year_col": "year",
    },
    "analysis": {
        "file":     "analysis.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "company_id",
        "year_col": None,          # analysis has no year column
    },
    "documents": {
        "file":     "documents.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "company_id",
        "year_col": "Year",        # capital Y — cast to int, not normalised
    },
    "prosandcons": {
        "file":     "prosandcons.xlsx",
        "dir":      RAW_DIR,
        "header":   1,
        "id_col":   "company_id",
        "year_col": None,
    },
}

SUPPORTING_FILES: dict[str, dict] = {
    "sectors": {
        "file":     "sectors.xlsx",
        "dir":      SUPPORTING_DIR,
        "header":   0,
        "id_col":   "company_id",
        "year_col": None,
    },
    "stock_prices": {
        "file":     "stock_prices.xlsx",
        "dir":      SUPPORTING_DIR,
        "header":   0,
        "id_col":   "company_id",
        "year_col": None,          # has 'date' column, not 'year'
    },
    "market_cap": {
        "file":     "market_cap.xlsx",
        "dir":      SUPPORTING_DIR,
        "header":   0,
        "id_col":   "company_id",
        "year_col": None,          # has integer 'year' column — no normalise needed
    },
    "financial_ratios": {
        "file":     "financial_ratios.xlsx",
        "dir":      SUPPORTING_DIR,
        "header":   0,
        "id_col":   "company_id",
        "year_col": "year",
    },
    "peer_groups": {
        "file":     "peer_groups.xlsx",
        "dir":      SUPPORTING_DIR,
        "header":   0,
        "id_col":   "company_id",
        "year_col": None,
    },
}

ALL_FILES = {**CORE_FILES, **SUPPORTING_FILES}


# ── Single file loader ─────────────────────────────────────────────────────

def load_file(table_name: str) -> pd.DataFrame:
    """
    Load one Excel file into a DataFrame with normalisation applied.

    Steps:
        1. Read Excel with correct header row (0 or 1)
        2. Normalise company_id / id column (strip + uppercase)
        3. Normalise year column (all formats → YYYY-MM)
        4. For documents.xlsx: cast Year column to int
        5. Remove completely empty rows

    Args:
        table_name: Key from ALL_FILES registry e.g. "profitandloss"

    Returns:
        pd.DataFrame: Cleaned DataFrame ready for validation and DB load.

    Raises:
        FileNotFoundError: If the source Excel file does not exist.
        KeyError: If table_name is not in the registry.
    """
    if table_name not in ALL_FILES:
        raise KeyError(f"Unknown table: '{table_name}'. "
                       f"Valid names: {list(ALL_FILES.keys())}")

    cfg      = ALL_FILES[table_name]
    filepath = cfg["dir"] / cfg["file"]

    if not filepath.exists():
        raise FileNotFoundError(
            f"Source file not found: {filepath}\n"
            f"Place it in the correct data/ subdirectory."
        )

    logger.info("Loading %-20s from %s (header=%d)",
                table_name, cfg["file"], cfg["header"])

    start = time.time()
    df    = pd.read_excel(filepath, header=cfg["header"])
    elapsed = time.time() - start

    # Drop completely empty rows
    df = df.dropna(how="all").reset_index(drop=True)

    raw_rows = len(df)
    logger.info("  %-20s raw rows: %d  (%.2fs)", table_name, raw_rows, elapsed)

    # ── Normalise company id column ────────────────────────────────────────
    id_col = cfg["id_col"]
    if id_col and id_col in df.columns:
        df[id_col] = normalize_company_id_series(df[id_col])
        # Remove rows where ticker normalisation failed
        invalid_mask = df[id_col] == "INVALID"
        if invalid_mask.any():
            logger.warning("  %-20s: %d rows with invalid %s — removed",
                           table_name, invalid_mask.sum(), id_col)
            df = df[~invalid_mask].reset_index(drop=True)
    else:
        if id_col:
            logger.warning("  %-20s: expected column '%s' not found. "
                           "Columns: %s", table_name, id_col, df.columns.tolist())

    # ── Normalise year column ──────────────────────────────────────────────
    year_col = cfg["year_col"]
    if year_col and year_col in df.columns:
        if table_name == "documents":
            # documents.xlsx: Year is integer (2024) not "Mar-23" format
            df[year_col] = pd.to_numeric(df[year_col], errors="coerce").astype("Int64")
        else:
            df[year_col] = normalize_year_series(df[year_col])
            # Flag and count parse errors but do not remove
            parse_errors = (df[year_col] == "PARSE_ERROR").sum()
            if parse_errors > 0:
                logger.warning("  %-20s: %d year values could not be parsed",
                               table_name, parse_errors)

    # ── Drop non-annual rows (TTM, partial periods) ───────────────────────
    # TTM = Trailing Twelve Months (current partial year — not a full FY)
    # "9m", "15m" = companies that changed fiscal year mid-period
    # All produce PARSE_ERROR years and must be excluded from the database.
    if year_col and year_col in df.columns and table_name != "documents":
        before_drop = len(df)
        df = df[df[year_col] != "PARSE_ERROR"].reset_index(drop=True)
        dropped = before_drop - len(df)
        if dropped > 0:
            logger.info("  %-20s: dropped %d non-annual rows (TTM/partial periods)",
                        table_name, dropped)
    
    logger.info("  %-20s clean rows: %d", table_name, len(df))
    return df


# ── Load all 12 files ─────────────────────────────────────────────────────

def load_all() -> dict[str, pd.DataFrame]:
    """
    Load all 12 Excel source files and return as a dictionary of DataFrames.

    Load order matters: companies must be loaded first so FK checks
    in the validator have the reference set available.

    Returns:
        dict: {table_name: DataFrame} for all 12 tables.
              Returns partial results if some files fail — does not halt.
    """
    load_order = [
        # Dimension first (FK parent)
        "companies",
        # Core time-series
        "profitandloss", "balancesheet", "cashflow",
        # Partial-coverage core files
        "analysis", "documents", "prosandcons",
        # Supporting files
        "sectors", "stock_prices", "market_cap",
        "financial_ratios", "peer_groups",
    ]

    results: dict[str, pd.DataFrame] = {}
    failures: list[str] = []

    print("\n" + "="*60)
    print("  NIFTY 100 — Excel File Loader")
    print("="*60)

    for table_name in load_order:
        try:
            df = load_file(table_name)
            results[table_name] = df
        except FileNotFoundError as e:
            logger.error("MISSING FILE — %s: %s", table_name, e)
            failures.append(table_name)
        except Exception as e:
            logger.error("LOAD ERROR — %s: %s", table_name, e)
            failures.append(table_name)

    
    # ── Filter orphan company_ids from all child tables ────────────────────
    # 8 companies appear in financial statement files but not in companies.xlsx
    # (full Nifty 100 vs the 92-company filtered master list).
    # Remove their rows from all child tables to maintain FK integrity (DQ-03).
    if "companies" in results:
        comp_df   = results["companies"]
        id_col    = "id" if "id" in comp_df.columns else "company_id"
        valid_ids = set(comp_df[id_col].dropna().unique())

        for tname in list(results.keys()):
            if tname == "companies":
                continue
            df = results[tname]
            if "company_id" not in df.columns:
                continue
            before = len(df)
            results[tname] = (df[df["company_id"].isin(valid_ids)]
                              .reset_index(drop=True))
            removed = before - len(results[tname])
            if removed > 0:
                logger.info("  Filtered %d orphan rows from %-20s",
                            removed, tname)

    # ── Deduplicate (company_id, year) pairs ──────────────────────────────
    # DQ-02: keep last occurrence per spec. Log count per table.
    time_series_tables = ["profitandloss", "balancesheet", "cashflow",
                          "financial_ratios"]
    for tname in time_series_tables:
        if tname not in results:
            continue
        df = results[tname]
        if "company_id" not in df.columns or "year" not in df.columns:
            continue
        before = len(df)
        results[tname] = (df.drop_duplicates(subset=["company_id", "year"],
                                              keep="last")
                           .reset_index(drop=True))
        removed = before - len(results[tname])
        if removed > 0:
            logger.info("  DQ-02 dedup: removed %d duplicate rows from %-20s",
                        removed, tname)
    
    
    return results


# ── Load audit CSV ─────────────────────────────────────────────────────────

def write_load_audit(dfs: dict[str, pd.DataFrame]) -> None:
    """
    Write output/load_audit.csv with per-table row counts.
    This is a required Sprint 1 deliverable.

    Columns: table, source_file, rows_loaded, status, timestamp
    """
    import csv
    from datetime import datetime

    audit_path = OUTPUT_DIR / "load_audit.csv"
    timestamp  = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = []
    for table_name, cfg in ALL_FILES.items():
        if table_name in dfs:
            row_count = len(dfs[table_name])
            status    = "OK"
        else:
            row_count = 0
            status    = "FAILED"

        rows.append({
            "table":       table_name,
            "source_file": cfg["file"],
            "rows_loaded": row_count,
            "status":      status,
            "timestamp":   timestamp,
        })

    with open(audit_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"\n  Load audit saved → {audit_path}")


# ── Main ──────────────────────────────────────────────────────────────────

def main():
    dfs = load_all()

    print(f"\n{'='*60}")
    print(f"  LOAD SUMMARY  ({len(dfs)}/12 files loaded)")
    print(f"{'='*60}")
    print(f"  {'Table':<22} {'Rows':>7}   {'Columns':>8}")
    print(f"  {'-'*42}")

    for name, df in dfs.items():
        print(f"  {name:<22} {len(df):>7,}   {len(df.columns):>8}")

    write_load_audit(dfs)

    # Quick check: companies should have exactly 92 rows
    if "companies" in dfs:
        n = len(dfs["companies"])
        status = "✓" if n == 92 else f"✗ expected 92"
        print(f"\n  Companies count: {n}  {status}")

    print(f"\n  Next: python src/etl/validator.py  (Day 3)")
    return dfs


if __name__ == "__main__":
    main()