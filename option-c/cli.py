"""CLI Option C: generate, seed, status, approve, execute."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPTION_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OPTION_DIR))

from app.generate import generate_dataset
from app.workflow import (
    InvalidTransitionError,
    RequestNotFoundError,
    UnauthorizedApproverError,
    approve_request,
    execute_request,
    list_state,
    seed_requests,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Option C: Agentic Workforce CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--data-dir", default=str(OPTION_DIR / "data"))

    p_seed = sub.add_parser("seed")
    p_seed.add_argument("--data-dir", default=str(OPTION_DIR / "data"))
    p_seed.add_argument("--db", default=str(OPTION_DIR / "data" / "workforce.db"))

    p_st = sub.add_parser("status")
    p_st.add_argument("--db", default=str(OPTION_DIR / "data" / "workforce.db"))

    p_ap = sub.add_parser("approve")
    p_ap.add_argument("--db", default=str(OPTION_DIR / "data" / "workforce.db"))
    p_ap.add_argument("--request-id", required=True)
    p_ap.add_argument("--approver-id", required=True)
    p_ap.add_argument("--decision", default="approve", choices=["approve", "reject"])

    p_ex = sub.add_parser("execute")
    p_ex.add_argument("--db", default=str(OPTION_DIR / "data" / "workforce.db"))
    p_ex.add_argument("--request-id", required=True)
    p_ex.add_argument("--simulate-failure", default="none", choices=["none", "fail_before_commit", "timeout_after_commit"])

    args = parser.parse_args()
    if args.cmd == "generate":
        print(json.dumps(generate_dataset(Path(args.data_dir)), indent=2))
        return 0
    if args.cmd == "seed":
        print(json.dumps(seed_requests(Path(args.db), Path(args.data_dir)), indent=2))
        return 0
    if args.cmd == "status":
        print(json.dumps(list_state(Path(args.db)), indent=2))
        return 0

    try:
        if args.cmd == "approve":
            payload = approve_request(Path(args.db), args.request_id, args.approver_id, args.decision)
        else:
            payload = execute_request(Path(args.db), args.request_id, simulate_failure=args.simulate_failure)
    except (UnauthorizedApproverError, InvalidTransitionError, RequestNotFoundError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 2

    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
