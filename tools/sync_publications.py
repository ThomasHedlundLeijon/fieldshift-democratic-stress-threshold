"""Zenodo publication projection (read only). FSRI-WEB-AUTOMATION-001, section 12.

    python -I tools/sync_publications.py --seed-from <dir with <recid>/record.json>   # import verified backups
    python -I tools/sync_publications.py [--online]                                  # reconcile + project

Only allowlisted concept records are read; nothing is ever written to Zenodo.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine import zenodo  # noqa: E402
from fsri_engine.util import REGISTRY, dump_json, read_json, write_atomic  # noqa: E402


def seed(directory):
    allow = read_json(REGISTRY / "zenodo_allowlist.json")
    n = 0
    for concept in allow["concepts"]:
        for recid in concept["known_versions"]:
            p = Path(directory) / recid / "record.json"
            if not p.exists():
                print(f"missing backup {p}")
                continue
            rec = zenodo.sanitise(json.loads(p.read_text(encoding="utf-8")), concept, allow["expected_creators"])
            n += zenodo.store_cached(rec)
            print(f"seeded {recid} {rec['doi']} v{rec['version']} {rec['publication_date']}")
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed-from")
    ap.add_argument("--online", action="store_true")
    a = ap.parse_args()
    if a.seed_from:
        seed(a.seed_from)
    recs, events, problems = zenodo.reconcile(online=a.online)
    for e in events:
        print(f"{e['class']:20} {e['detail']}")
    for p in problems:
        print(f"PROBLEM {p}")
    changed = write_atomic(REGISTRY / "publications.json", dump_json(zenodo.publications_projection(recs)))
    print("publications.json", "updated" if changed else "unchanged (NO_CHANGE)")
    return 2 if any(e["class"] == "BLOCKED" for e in events) else 0


if __name__ == "__main__":
    sys.exit(main())
