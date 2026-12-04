"""Synchronisation engine (section 11): change detection, classification, dependency graph and idempotent upserts.

* Each source has a content fingerprint (SHA-256 / git tree id). The previous fingerprints live in
  website/registry/sync_state.json. Unchanged sources produce NO_CHANGE and no file is rewritten.
* Generated projections (forecasts.json, publications.json) are rebuilt from the source as a whole and written
  only when their canonical content differs, so repeated runs are idempotent and never create duplicates.
* One failing source does not stop the others: it is reported (SOURCE_UNAVAILABLE / BLOCKED) and its previous
  projection is kept.
* A run lock prevents two synchronisations from running at once.
"""
from . import voteshift, zenodo
from .util import REGISTRY, ROOT, WEBSITE, dump_json, read_json, run_lock, sha256_file, sha256_obj, write_atomic

CLASSES = ("NO_CHANGE", "METADATA_UPDATE", "APPROVED_CONTENT_UPDATE", "NEW_PUBLICATION", "NEW_FORECAST",
           "SCIENTIFIC_CONTENT_CHANGE", "GOVERNANCE_CHANGE", "SECURITY_RELEVANT_CHANGE", "BLOCKED")
STATE_FILE = REGISTRY / "sync_state.json"

# Which public pages each source feeds (both languages). Used to rebuild only what is needed and to explain a change.
DEPENDENCIES = {
    "vsworld": ["index", "research", "forecasts", "data-tools"],
    "zenodo": ["index", "publications", "research", "programmes/*"],
    "registry:programmes": ["index", "research", "about", "programmes/*"],
    "registry:projects": ["index", "research", "programmes/*", "studies/*", "data-tools"],
    "registry:studies": ["research", "studies/*", "programmes/*"],
    "registry:works": ["index", "publications"],
    "registry:tools": ["index", "data-tools"],
    "registry:datasets": ["data-tools"],
    "registry:protocols": ["methodology", "data-tools"],
    "registry:updates": ["index", "research"],
    "registry:statements": ["index", "about", "methodology"],
    "content": ["*"],
    "templates": ["*"],
    "governance": ["*"],
    "security": ["*"],
}
HAND_REGISTRIES = ("programmes", "projects", "studies", "works", "tools", "datasets", "protocols", "updates",
                   "statements")


def _hash_dir(path):
    files = sorted(p for p in path.rglob("*") if p.is_file())
    return sha256_obj({p.relative_to(ROOT).as_posix(): sha256_file(p) for p in files}) if files else None


def _entries_hash(fname):
    p = REGISTRY / f"{fname}.json"
    if not p.exists():
        return None, None
    data = read_json(p)
    full = sha256_obj(data)
    # Hash without volatile metadata: a change only in last_verified/sync is a METADATA_UPDATE.
    stripped = [{k: v for k, v in e.items() if k not in ("last_verified", "sync")} for e in data.get("entries", [])]
    return full, sha256_obj(stripped)


def fingerprints(commit="HEAD"):
    fp = {"vsworld": voteshift.tree_fingerprint(commit)}
    for fname in HAND_REGISTRIES:
        full, content = _entries_hash(fname)
        fp[f"registry:{fname}"] = full
        fp[f"registry:{fname}#content"] = content
    fp["zenodo"] = _hash_dir(zenodo.CACHE)
    fp["content"] = _hash_dir(WEBSITE / "content")
    fp["templates"] = sha256_obj([_hash_dir(WEBSITE / "templates"), _hash_dir(WEBSITE / "assets")])
    fp["governance"] = sha256_obj([read_json(REGISTRY / n) for n in ("policy.json", "approvals.json", "crosswalk.json",
                                                                      "sources.json", "zenodo_allowlist.json")])
    fp["security"] = sha256_obj(read_json(REGISTRY / "site.json"))
    return fp


def classify(prev, cur, events):
    """Return a list of {source, class, detail, affects} for every changed source; [] means NO_CHANGE."""
    changes = []

    def add(source, cls, detail):
        changes.append({"source": source, "class": cls, "detail": detail,
                        "affects": DEPENDENCIES.get(source.split("#")[0], ["*"])})

    for ev in events:
        add(ev["source"], ev["class"], ev["detail"])
    for key, val in cur.items():
        if key.endswith("#content") or prev.get(key) == val:
            continue
        if key == "vsworld":
            continue  # classified from the projection diff below
        if key == "zenodo":
            continue  # classified by zenodo.reconcile events
        if key.startswith("registry:"):
            if prev.get(key + "#content") == cur.get(key + "#content"):
                add(key, "METADATA_UPDATE", "only verification dates or sync metadata changed")
            else:
                add(key, "SCIENTIFIC_CONTENT_CHANGE", "registry text or structure changed: needs a hash-bound approval")
        elif key == "governance":
            add(key, "GOVERNANCE_CHANGE", "policy, approvals, crosswalk, sources or Zenodo allowlist changed")
        elif key == "security":
            add(key, "SECURITY_RELEVANT_CHANGE", "external allowlist, blocked hosts or site identity changed")
        else:
            add(key, "APPROVED_CONTENT_UPDATE", f"{key} changed")
    return changes


