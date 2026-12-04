"""FSRI Quality Gate for the static site (FSRI-INFRA-001, sections 9, 14 and 33).

Standard library only, so the gate has no unpinned dependencies. Run from the repository root:

    python -I tools/quality_gate.py [--out quality-gate-report.json]

Exit code 0 means no FAIL. Every check reports PASS, FAIL or BLOCKED. A BLOCKED check (for example a
missing separation pattern in CI) also fails the gate, because publication must never pass unchecked.

Checks:
  html        every tracked .html file parses, has <html lang>, a <title>, and no duplicate id attributes
  links       every relative href/src in tracked .html files points to a file that exists in the repo
  a11y        every <img> has an alt attribute; <html lang> is set (WCAG 2.2: 1.1.1, 3.1.1)
  identity    no university or school affiliation names anywhere (decision FSRI-B05)
  language    index.html links to index_sv.html and back (section 9)
  institute   start pages name "FieldShift Research Institute" and "Expanding Humanity's Atlas", and never
              write the two-word form "Field Shift" (FSRI-B16, which replaces the name form in FSRI-B08)
  separation  no identifiers of other organisations; the pattern comes from the environment variable
              FSRI_SEPARATION_PATTERN (a GitHub Actions secret), so this public repository never lists
              them. Locally the owner runs 00_Styrning/kontrollera_separation.py instead. Reviewed false
              positives in website/separation_exceptions.json pass only while the file's SHA-256 and
              match count are exactly as recorded.
  vsworld     the VS-WORLD lock files still match their SHA-256 (python vsworld.py verify)
  manifest    writes a SHA-256 manifest of every published file (site-manifest.json)
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
AFFILIATION = re.compile(r"karlstad|v[äa]rmd[öo]\s*yrkes|v[äa]rmd[öo]gymnas", re.IGNORECASE)
SKIP_PARTS = {".git", "node_modules", "__pycache__", ".venv", "tools"}
# Pages with a known, documented exception are listed here with the reason (never to hide a failure).
KNOWN_ISSUES_FILE = ROOT / "tools" / "quality_gate_known_issues.json"


def tracked_files():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [ROOT / p for p in out.decode("utf-8").split("\0") if p]


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang, self.title, self.in_title = None, "", False
        self.ids, self.dup_ids, self.refs, self.img_no_alt = set(), set(), [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "title":
            self.in_title = True
        if "id" in a and a["id"]:
            (self.dup_ids if a["id"] in self.ids else self.ids).add(a["id"])
        for key in ("href", "src"):
            if a.get(key):
                self.refs.append(a[key])
        if tag == "img" and "alt" not in a:
            self.img_no_alt += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def result(status, detail, items=None):
    return {"status": status, "detail": detail, "items": (items or [])[:200], "count": len(items or [])}


SEPARATION_EXCEPTIONS_FILE = ROOT / "website" / "separation_exceptions.json"


def load_separation_exceptions(path=None):
    """Reviewed false positives, shared with the website gate (tools/fsri_engine/gate.py)."""
    path = path or SEPARATION_EXCEPTIONS_FILE
    return json.loads(path.read_text(encoding="utf-8"))["files"] if path.exists() else {}


def separation_hits(files, rx, exceptions, root=None):
    """Return (hard, reviewed). A file listed in `exceptions` is a reviewed false positive only if its
    SHA-256 and its number of matches are exactly as recorded; any edit or any extra match is a FAIL."""
    root = root or ROOT
    hard, reviewed = [], []
    for p in files:
        if p.stat().st_size >= 50_000_000:
            continue
        data = p.read_bytes()
        n = sum(1 for _ in rx.finditer(data.decode("utf-8", "ignore")))
        if not n:
            continue
        rel = p.relative_to(root).as_posix()
        ex = exceptions.get(rel)
        # Hash as committed (LF): a Windows checkout with core.autocrlf turns LF into CRLF in the working
        # copy. A blob that itself contains CRLF gets a different hash here, so it fails closed.
        digest = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        if ex and ex.get("matches") == n and ex.get("sha256") == digest:
            reviewed.append(f"{rel}: {n} reviewed false positives, hash-locked ({ex.get('status', '?')})")
        else:
            hard.append(f"{rel}: {n} matches")
    return hard, reviewed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="quality-gate-report.json")
    args = ap.parse_args()
    known = json.loads(KNOWN_ISSUES_FILE.read_text(encoding="utf-8")) if KNOWN_ISSUES_FILE.exists() else {}
    files = [p for p in tracked_files() if not (set(p.relative_to(ROOT).parts) & SKIP_PARTS)]
    html_files = [p for p in files if p.suffix.lower() == ".html"]
    existing = {p.relative_to(ROOT).as_posix() for p in files}
    parse_err, no_lang, no_title, dups, broken, no_alt = [], [], [], [], [], []
    pages = {}
    for p in html_files:
        rel = p.relative_to(ROOT).as_posix()
        page = Page()
        try:
            page.feed(p.read_text(encoding="utf-8"))
            page.close()
        except Exception as exc:  # noqa: BLE001
            parse_err.append(f"{rel}: {exc}")
            continue
        pages[rel] = page
        if not page.lang:
            no_lang.append(rel)
        if not page.title.strip():
            no_title.append(rel)
        if page.dup_ids:
            dups.append(f"{rel}: {sorted(page.dup_ids)[:5]}")
        if page.img_no_alt:
            no_alt.append(f"{rel}: {page.img_no_alt}")
        for ref in page.refs:
            u = urlparse(ref)
            if u.scheme or ref.startswith(("#", "//", "mailto:", "javascript:", "data:", "tel:")) or "${" in ref or "{" in ref:
                continue
            target = unquote(u.path)
            if not target:
                continue
            base = Path(rel).parent
            cand = (base / target).as_posix() if not target.startswith("/") else target.lstrip("/")
            cand = os.path.normpath(cand).replace("\\", "/")
            if cand.endswith("/") or cand == ".":
                cand = (cand.rstrip("/") + "/index.html").lstrip("./")
            if cand not in existing and (cand + "/index.html") not in existing:
                broken.append(f"{rel} -> {ref}")

    def known_filter(name, items):
        allowed = set(known.get(name, {}).get("items", []))
        return [i for i in items if i not in allowed]

    checks = {}
    checks["html"] = result("FAIL" if (parse_err or no_title or dups) else "PASS",
                            f"{len(html_files)} HTML files parsed", parse_err + [f"no title: {x}" for x in no_title] + dups)
    b = known_filter("links", broken)
    checks["links"] = result("FAIL" if b else "PASS", "relative links resolve to tracked files", b)
    a11y = known_filter("a11y", [f"no lang: {x}" for x in no_lang] + [f"img without alt: {x}" for x in no_alt])
    checks["a11y"] = result("FAIL" if a11y else "PASS", "img alt and html lang", a11y)
    aff = []
    for p in files:
        if p.suffix.lower() in {".html", ".md", ".json", ".js", ".py", ".cff", ".txt", ".csv", ".css", ".svg"}:
            if AFFILIATION.search(p.read_text(encoding="utf-8", errors="ignore")):
                aff.append(p.relative_to(ROOT).as_posix())
    checks["identity"] = result("FAIL" if aff else "PASS", "no affiliation names (FSRI-B05)", aff)
    en, sv = pages.get("index.html"), pages.get("index_sv.html")
    lang_ok = bool(en and sv and "index_sv.html" in en.refs and any(r in sv.refs for r in ("index.html", "./", "/")))
    checks["language"] = result("PASS" if lang_ok else "FAIL", "index.html <-> index_sv.html language switch")
    missing = []
    for name in ("index.html", "index_sv.html"):
        text = (ROOT / name).read_text(encoding="utf-8") if (ROOT / name).exists() else ""
        for needle in ("FieldShift Research Institute", "Expanding Humanity"):
            if needle.lower() not in text.lower():
                missing.append(f"{name}: '{needle}' missing")
        for m in re.finditer(r"Field[\s\-]+[Ss]hift", text):
            missing.append(f"{name}: two-word form '{m.group(0)}' (FSRI-B16)")
    missing = known_filter("institute", missing)
    checks["institute"] = result("FAIL" if missing else "PASS", "institute name, tagline and one-word FieldShift (FSRI-B16)", missing)
    pattern = os.environ.get("FSRI_SEPARATION_PATTERN", "")
    if not pattern:
        checks["separation"] = result("BLOCKED", "FSRI_SEPARATION_PATTERN is not set; run kontrollera_separation.py locally")
    else:
        rx = re.compile(pattern, re.IGNORECASE)
        hard, reviewed = separation_hits(files, rx, load_separation_exceptions())
        checks["separation"] = result("FAIL" if hard else "PASS",
                                      f"no cross-organisation identifiers; {len(reviewed)} hash-locked reviewed false positives",
                                      hard + reviewed)
    vs = subprocess.run([sys.executable, "-I", "vsworld.py", "verify"], cwd=ROOT / "voteshift-world",
                        capture_output=True, text=True)
    checks["vsworld"] = result("PASS" if vs.returncode == 0 and vs.stdout.strip().endswith("True") else "FAIL",
                               "VS-WORLD lock hashes", [vs.stdout.strip()[-300:], vs.stderr.strip()[-300:]])
    manifest = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}
    (ROOT / "site-manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    checks["manifest"] = result("PASS", f"site-manifest.json with {len(manifest)} SHA-256 entries")
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    overall = "PASS" if all(c["status"] == "PASS" for c in checks.values()) else "FAIL"
    report = {"schema": "fsri-quality-gate/1", "commit": commit, "overall": overall, "checks": checks}
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, c in checks.items():
        print(f"{c['status']:8} {name:11} {c['detail']} ({c['count']})")
        for item in c["items"][:10]:
            print(f"           - {item}")
    print(f"OVERALL  {overall}  commit {commit}")
    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
