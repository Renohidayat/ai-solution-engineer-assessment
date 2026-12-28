"""Jalankan semua test, satu proses pytest per folder.

Dipisah karena tiap opsi punya package bernama `app`; dalam satu proses
Python hanya akan memuat salah satunya.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUITES = ["shared", "option-a", "option-b", "option-c", "option-d"]


def main() -> int:
    results = {}
    for suite in SUITES:
        tests = ROOT / suite / "tests"
        if not list(tests.rglob("test_*.py")):
            results[suite] = "BELUM ADA TEST"
            continue
        print(f"\n=== {suite} ===", flush=True)
        command = [sys.executable, "-m", "pytest", str(tests), "-q"]
        code = subprocess.run(command, cwd=ROOT).returncode
        results[suite] = "LULUS" if code == 0 else "GAGAL"

    print("\n=== Ringkasan ===")
    for suite, status in results.items():
        print(f"{suite:10} {status}")
    return 1 if "GAGAL" in results.values() else 0


if __name__ == "__main__":
    sys.exit(main())
