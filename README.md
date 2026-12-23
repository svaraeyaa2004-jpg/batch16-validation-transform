# Batch 16 Python Task 7: Source File Validation, Cleansing & Transformation

Life Sciences commercial operations pipeline (`src/validate_clean_transform.py`) for validating pharmacy order CSV feeds, quarantining rule failures, loading clean rows into PostgreSQL (`stg_clean_pharmacy_orders`), archiving processed files, and reconciling batch counts[cite: 3].

## Folder Structure

- `config/`: `settings.example.ini` (template) and local `settings.ini` (git-ignored)[cite: 3]
- `data/`: `incoming/`, `archive/`, and `rejected/` CSV routing folders[cite: 3]
- `sql/`: `create_clean_orders_table.sql` DDL script[cite: 3]
- `src/`: `validate_clean_transform.py`[cite: 3]
- `output/`: `quarantined_orders.csv` (git-ignored)[cite: 3]
- `logs/`: `validation_transform.log` (git-ignored)[cite: 3]

## Run Locally

1. Create and activate `.venv`, then install `requirements.txt`[cite: 3].
2. Copy `config/settings.example.ini` to `config/settings.ini` and set local DB credentials[cite: 3].
3. Run `python .\src\validate_clean_transform.py`[cite: 3].

## Reconciliation Check

Verifies `source_rows = loaded_rows + quarantined_rows + duplicate_rows + cancelled_rows` and logs the result in `logs/validation_transform.log`[cite: 3].