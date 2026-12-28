"""CLI Option A: generate, ingest, score."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPTION_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OPTION_DIR))

from app.db import ingest_dir
from app.generate import DEFAULT_AS_OF, SEED, generate_dataset
from app.scoring import (
    CustomerNotFoundError,
    InvalidInputError,
    get_quarantine_summary,
    score_customer,
    score_queue,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Option A: Fraud & Risk CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--data-dir", default=str(OPTION_DIR / "data"))
    p_gen.add_argument("--seed", type=int, default=SEED)

    p_ing = sub.add_parser("ingest")
    p_ing.add_argument("--data-dir", default=str(OPTION_DIR / "data"))
    p_ing.add_argument("--db", default=str(OPTION_DIR / "data" / "fraud_risk.db"))

    p_sc = sub.add_parser("score")
    p_sc.add_argument("--db", default=str(OPTION_DIR / "data" / "fraud_risk.db"))
    p_sc.add_argument("--as-of", default=DEFAULT_AS_OF)
    p_sc.add_argument("--method", default="rule", choices=["rule", "alt"])
    p_sc.add_argument("--limit", type=int, default=20)
    p_sc.add_argument("--customer-id", default=None)
    p_sc.add_argument("--out", default=None)

    args = parser.parse_args()
    if args.cmd == "generate":
        counts = generate_dataset(Path(args.data_dir), seed=args.seed)
        print(json.dumps({"generated": counts, "seed": args.seed}, indent=2))
        return 0
    if args.cmd == "ingest":
        stats = ingest_dir(Path(args.data_dir), Path(args.db))
        quarantine = get_quarantine_summary(Path(args.db))
        print(json.dumps({"ingest": stats, "quarantine": quarantine}, indent=2))
        return 0

    try:
        if args.customer_id:
            payload = score_customer(Path(args.db), args.customer_id, args.as_of)
        else:
            payload = score_queue(Path(args.db), args.as_of, method=args.method, limit=args.limit)
    except (CustomerNotFoundError, InvalidInputError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    text = json.dumps(payload, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
