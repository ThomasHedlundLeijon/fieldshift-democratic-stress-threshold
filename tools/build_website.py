"""Build fieldshift.org from the registry. Usage: python tools/build_website.py [--mode preview|production] [--out DIR]

Exit codes: 0 built, 2 blocked by policy or validation (nothing is written over a previous good build).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine.build import BuildBlocked, build  # noqa: E402
from fsri_engine.sanitize import UnsafeURL  # noqa: E402
from fsri_engine.util import LockBusy  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("preview", "production"), default="preview")
    ap.add_argument("--out", default=None)
    ap.add_argument("--git-ref", default="HEAD")
    a = ap.parse_args(argv)
    try:
        man = build(a.mode, a.out, a.git_ref)
    except (BuildBlocked, UnsafeURL) as exc:
        print(f"BLOCKED: {exc}")
        return 2
    except LockBusy as exc:
        print(f"BUSY: {exc}")
        return 3
    print(json.dumps({"mode": man["mode"], "files": len(man["files"]), "pages": len(man["generated_pages"]),
                      "artifact_digest": man["artifact_digest"], "registry_digest": man["registry_digest"],
                      "withheld": len(man["withheld"]),
                      "preview_only": sum(1 for d in man["decisions"].values() if d["preview_only"])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