def run(commit="HEAD", online=False, fetch=zenodo.http_get, sleep=None, state_file=STATE_FILE, write=True):
    """One synchronisation. Returns a report dict; `report['overall']` is NO_CHANGE when nothing relevant changed."""
    import time as _time
    sleep = sleep or _time.sleep
    with run_lock("sync"):
        prev = read_json(state_file)["fingerprints"] if state_file.exists() else {}
        problems, events = [], []
        # VS-WORLD: committed, verified locks only.
        try:
            sha, forecasts, board, vs_problems = voteshift.read_forecasts(commit)
            problems += [f"vsworld: {p}" for p in vs_problems]
            new_fc = {"schema": "fsri-registry/forecasts/1", "generated_by": "tools/sync_research_registry.py",
                      "note": "Generated from committed, hash-verified VS-WORLD lock files. Do not edit by hand.",
                      "source_tree": voteshift.tree_fingerprint(sha), "board": board,
                      "entries": sorted(forecasts, key=lambda e: e["election_id"])}
            old_path = REGISTRY / "forecasts.json"
            old = read_json(old_path) if old_path.exists() else {"entries": []}
            old_ids = {e["election_id"]: e for e in old.get("entries", [])}
            for e in new_fc["entries"]:
                before = old_ids.get(e["election_id"])
                if before is None:
                    events.append({"source": "vsworld", "class": "NEW_FORECAST",
                                   "detail": f"locked forecast {e['election_id']} ({e['lock_sha256'][:12]})"})
                elif before.get("lock_sha256") != e["lock_sha256"]:
                    events.append({"source": "vsworld", "class": "BLOCKED",
                                   "detail": f"locked forecast {e['election_id']} changed hash: refused"})
                    problems.append(f"vsworld: lock {e['election_id']} changed after locking")
                    e.update({k: before[k] for k in before})  # keep the originally locked entry
                elif before.get("score") != e["score"] and e["score"] is not None:
                    events.append({"source": "vsworld", "class": "APPROVED_CONTENT_UPDATE",
                                   "detail": f"scored outcome for {e['election_id']}"})
            for eid in old_ids:
                if eid not in {e["election_id"] for e in new_fc["entries"]}:
                    events.append({"source": "vsworld", "class": "BLOCKED",
                                   "detail": f"locked forecast {eid} disappeared from the source: kept"})
                    new_fc["entries"].append(old_ids[eid])
            new_fc["entries"].sort(key=lambda e: e["election_id"])
            if old.get("board") != board and not any(ev["source"] == "vsworld" for ev in events):
                events.append({"source": "vsworld", "class": "METADATA_UPDATE", "detail": "comparison board changed"})
        except RuntimeError as exc:
            new_fc = None
            problems.append(f"vsworld: SOURCE_UNAVAILABLE {exc}")
            events.append({"source": "vsworld", "class": "SOURCE_UNAVAILABLE", "detail": str(exc)})
        # Zenodo: allowlisted concepts only, cached and sanitised.
        recs, z_events, z_problems = zenodo.reconcile(fetch=fetch, online=online, sleep=sleep)
        events += z_events
        problems += z_problems
        new_pub = zenodo.publications_projection(recs)
        changed_files = []
        if write:
            if new_fc is not None and write_atomic(REGISTRY / "forecasts.json", dump_json(new_fc)):
                changed_files.append("website/registry/forecasts.json")
            if write_atomic(REGISTRY / "publications.json", dump_json(new_pub)):
                changed_files.append("website/registry/publications.json")
        cur = fingerprints(commit)
        changes = classify(prev, cur, [e for e in events if e["class"] != "SOURCE_UNAVAILABLE"])
        unavailable = [e for e in events if e["class"] == "SOURCE_UNAVAILABLE"]
        blocked = [c for c in changes if c["class"] == "BLOCKED"]
        if blocked:
            overall = "BLOCKED"
        elif changes:
            overall = "UPDATE_AVAILABLE"
        else:
            overall = "NO_CHANGE"
        if write and changes:
            write_atomic(state_file, dump_json({"schema": "fsri-sync-state/1", "fingerprints": cur}))
        elif write and not state_file.exists():
            write_atomic(state_file, dump_json({"schema": "fsri-sync-state/1", "fingerprints": cur}))
        z_down = any(e["source"].startswith("zenodo") for e in unavailable)
        sources = {
            "vsworld": {"status": "SOURCE_UNAVAILABLE" if new_fc is None else "OK",
                        "detail": "committed, hash-verified lock files (git)"},
            "zenodo": {"status": "SOURCE_UNAVAILABLE" if z_down else "OK",
                       "detail": ("live read-only API" if online else "local cache (offline run)"),
                       "last_verified": max((v.get("publication_date", "") for r in new_pub["entries"]
                                             for v in r.get("versions", [])), default=None) if not online else None},
            "research_ledger": {"status": "NOT_FOUND",
                                "detail": "no machine-readable Research Ledger exists yet; adapter blocked (owner decision)"},
        }
        return {"overall": overall, "changes": changes, "source_unavailable": unavailable, "sources": sources,
                "problems": problems, "changed_files": changed_files,
                "affected_pages": sorted({p for c in changes for p in c["affects"]})}
