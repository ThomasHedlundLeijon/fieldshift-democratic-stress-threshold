"""Synchronise approved public metadata from the authoritative FSRI sources (FSRI-WEB-AUTOMATION-001, s. 11).

    python -I tools/sync_research_registry.py [--commit REV] [--online] [--dry-run] [--report PATH]

Reads committed VS-WORLD artefacts and the Zenodo allowlist (cache; live read-only API with --online), updates the
generated projections idempotently and prints the change classification. Exit 0: NO_CHANGE or UPDATE_AVAILABLE;
2: BLOCKED; 3: another run holds the lock.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine import sync  # noqa: E402
from fsri_engine.util import LockBusy, dump_json, write_atomic  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--online", action="store_true", help="read the public Zenodo API (GET only)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report")
    a = ap.parse_args()
    try:
        rep = sync.run(commit=a.commit, online=a.online, write=not a.dry_run)
    except LockBusy as exc:
        print(f"BUSY {exc}")
        return 3
    print(f"OVERALL {rep['overall']}")
    for c in rep["changes"]:
        print(f"  {c['class']:26} {c['source']:24} {c['detail']}  -> {', '.join(c['affects'])}")
    for p in rep["problems"]:
        print(f"  PROBLEM {p}")
    if a.report:
        write_atomic(a.report, dump_json(rep))
    return 2 if rep["overall"] == "BLOCKED" else 0


if __name__ == "__main__":
    sys.exit(main())
