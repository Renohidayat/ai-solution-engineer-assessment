"""CLI Option D: generate, scan, overview, review."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPTION_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OPTION_DIR))

from app.generate import SEED, generate_dataset
from app.scanner import get_overview, load_registry, review_finding, scan_all_sources


def main() -> int:
    parser = argparse.ArgumentParser(description="Option D: Data Governance CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--data-dir", default=str(OPTION_DIR / "data"))
    p_gen.add_argument("--seed", type=int, default=SEED)

    p_sc = sub.add_parser("scan")
    p_sc.add_argument("--data-dir", default=str(OPTION_DIR / "data"))
    p_sc.add_argument("--db", default=str(OPTION_DIR / "data" / "governance.db"))

    p_ov = sub.add_parser("overview")
    p_ov.add_argument("--db", default=str(OPTION_DIR / "data" / "governance.db"))

    p_rev = sub.add_parser("review")
    p_rev.add_argument("--db", default=str(OPTION_DIR / "data" / "governance.db"))
    p_rev.add_argument("--finding-id", required=True)
    p_rev.add_argument("--decision", required=True)
    p_rev.add_argument("--actor", default="privacy_reviewer")
    p_rev.add_argument("--action", default=None)
    p_rev.add_argument("--note", default="")

    args = parser.parse_args()
    if args.cmd == "generate":
        print(json.dumps(generate_dataset(Path(args.data_dir), seed=args.seed), indent=2))
        return 0
    if args.cmd == "scan":
        n = load_registry(Path(args.data_dir), Path(args.db))
        stats = scan_all_sources(Path(args.db))
        print(json.dumps({"registered": n, "scan": stats}, indent=2))
        return 0
    if args.cmd == "overview":
        print(json.dumps(get_overview(Path(args.db)), indent=2))
        return 0

    try:
        res = review_finding(Path(args.db), args.finding_id, args.decision, args.actor, args.action, args.note)
    except (ValueError, LookupError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
