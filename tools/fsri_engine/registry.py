"""Load and validate the public registry (layer 2). Every problem is reported; nothing is silently skipped."""
from .schema import validate
from .util import REGISTRY, SCHEMAS, read_json

REGISTRY_FILES = ("programmes", "projects", "studies", "tools", "works", "publications", "forecasts", "datasets",
                  "protocols", "updates", "statements")
TEXT_FIELDS = ("name", "summary", "caveat", "note", "status_label", "maturity_label", "subtitle", "citation",
               "version_label", "items")


class Registry:
    def __init__(self, files):
        self.files = files
        self.entries = {}
        self.by_type = {}
        for fname, data in files.items():
            for e in data.get("entries", []):
                self.by_type.setdefault(fname, []).append(e)

    def all(self):
        for fname in REGISTRY_FILES:
            yield from self.by_type.get(fname, [])

    def get(self, eid):
        return self.entries.get(eid)


def load(root=REGISTRY):
    files = {}
    for fname in REGISTRY_FILES:
        path = root / f"{fname}.json"
        files[fname] = read_json(path) if path.exists() else {"schema": f"fsri-registry/{fname}/1", "entries": []}
    return Registry(files)


def check(reg, schemas_root=SCHEMAS):
    """Schema validation, unique IDs, references and language completeness. Returns a list of errors."""
    errors = []
    for fname, data in reg.files.items():
        schema = read_json(schemas_root / f"{fname}.schema.json")
        errors += [f"{fname}: {e}" for e in validate(data, schema)]
    seen = {}
    for fname in REGISTRY_FILES:
        for e in reg.by_type.get(fname, []):
            eid = e.get("id")
            if eid in seen:
                errors.append(f"duplicate id {eid} in {fname} and {seen[eid]}")
            seen[eid] = fname
            reg.entries[eid] = e
            for field in TEXT_FIELDS:
                val = e.get(field)
                if isinstance(val, dict):
                    for lang in ("en", "sv"):
                        if not str(val.get(lang, "")).strip():
                            errors.append(f"{eid}: missing language field {field}.{lang}")
    programmes = {e["id"] for e in reg.by_type.get("programmes", [])}
    projects = {e["id"] for e in reg.by_type.get("projects", [])}
    for e in reg.all():
        if "programme" in e and e["programme"] not in programmes:
            errors.append(f"{e['id']}: unknown programme {e['programme']}")
        if "project" in e and e["project"] not in projects:
            errors.append(f"{e['id']}: unknown project {e['project']}")
    xw = read_json(REGISTRY / "crosswalk.json") if (REGISTRY / "crosswalk.json").exists() else {"entries": []}
    fsri_ids = [c["fsri_id"] for c in xw["entries"]]
    legacy = [c["legacy_id"] for c in xw["entries"]]
    if len(set(fsri_ids)) != len(fsri_ids):
        errors.append("crosswalk: an FSRI identifier is assigned twice")
    if len(set(legacy)) != len(legacy):
        errors.append("crosswalk: a legacy identifier appears twice")
    return errors


def verbatim_coverage(entry):
    """Text fields that are not covered by the entry's verbatim list (these need an owner approval)."""
    listed = set(entry.get("verbatim") or [])
    missing = []
    for field in TEXT_FIELDS:
        val = entry.get(field)
        if isinstance(val, dict):
            for lang in ("en", "sv"):
                if val.get(lang) and f"{field}.{lang}" not in listed:
                    # A Swedish field identical to the verified English one (a proper name) is covered by it.
                    if lang == "sv" and val.get("sv") == val.get("en") and f"{field}.en" in listed:
                        continue
                    missing.append(f"{field}.{lang}")
    return missing
