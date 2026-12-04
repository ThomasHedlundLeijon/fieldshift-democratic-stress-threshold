"""Verbatim-source verification.

Registry text marked `verbatim` must appear word for word in the public source it cites: a frozen text snapshot
of a page the owner already published (website/sources/, checked against its recorded SHA-256), or a tracked
public file in this repository. This is a mechanical check, not a judgement: it proves that the engine only
re-presents text that is already public, and it fails as soon as a word is changed.
"""
import html
import re
import subprocess
from functools import lru_cache

from .util import ROOT, REGISTRY, read_json, sha256_file

WS = re.compile(r"\s+")
TAG = re.compile(r"<[^>]+>")
# FSRI-B16: the name is always written "FieldShift" (one word). Text the owner published earlier as
# "Field Shift" is compared in the one-word form. Only the name form and the trademark sign are mapped;
# any other change to the words still fails.
NAME_FORM = re.compile(r"Field[\s\-]+[Ss]hift")
TM = "™"


def normalise(text):
    text = html.unescape(text)
    text = text.replace(" ", " ").replace(" ", " ").replace(" ", " ")
    text = text.replace(TM, "")
    return NAME_FORM.sub("FieldShift", WS.sub(" ", text)).strip()


@lru_cache(maxsize=None)
def _sources():
    return {s["id"]: s for s in read_json(REGISTRY / "sources.json")["public_sources"]}


@lru_cache(maxsize=None)
def source_text(source_id):
    src = _sources().get(source_id)
    if not src:
        raise KeyError(f"unknown source {source_id}")
    path = ROOT / src["path"]
    if src["kind"] == "snapshot":
        actual = sha256_file(path)
        if actual != src["sha256"]:
            raise ValueError(f"snapshot {source_id} changed: {actual} != {src['sha256']}")
        raw = path.read_text(encoding="utf-8")
    elif src["kind"] == "repo":
        tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch", src["path"]],
                                 capture_output=True)
        if tracked.returncode:
            raise ValueError(f"repo source {src['path']} is not a tracked public file")
        raw = path.read_text(encoding="utf-8", errors="ignore")
    else:
        raise ValueError(f"unknown source kind {src['kind']}")
    return normalise(raw) + " \n " + normalise(TAG.sub(" ", raw))


def verify_entry(entry):
    """Return (ok, reason). Entries without verbatim fields pass trivially (they need an owner approval)."""
    from .registry import verbatim_coverage
    fields = entry.get("verbatim") or []
    if not fields:
        return False, "no verbatim fields"
    uncovered = verbatim_coverage(entry)
    if uncovered:
        return False, f"text fields not quoted from a published source: {uncovered}"
    src_ids = [s for s in entry.get("source_refs", []) if s in _sources()]
    if not src_ids:
        return False, "verbatim fields without a registered public source"
    for field in fields:
        value = entry
        for part in field.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        values = value if isinstance(value, list) else [value]
        if not values or not all(isinstance(v, str) and v.strip() for v in values):
            return False, f"verbatim field {field} is empty"
        for v in values:
            needle = normalise(v)
            if not any(needle in source_text(s) for s in src_ids):
                return False, f"{entry.get('id')}: {field} not found verbatim in {src_ids}"
    return True, f"{len(fields)} fields verbatim in {src_ids}"


def mismatched_fields(entry):
    """Claimed verbatim fields that are empty or not found word for word in a registered source.

    Unlike verify_entry this does not require every text field to be claimed; it checks only
    the claims that are made. No registered source means every claim is unsupported.
    """
    fields = entry.get("verbatim") or []
    src_ids = [s for s in entry.get("source_refs", []) if s in _sources()]
    bad = []
    for field in fields:
        value = entry
        for part in field.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        values = value if isinstance(value, list) else [value]
        if not src_ids or not values or not all(isinstance(v, str) and v.strip() for v in values):
            bad.append(field)
            continue
        if not all(any(normalise(v) in source_text(s) for s in src_ids) for v in values):
            bad.append(field)
    return bad
