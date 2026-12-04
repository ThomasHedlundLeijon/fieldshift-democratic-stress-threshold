"""Read-only Zenodo integration (section 12).

* Explicit allowlist of verified FSRI concept records (website/registry/zenodo_allowlist.json). No search by
  author name, ever.
* GET only, to https://zenodo.org/api/records/... ; bounded timeout, response size and retries with exponential
  backoff for transient errors (5xx, 429, network). Nothing is ever written, uploaded or changed at Zenodo.
* External metadata is untrusted: only whitelisted fields are kept, strings are stripped of markup and control
  characters, DOIs and record ids are pattern-checked, and the concept DOI and creators must match the allowlist.
* A sanitised copy of each record is cached in website/registry/external/zenodo/ so builds are reproducible
  offline and a source outage never breaks the site (the previous projection is kept and flagged STALE_DATA).
"""
import json
import re
import time
import urllib.error
import urllib.request

from .util import REGISTRY, dump_json, read_json, write_atomic

CACHE = REGISTRY / "external" / "zenodo"
API_HOST = "https://zenodo.org/api/records/"
MAX_BYTES = 2 * 1024 * 1024
TAGS = re.compile(r"<[^>]*>")
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DOI = re.compile(r"^10\.5281/zenodo\.[0-9]+$")
RECID = re.compile(r"^[0-9]+$")


class SourceUnavailable(RuntimeError):
    pass


class Rejected(ValueError):
    pass


def clean(text, limit=500):
    text = CTRL.sub("", TAGS.sub("", str(text or "")))
    return " ".join(text.split())[:limit]


def http_get(url, timeout=20):
    if not url.startswith(API_HOST):
        raise Rejected(f"refusing to fetch outside the Zenodo records API: {url}")
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "fsri-website-engine/1"},
                                 method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (host checked above)
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Rejected("response too large")
    return json.loads(data.decode("utf-8"))


def fetch_with_retry(url, fetch=http_get, attempts=3, base_delay=1.0, sleep=time.sleep):
    """Bounded retries with exponential backoff, only for transient failures."""
    last = None
    for i in range(attempts):
        try:
            return fetch(url)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                raise SourceUnavailable(f"HTTP {exc.code} for {url}") from exc
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last = exc
        if i < attempts - 1:
            sleep(base_delay * (2 ** i))
    raise SourceUnavailable(f"{url} unavailable after {attempts} attempts: {last}")


def sanitise(record, concept, expected_creators):
    """Keep only verified public fields of one Zenodo record, or raise Rejected."""
    recid = str(record.get("id", ""))
    if not RECID.match(recid):
        raise Rejected(f"bad record id {recid!r}")
    doi = record.get("doi") or record.get("pids", {}).get("doi", {}).get("identifier", "")
    cdoi = record.get("conceptdoi", "")
    crec = str(record.get("conceptrecid", ""))
    if not DOI.match(doi or ""):
        raise Rejected(f"{recid}: bad DOI {doi!r}")
    if crec != concept["concept_recid"] or (cdoi and cdoi != concept["concept_doi"]):
        raise Rejected(f"{recid}: belongs to concept {crec}/{cdoi}, not the allowlisted {concept['concept_recid']}")
    md = record.get("metadata", {})
    creators = [clean(c.get("name", ""), 120) for c in md.get("creators", [])]
    if not creators or not set(creators) <= set(expected_creators):
        raise Rejected(f"{recid}: creators {creators} are not the verified FSRI creators")
    access = (md.get("access_right") or record.get("access", {}).get("record") or "open").lower()
    if access not in ("open", "public"):
        raise Rejected(f"{recid}: not openly accessible ({access})")
    lic = md.get("license") or {}
    files = []
    for f in record.get("files", []):
        key = clean(f.get("key", ""), 200)
        checksum = clean(f.get("checksum", ""), 80)
        if key:
            files.append({"key": key, "size": int(f.get("size") or 0), "checksum": checksum})
    return {
        "recid": recid,
        "doi": doi,
        "concept_doi": concept["concept_doi"],
        "concept_recid": concept["concept_recid"],
        "title": clean(md.get("title", ""), 300),
        "version": clean(md.get("version") or "1", 80),
        "publication_date": clean(md.get("publication_date", ""), 10),
        "creators": creators,
        "license": clean(lic.get("id", "") if isinstance(lic, dict) else lic, 40),
        "resource_type": clean((md.get("resource_type") or {}).get("type", ""), 40),
        "status": "published" if record.get("submitted", True) else "draft",
        "files": sorted(files, key=lambda x: x["key"]),
    }


