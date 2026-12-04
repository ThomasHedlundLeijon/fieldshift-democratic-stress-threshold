"""Freeze the visible text of an already-published FSRI page as a verbatim source (FSRI-WEB-AUTOMATION-001, s. 5).

    python -I tools/snapshot_public_page.py <published.html> <source-id> <origin-url> <captured-date>

Writes website/sources/<source-id>.txt (scripts and styles removed, one block per line) and prints the
registry record for website/registry/sources.json. The input file itself is never changed.
"""
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsri_engine.util import ROOT, sha256_file, dump_json  # noqa: E402

BLOCK = {"p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th",
         "header", "footer", "nav", "figcaption", "blockquote", "br", "summary", "details", "dt", "dd"}


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self.skip += 1
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template"):
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def main(src, source_id, url, date):
    p = Text()
    p.feed(Path(src).read_text(encoding="utf-8"))
    lines = [" ".join(line.split()) for line in "".join(p.out).splitlines()]
    text = "\n".join(line for line in lines if line) + "\n"
    out = ROOT / "website" / "sources" / f"{source_id}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    record = {"id": source_id, "kind": "snapshot", "path": out.relative_to(ROOT).as_posix(),
              "sha256": sha256_file(out), "origin_url": url, "origin_html_sha256": sha256_file(src),
              "captured": date}
    print(dump_json(record))


if __name__ == "__main__":
    main(*sys.argv[1:5])
