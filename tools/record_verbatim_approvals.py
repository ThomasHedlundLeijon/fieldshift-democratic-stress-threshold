"""Record PUBLISHED_SOURCE_VERBATIM approvals for entries whose every text field is proven to be quoted word for
word from a published source (quotes.py). These approvals only take effect when policy.json has
verbatim_reuse.active = true with an owner mandate; until then they are inert.

  python tools/record_verbatim_approvals.py --reference FSRI-Bxx [--dry-run]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from approve_content import record  # noqa: E402
from fsri_engine import quotes  # noqa: E402
from fsri_engine import registry as regmod  # noqa: E402
from fsri_engine.util import REGISTRY, read_json  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    pol_data = read_json(REGISTRY / "policy.json")
    reuse = pol_data["verbatim_reuse"]
    if not (reuse.get("active") and reuse.get("mandate")):
        print("NOTE: verbatim re-use has no active owner mandate; recorded approvals stay inert until it has one")
        if not a.dry_run:
            print("REFUSED: record only after the owner has activated verbatim_reuse with a mandate")
            return 2
    reg = regmod.load()
    if regmod.check(reg):
        print("REFUSED: registry invalid")
        return 2
    n = 0
    for e in reg.all():
        if not e.get("verbatim") or e.get("publication_status") not in ("PUBLISHED", "APPROVED_FOR_PUBLICATION"):
            continue
        ok, why = quotes.verify_entry(e)
        print(f"{'OK  ' if ok else 'SKIP'} {e['id']}: {why}")
        if ok and not a.dry_run and record(e, a.reference, kind="PUBLISHED_SOURCE_VERBATIM",
                                           approved_by="quotes.py verification under owner mandate " + reuse["mandate"]):
            n += 1
    print(f"{n} approvals recorded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
