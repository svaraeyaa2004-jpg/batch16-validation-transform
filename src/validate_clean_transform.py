# Batch 16 Python Task 7: Source File Validation, Cleansing & Transformation
# Life Sciences Commercial Operations pipeline.

import configparser
import logging
import shutil
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text


# =====================================================================
# PART A: Configuration, Logging & Table Initialization
# =====================================================================

# Function: load_config (Part A) - Reads settings.ini into a ConfigParser object.
def load_config(config_path: Path) -> configparser.ConfigParser:
    # Part A.1: Instantiate ConfigParser.
    parser = configparser.ConfigParser()
    # Part A.2: Fail early if the configuration file does not exist.
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    # Part A.3: Parse configuration values with UTF-8 encoding.
    parser.read(config_path, encoding="utf-8")
    # Part A.4: Return parsed configuration object.
    return parser


# Function: ensure_directories (Part A) - Creates required output and log folders.
def ensure_directories(paths: dict[str, Path]) -> None:
    # Part A.1: Loop over required directory keys.
    for key in ("archive_dir", "rejected_dir", "output_dir", "logs_dir"):
        # Part A.2: Create directory and parents if they do not exist.
        paths[key].mkdir(parents=True, exist_ok=True)


# Function: setup_logging (Part A) - Configures console and file logging.
def setup_logging(log_file: Path) -> logging.Logger:
    # Part A.1: Create or retrieve named logger and reset existing handlers.
    logger = logging.getLogger("validate_clean_transform")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    # Part A.2: Define log message format matching the bootcamp standard.
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%d/%m/%Y %H:%M:%S",
    )

    # Part A.3: Attach stdout stream handler for live terminal output.
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    # Part A.4: Attach file handler to persist logs/validation_transform.log.
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # Part A.5: Return configured logger.
    return logger


# Function: build_engine (Part A) - Builds SQLAlchemy engine for Postgres or SQLite.
def build_engine(db_cfg: configparser.SectionProxy, repo_root: Path):
    # Part A.1: Check for optional SQLite fallback URL.
    sqlite_url = db_cfg.get("sqlite_url", fallback="").strip()
    if sqlite_url:
        # Part A.2: Resolve relative SQLite path against repository root.
        if sqlite_url.startswith("sqlite:///") and not sqlite_url.startswith("sqlite:////"):
            rel = sqlite_url.replace("sqlite:///", "", 1)
            sqlite_url = f"sqlite:///{(repo_root / rel).as_posix()}"
        return create_engine(sqlite_url, future=True)

    # Part A.3: Read PostgreSQL connection parameters from settings.ini.
    host = db_cfg["host"]
    port = db_cfg["port"]
    dbname = db_cfg["dbname"]
    user = db_cfg["user"]
    password = db_cfg["password"]

    # Part A.4: Construct and return PostgreSQL SQLAlchemy engine.
    url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{dbname}"
    return create_engine(url, future=True)


# Function: initialize_table (Part A) - Runs DDL SQL to create staging table.
def initialize_table(engine, sql_file: Path, logger: logging.Logger) -> None:
    # Part A.1: Read SQL DDL file contents.
    sql_text = sql_file.read_text(encoding="utf-8")
    # Part A.2: Execute each non-empty SQL statement inside a transaction.
    with engine.begin() as conn:
        for statement in [s.strip() for s in sql_text.split(";") if s.strip()]:
            conn.execute(text(statement))
    # Part A.3: Log table readiness.
    logger.info("Table available: stg_clean_pharmacy_orders")


# =====================================================================
# PART B: File-Level Validation Gate
# =====================================================================

# Function: validate_file_gate (Part B) - Checks byte size and required CSV headers.
def validate_file_gate(
    csv_path: Path,
    min_size_bytes: int,
    required_columns: list[str],
    rejected_dir: Path,
    logger: logging.Logger,
) -> bool:
    # Part B.1: File Size Gate - reject files smaller than min_size_bytes.
    file_size = csv_path.stat().st_size
    if file_size < min_size_bytes:
        logger.warning(
            "Rejected %s: size %d bytes < minimum %d bytes",
            csv_path.name,
            file_size,
            min_size_bytes,
        )
        shutil.move(str(csv_path), str(rejected_dir / csv_path.name))
        return False

    # Part B.2: Header Integrity Gate - read only nrows=0 to verify columns.
    header_cols = [
        c.strip().lower() for c in pd.read_csv(csv_path, nrows=0).columns
    ]
    missing = [c for c in required_columns if c.lower() not in header_cols]

    # Part B.3: Rejection Routing - log reason and move invalid file to rejected/.
    if missing:
        logger.warning(
            "Rejected %s: missing required columns %s",
            csv_path.name,
            missing,
        )
        shutil.move(str(csv_path), str(rejected_dir / csv_path.name))
        return False

    # Part B.4: File passed both pre-read validation gates.
    return True


# =====================================================================
# PART C: Data Cleansing & Transformation (pandas)
# =====================================================================

