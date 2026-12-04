"""Quality gate for the built site. Usage:
  python tools/gate_website.py [--site _site] [--build preview|production] [--out report.json]
With --build the protected VS-WORLD files are hashed before the build and compared after it.
Exit codes: 0 PASS or WARN, 1 FAIL, 2 BLOCKED. WARN items need an owner decision but do not hide anything.
The separation pattern comes from FSRI_SEPARATION_PATTERN (CI secret, or set locally from the private
separation script); without it the separation check is BLOCKED, never PASS.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine import gate  # noqa: E402
from fsri_engine.build import BuildBlocked, build  # noqa: E402
from fsri_engine.util import ROOT  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--site", default=str(ROOT / "_site"))
    ap.add_argument("--build", choices=("preview", "production"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    before = gate.protected_hashes()
    if a.build:
        try:
            build(a.build, a.site)
        except BuildBlocked as exc:
            print(f"BLOCKED: {exc}")
            return 2
    rep = gate.run(a.site, before)
    if a.out:
        Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, c in rep["checks"].items():
        print(f"{c['status']:8} {name:20} {c['detail']}")
        for item in c["items"][:8]:
            print(f"           - {item}")
    print(f"OVERALL {rep['overall']}  artifact {rep['artifact_digest']}")
    return {"PASS": 0, "WARN": 0, "FAIL": 1, "BLOCKED": 2}[rep["overall"]]


if __name__ == "__main__":
    sys.exit(main())
