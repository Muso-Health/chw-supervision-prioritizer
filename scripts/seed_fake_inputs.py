"""Writes deterministic synthetic rows of chw_priority_inputs as JSON records.

python scripts/seed_fake_inputs.py --out fake_inputs.json
PRIORITIZER_FAKE_INPUTS_PATH=fake_inputs.json uvicorn main:app --app-dir src
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.records import record_from_row
from prioritizer.infrastructure.inputs.synthetic import generate_rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--end-month", default="2026-11")
    parser.add_argument("--months", type=int, default=6)
    parser.add_argument("--out", type=Path, help="output file (default: stdout)")
    args = parser.parse_args(argv)
    rows = generate_rows(seed=args.seed, end=Month.parse(args.end_month), months=args.months)
    text = json.dumps([record_from_row(r) for r in rows], indent=1)
    if args.out is None:
        print(text)
    else:
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
