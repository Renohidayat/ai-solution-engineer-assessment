"""CLI Option B: generate, ingest, obligations, ask, section."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPTION_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OPTION_DIR))

from app.db import ingest_docs
from app.generate import generate_documents
from app.qa import (
    AccessDeniedError,
    SectionNotFoundError,
    ask_question,
    get_section,
    list_obligations,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Option B: Regulatory & Document CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--data-dir", default=str(OPTION_DIR / "data"))

    p_ing = sub.add_parser("ingest")
    p_ing.add_argument("--data-dir", default=str(OPTION_DIR / "data"))
    p_ing.add_argument("--db", default=str(OPTION_DIR / "data" / "regulatory.db"))

    p_ob = sub.add_parser("obligations")
    p_ob.add_argument("--db", default=str(OPTION_DIR / "data" / "regulatory.db"))
    p_ob.add_argument("--role", default="viewer")

    p_ask = sub.add_parser("ask")
    p_ask.add_argument("--db", default=str(OPTION_DIR / "data" / "regulatory.db"))
    p_ask.add_argument("--role", default="viewer")
    p_ask.add_argument("--q", required=True)

    p_sec = sub.add_parser("section")
    p_sec.add_argument("--db", default=str(OPTION_DIR / "data" / "regulatory.db"))
    p_sec.add_argument("--role", default="viewer")
    p_sec.add_argument("--ref", required=True)

    args = parser.parse_args()
    if args.cmd == "generate":
        docs = generate_documents(Path(args.data_dir))
        print(json.dumps({"generated_docs": docs}, indent=2))
        return 0
    if args.cmd == "ingest":
        counts = ingest_docs(Path(args.data_dir), Path(args.db))
        print(json.dumps({"ingest": counts}, indent=2))
        return 0

    try:
        if args.cmd == "obligations":
            payload = {"role": args.role, "obligations": list_obligations(Path(args.db), args.role)}
        elif args.cmd == "ask":
            payload = ask_question(Path(args.db), args.role, args.q)
        else:
            payload = get_section(Path(args.db), args.ref, args.role)
    except (AccessDeniedError, SectionNotFoundError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 2

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
