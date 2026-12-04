"""Record an owner approval for one registry entry, bound to the SHA-256 of its current public content.

  python tools/approve_content.py --id FSRI-PRJ-DEMSHIFT --reference FSRI-B15 [--dry-run]
  python tools/approve_content.py --id FSRI-UI-EN --reference FSRI-B19   (interface text, also FSRI-UI-SV)

Owner only. The tool refuses to run without an interactive terminal (so CI, scheduled jobs and agents cannot use
it), asks the owner to type the entry ID and the content hash prefix shown on screen, and records
approved_by = "Thomas Hedlund Leijon". Changing the entry later invalidates the approval automatically.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine import policy as pol  # noqa: E402
from fsri_engine import registry as regmod  # noqa: E402
from fsri_engine.util import CONTENT, REGISTRY, dump_json, read_json, write_atomic  # noqa: E402

OWNER = "Thomas Hedlund Leijon"


def record(entry, reference, kind="OWNER_DECISION", approved_by=OWNER, flow=None, today=None, path=None):
    path = path or REGISTRY / "approvals.json"
    data = read_json(path)
    rec = {"entry_id": entry["id"], "kind": kind, "content_sha256": pol.content_hash(entry),
           "change_category": entry["change_category"], "reference": reference, "approved_by": approved_by,
           "date": (today or dt.date.today()).isoformat()}
    if flow:
        rec["flow"] = flow
    if any(r["entry_id"] == rec["entry_id"] and r["content_sha256"] == rec["content_sha256"] and r["kind"] == kind
           for r in data["approvals"]):
        return None
    data["approvals"].append(rec)
    data["approvals"].sort(key=lambda r: (r["entry_id"], r["date"], r["content_sha256"]))
    write_atomic(path, dump_json(data))
    return rec


def interface_entry(eid):
    for lang, ui_id in pol.INTERFACE_IDS.items():
        if ui_id == eid:
            return pol.interface_entry(lang, read_json(CONTENT / lang / "site.json"))
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--id", required=True)
    ap.add_argument("--reference", required=True, help="decision number in BESLUTSLOGG_FSRI.md, e.g. FSRI-B15")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    reg = regmod.load()
    errors = regmod.check(reg)
    if errors:
        print("REFUSED: registry invalid:", errors[:5])
        return 2
    entry = reg.get(a.id) or interface_entry(a.id)
    if not entry:
        print(f"REFUSED: unknown id {a.id}")
        return 2
    h = pol.content_hash(entry)
    print(json.dumps(pol.public_content(entry), ensure_ascii=False, indent=1))
    print(f"\ncontent SHA-256 {h}\ncategory {entry['change_category']}  reference {a.reference}")
    if a.dry_run:
        return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("REFUSED: owner approvals are recorded only interactively by the owner")
        return 2
    if input("Type the entry ID to approve: ").strip() != a.id or input("Type the first 8 hash characters: ").strip() != h[:8]:
        print("REFUSED: confirmation did not match; nothing recorded")
        return 2
    rec = record(entry, a.reference)
    print("recorded" if rec else "already recorded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