def cache_path(recid):
    if not RECID.match(recid):
        raise Rejected(f"bad record id {recid!r}")
    return CACHE / f"{recid}.json"


def load_cached(recid):
    p = cache_path(recid)
    return read_json(p) if p.exists() else None


def store_cached(clean_rec):
    return write_atomic(cache_path(clean_rec["recid"]), dump_json(clean_rec))


def reconcile(allowlist=None, fetch=http_get, online=True, sleep=time.sleep):
    """Return (records_by_concept, events, problems). Never raises for one bad source: it is reported instead."""
    allowlist = allowlist or read_json(REGISTRY / "zenodo_allowlist.json")
    expected = allowlist["expected_creators"]
    out, events, problems = {}, [], []
    for concept in allowlist["concepts"]:
        recs = {}
        # Every cached version of this concept (verified earlier), not only the ones known at set-up time.
        for p in sorted(CACHE.glob("*.json")) if CACHE.exists() else []:
            cached = read_json(p)
            if cached.get("concept_recid") == concept["concept_recid"]:
                recs[cached["recid"]] = cached
        if online:
            try:
                listing = fetch_with_retry(f"{API_HOST}{concept['known_versions'][-1]}/versions?size=25&sort=version",
                                           fetch=fetch, sleep=sleep)
                hits = listing.get("hits", {}).get("hits", [])
                if int(listing.get("hits", {}).get("total", 0) or 0) > len(hits):
                    problems.append(f"zenodo {concept['concept_recid']}: more than 25 versions; only the first page read")
                for raw in hits:
                    try:
                        rec = sanitise(raw, concept, expected)
                    except Rejected as exc:
                        problems.append(f"BLOCKED {exc}")
                        events.append({"source": "zenodo", "class": "BLOCKED", "detail": str(exc)})
                        continue
                    before = recs.get(rec["recid"])
                    if before is None:
                        events.append({"source": "zenodo", "class": "NEW_PUBLICATION",
                                       "detail": f"new version {rec['version']} ({rec['doi']}) of {concept['series_id']}"})
                    elif before != rec:
                        events.append({"source": "zenodo", "class": "METADATA_UPDATE",
                                       "detail": f"metadata of {rec['doi']} changed"})
                    recs[rec["recid"]] = rec
                    store_cached(rec)
            except (SourceUnavailable, Rejected, ValueError) as exc:
                problems.append(f"SOURCE_UNAVAILABLE zenodo {concept['concept_recid']}: {exc}")
                events.append({"source": "zenodo", "class": "SOURCE_UNAVAILABLE", "detail": str(exc)})
        out[concept["concept_recid"]] = (concept, recs)
    return out, events, problems


def publications_projection(records_by_concept):
    """Generated publications.json: one entry per allowlisted series, every known version kept (oldest first)."""
    entries = []
    for crec, (concept, recs) in sorted(records_by_concept.items()):
        if not recs:
            continue
        versions = sorted(recs.values(), key=lambda r: (r["publication_date"], int(r["recid"])))
        latest = versions[-1]
        entries.append({
            "id": concept["series_id"],
            "type": "publication",
            "kind": latest["resource_type"] or "publication",
            "project": concept["project"],
            "series_id": concept["series_id"],
            "concept_doi": concept["concept_doi"],
            "concept_recid": crec,
            "name": {"en": latest["title"], "sv": latest["title"]},
            "creators": latest["creators"],
            "license": latest["license"],
            "versions": [{"recid": v["recid"], "doi": v["doi"], "version": v["version"],
                          "publication_date": v["publication_date"], "title": v["title"],
                          "latest": v["recid"] == latest["recid"], "files": v["files"]} for v in versions],
            "source_refs": [],
            "publication_status": "PUBLISHED",
            "change_category": "B",
            "last_verified": max(v["publication_date"] for v in versions),
        })
    return {"schema": "fsri-registry/publications/1", "generated_by": "tools/sync_publications.py",
            "note": "Generated from the Zenodo allowlist. Do not edit by hand.", "entries": entries}