# Function: cleanse_dataframe (Part C) - Normalizes text, dates, types, and duplicates.
def cleanse_dataframe(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, int]:
    # Part C.1: Copy DataFrame and standardize column names.
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]

    # Part C.2: Text Normalization - trim whitespace and uppercase text columns.
    text_cols = ["order_id", "drug_code", "hcp_name", "territory", "order_status"]
    for col in text_cols:
        df[col] = df[col].astype(str).str.strip().str.upper()

    # Part C.3: Rebate Default Handling - replace blanks/missing values with 0.0.
    rebate_raw = df["rebate_pct"].replace(r"^\s*$", pd.NA, regex=True)
    df["rebate_pct"] = pd.to_numeric(rebate_raw, errors="coerce").fillna(0.0).astype("float64")

    # Part C.4: Type Casting - enforce int64 and float64 on numeric fields.
    df["vials_qty"] = pd.to_numeric(df["vials_qty"], errors="raise").astype("int64")
    df["unit_price_usd"] = pd.to_numeric(df["unit_price_usd"], errors="raise").astype("float64")

    # Part C.5: Date Parsing - normalize mixed formats into ISO YYYY-MM-DD strings.
    df["order_date"] = pd.to_datetime(
        df["order_date"].astype(str).str.strip(),
        dayfirst=True,
        format="mixed",
    ).dt.strftime("%Y-%m-%d")

    # Part C.6: Deduplication - keep latest order_id record and log dropped count.
    before_dedup = len(df)
    df = df.drop_duplicates(subset=["order_id"], keep="last").reset_index(drop=True)
    duplicate_rows = before_dedup - len(df)
    logger.info("Duplicate rows dropped: %d", duplicate_rows)

    # Part C.7: Return cleansed DataFrame and duplicate count.
    return df, duplicate_rows


# =====================================================================
# PART D: Row-Level Quarantine Rules
# =====================================================================

