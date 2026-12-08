"""Writes the deterministic synthetic rows of the inputs fact table: as JSON records, or
loaded into BigQuery (the same rows the fake inputs reader serves).

python scripts/seed_fake_inputs.py --out fake_inputs.json
PRIORITIZER_FAKE_INPUTS_PATH=fake_inputs.json uvicorn main:app --app-dir src
python scripts/seed_fake_inputs.py --to-bigquery --project my-project --dataset chw_priority
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from config.settings import Settings
from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.bigquery_export import (
    GoogleBigQueryWarehouse,
    SchemaMismatch,
    TableRef,
    Warehouse,
    export_records,
)
from prioritizer.infrastructure.inputs.synthetic import (
    FAKE_MONTHS,
    generate_rows,
    synthetic_records,
)


def _parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--seed", type=int, default=settings.fake_seed)
    parser.add_argument("--end-month", default=settings.fake_end_month)
    parser.add_argument("--months", type=int, default=FAKE_MONTHS)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--out", type=Path, help="output file (default: stdout)")
    target.add_argument("--to-bigquery", action="store_true", help="load into BigQuery")
    bigquery = parser.add_argument_group("BigQuery (defaults: PRIORITIZER_BIGQUERY_*)")
    bigquery.add_argument("--project", default=settings.bigquery_project)
    bigquery.add_argument("--dataset", default=settings.bigquery_dataset)
    bigquery.add_argument("--table", default=settings.bigquery_table)
    bigquery.add_argument("--location", default="EU", help="for a new dataset (default: EU)")
    bigquery.add_argument(
        "--replace", action="store_true", help="overwrite the table's rows instead of appending"
    )
    return parser


def main(argv: Sequence[str] | None = None, *, warehouse: Warehouse | None = None) -> int:
    parser = _parser(Settings())
    args = parser.parse_args(argv)
    rows = generate_rows(seed=args.seed, end=Month.parse(args.end_month), months=args.months)
    records = synthetic_records(rows)
    if not args.to_bigquery:
        text = json.dumps(records, indent=1)
        if args.out is None:
            print(text)
        else:
            args.out.write_text(text + "\n", encoding="utf-8")
        return 0
    if not (args.project and args.dataset and args.table):
        parser.error("--to-bigquery needs --project, --dataset and --table (or their settings)")
    if warehouse is None:
        try:
            warehouse = GoogleBigQueryWarehouse(args.project)
        except ImportError:
            parser.error('--to-bigquery needs the bigquery extra: pip install -e ".[bigquery]"')
    ref = TableRef(args.project, args.dataset, args.table)
    try:
        result = export_records(
            warehouse, ref, records, location=args.location, replace=args.replace
        )
    except SchemaMismatch as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    created = [
        name
        for name, done in (("dataset", result.dataset_created), ("table", result.table_created))
        if done
    ]
    note = f" (created {' and '.join(created)})" if created else ""
    print(f"loaded {result.rows_loaded} rows into {result.table_id}{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