# Function: split_quarantine_and_active (Part D) - Quarantines rule failures and counts cancellations.
def split_quarantine_and_active(
    df: pd.DataFrame,
    max_rebate_pct: float,
    logger: logging.Logger,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    # Part D.1: Quantity & Rebate Business Rules - collect rejection reasons per row.
    reasons = []
    for _, row in df.iterrows():
        row_reasons = []
        if row["vials_qty"] <= 0:
            row_reasons.append("INVALID_QTY")
        if row["rebate_pct"] < 0.0 or row["rebate_pct"] > max_rebate_pct:
            row_reasons.append("REBATE_OUT_OF_RANGE")
        reasons.append(";".join(row_reasons))

    # Part D.2: Attach rejection_reason and split quarantined vs. non-quarantined rows.
    df = df.copy()
    df["rejection_reason"] = reasons
    quarantined_df = df[df["rejection_reason"] != ""].copy()
    remaining_df = df[df["rejection_reason"] == ""].drop(columns=["rejection_reason"]).copy()

    # Part D.3: Status Filtering - exclude CANCELLED orders from DB persistence.
    cancelled_mask = remaining_df["order_status"] == "CANCELLED"
    cancelled_rows = int(cancelled_mask.sum())
    clean_df = remaining_df[~cancelled_mask].copy()

    # Part D.4: Log quarantine and cancellation counts.
    logger.info(
        "Quarantined rows: %d | Cancelled rows filtered: %d",
        len(quarantined_df),
        cancelled_rows,
    )
    return clean_df, quarantined_df, cancelled_rows


# =====================================================================
# PART E: Derived Metrics, Idempotent DB Load, Archiving & Reconciliation
# =====================================================================

# Function: compute_commercial_metrics (Part E) - Calculates gross and net USD amounts.
def compute_commercial_metrics(clean_df: pd.DataFrame) -> pd.DataFrame:
    # Part E.1: Copy clean DataFrame.
    df = clean_df.copy()
    # Part E.2: Compute gross_amount_usd rounded to 2 decimal places.
    df["gross_amount_usd"] = (df["vials_qty"] * df["unit_price_usd"]).round(2)
    # Part E.3: Compute net_amount_usd after rebate discount.
    df["net_amount_usd"] = (
        df["gross_amount_usd"] * (1.0 - (df["rebate_pct"] / 100.0))
    ).round(2)
    # Part E.4: Convert order_date to Python date objects for DB insertion.
    df["order_date"] = pd.to_datetime(df["order_date"]).dt.date
    # Part E.5: Return DataFrame with derived metrics.
    return df


# Function: write_quarantine_csv (Part E) - Exports quarantined rows to CSV.
def write_quarantine_csv(quarantined_df: pd.DataFrame, quarantine_path: Path) -> None:
    # Part E.1: Write quarantined DataFrame to output/quarantined_orders.csv.
    quarantined_df.to_csv(quarantine_path, index=False)


# Function: load_clean_orders_idempotent (Part E) - Truncates and reloads staging table.
def load_clean_orders_idempotent(engine, clean_df: pd.DataFrame, logger: logging.Logger) -> int:
    # Part E.1: Run TRUNCATE and transactional append inside engine.begin().
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE stg_clean_pharmacy_orders"))
        if not clean_df.empty:
            clean_df.to_sql(
                name="stg_clean_pharmacy_orders",
                con=conn,
                if_exists="append",
                index=False,
            )
    # Part E.2: Log loaded row count and return it.
    logger.info("Rows loaded into stg_clean_pharmacy_orders: %d", len(clean_df))
    return len(clean_df)


# Function: run_pipeline (Parts A-E) - Orchestrates validation, ETL, archiving, and audit.
def run_pipeline() -> None:
    # Part A: Load configuration, resolve paths, create directories, and start logger.
    repo_root = Path(__file__).resolve().parent.parent
    cfg = load_config(repo_root / "config" / "settings.ini")
    paths = {
        "incoming_dir": repo_root / cfg["paths"]["incoming_dir"],
        "archive_dir": repo_root / cfg["paths"]["archive_dir"],
        "rejected_dir": repo_root / cfg["paths"]["rejected_dir"],
        "quarantine_csv": repo_root / cfg["paths"]["quarantine_csv"],
        "sql_init_file": repo_root / cfg["paths"]["sql_init_file"],
        "log_file": repo_root / cfg["paths"]["log_file"],
        "output_dir": (repo_root / cfg["paths"]["quarantine_csv"]).parent,
        "logs_dir": (repo_root / cfg["paths"]["log_file"]).parent,
    }
    ensure_directories(paths)
    logger = setup_logging(paths["log_file"])

    # Part A (Log): Start pipeline and initialize database table.
    logger.info("validate_clean_transform.py started")
    logger.info("Step 1: Reading configuration and ensuring directories started.")
    logger.info("Step 1 completed successfully.")
    logger.info("Step 2: Connecting to database and initializing table started.")
    engine = build_engine(cfg["database"], repo_root)
    initialize_table(engine, paths["sql_init_file"], logger)
    logger.info("Step 2 completed successfully.")

    # Part B (Setup): Read validation thresholds and discover incoming CSV files.
    min_size = cfg["validation"].getint("min_file_size_bytes", fallback=50)
    max_rebate = cfg["validation"].getfloat("max_rebate_pct", fallback=25.0)
    required_cols = [
        c.strip() for c in cfg["validation"]["required_columns"].split(",") if c.strip()
    ]
    csv_files = sorted(paths["incoming_dir"].glob("*.csv"))
    all_quarantined = []
    total_source = total_loaded = total_quarantined = total_dups = total_cancelled = 0

    # Part B-E (Loop): Process each CSV file through gate, cleansing, quarantine, and load.
    for csv_path in csv_files:
        # Part B: Gate check.
        logger.info("Step 3: Validating file %s started.", csv_path.name)
        if not validate_file_gate(csv_path, min_size, required_cols, paths["rejected_dir"], logger):
            continue
        logger.info("Step 3 completed successfully.")

        raw_df = pd.read_csv(csv_path)
        source_rows = len(raw_df)

        # Part C: Cleansing and deduplication.
        logger.info("Step 4: Cleansing and transforming %s started.", csv_path.name)
        clean_prep, dup_rows = cleanse_dataframe(raw_df, logger)
        logger.info("Step 4 completed successfully.")

        # Part D: Quarantine and cancellation filtering.
        logger.info("Step 5: Applying quarantine and cancellation rules started.", csv_path.name)
        active_df, q_df, cancelled_rows = split_quarantine_and_active(clean_prep, max_rebate, logger)
        logger.info("Step 5 completed successfully.")

        # Part E: Metrics calculation, DB load, and archiving.
        logger.info("Step 6: Calculating metrics and loading database started.", csv_path.name)
        final_df = compute_commercial_metrics(active_df)
        loaded_rows = load_clean_orders_idempotent(engine, final_df, logger)
        shutil.move(str(csv_path), str(paths["archive_dir"] / csv_path.name))
        logger.info("Archived file: %s", csv_path.name)
        logger.info("Step 6 completed successfully.")

        # Part E (Totals): Accumulate batch reconciliation counters.
        all_quarantined.append(q_df)
        total_source += source_rows
        total_loaded += loaded_rows
        total_quarantined += len(q_df)
        total_dups += dup_rows
        total_cancelled += cancelled_rows

    # Part E (Quarantine Export): Combine and write quarantined rows CSV.
    quarantine_combined = (
        pd.concat(all_quarantined, ignore_index=True) if all_quarantined else pd.DataFrame()
    )
    write_quarantine_csv(quarantine_combined, paths["quarantine_csv"])

    # Part E (Reconciliation): Verify and log control-total balance.
    balanced = total_source == (total_loaded + total_quarantined + total_dups + total_cancelled)
    logger.info(
        "Reconciliation: source=%d | loaded=%d | quarantined=%d | dups=%d | cancelled=%d | balanced=%s",
        total_source,
        total_loaded,
        total_quarantined,
        total_dups,
        total_cancelled,
        balanced,
    )


# Function: main entry guard - Executes run_pipeline when run directly.
if __name__ == "__main__":
    run_pipeline()
