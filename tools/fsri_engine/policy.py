"""Machine-readable publication policy (section 15). Fail-closed.

An entry may be rendered only when
  1. its declared `publication_status` is in the publishable set for the build mode, and
  2. (production) a valid approval exists that is bound to the exact SHA-256 of the entry's public content, and
  3. the approval kind is allowed for the entry's change category (A-F), and
  4. kind PUBLISHED_SOURCE_VERBATIM: every quoted text is found verbatim in its cited public source
     (checked by quotes.py), and AUTOMATED_FLOW: the flow has an active owner mandate in policy.json.

Anything unknown (status, kind, category, missing approval, changed hash) blocks the entry.
"""
from .util import REGISTRY, read_json, sha256_obj

STATES = ("PRIVATE", "INTERNAL_RESEARCH", "DRAFT", "WORKING_PAPER", "OWNER_REVIEW",
          "APPROVED_FOR_PUBLICATION", "PUBLISHED", "SUPERSEDED", "WITHDRAWN", "BLOCKED")
NEVER_PUBLIC = {"PRIVATE", "INTERNAL_RESEARCH", "DRAFT", "WORKING_PAPER", "BLOCKED"}
PRODUCTION_STATES = {"APPROVED_FOR_PUBLICATION", "PUBLISHED", "SUPERSEDED", "WITHDRAWN"}
PREVIEW_STATES = PRODUCTION_STATES | {"OWNER_REVIEW"}
APPROVAL_KINDS = {"OWNER_DECISION", "PUBLISHED_SOURCE_VERBATIM", "AUTOMATED_FLOW"}
# Change categories (section 15): A routine metadata, B update of an approved automated flow,
# C new scientific claim, D new result needing scientific judgement, E protocol change, F owner decision/policy change.
CATEGORIES = {"A", "B", "C", "D", "E", "F"}
KIND_ALLOWED_CATEGORIES = {
    "OWNER_DECISION": CATEGORIES,
    "PUBLISHED_SOURCE_VERBATIM": {"A", "B", "C", "D"},  # re-presentation of text the owner already published
    "AUTOMATED_FLOW": {"A", "B"},                      # never C-F without an explicit policy (none exists)
}
# Fields that routine reconciliation may change without invalidating an approval (category A metadata).
VOLATILE_FIELDS = {"last_verified", "sync", "publication_status"}


def public_content(entry):
    return {k: v for k, v in entry.items() if k not in VOLATILE_FIELDS}


def content_hash(entry):
    return sha256_obj(public_content(entry))


# Interface text (website/content/<lang>/site.json) is approved like a registry entry: as an owner
# decision (category F) bound to the SHA-256 of the file's public content.
INTERFACE_IDS = {"en": "FSRI-UI-EN", "sv": "FSRI-UI-SV"}


def interface_entry(lang, text):
    """Pseudo registry entry for the interface text of one language (owner decision only)."""
    entry = dict(text)
    entry["id"] = INTERFACE_IDS[lang]
    entry["change_category"] = "F"
    return entry


def load_policy():
    return read_json(REGISTRY / "policy.json")


def load_approvals():
    data = read_json(REGISTRY / "approvals.json")
    out = {}
    for rec in data["approvals"]:
        out.setdefault(rec["entry_id"], []).append(rec)
    return out


class Decision:
    __slots__ = ("entry_id", "publish", "preview_only", "reason", "state")

    def __init__(self, entry_id, publish, preview_only, reason, state):
        self.entry_id, self.publish, self.preview_only, self.reason, self.state = (
            entry_id, publish, preview_only, reason, state)

    def as_dict(self):
        return {"entry_id": self.entry_id, "publish": self.publish, "preview_only": self.preview_only,
                "reason": self.reason, "state": self.state}


def decide(entry, mode, approvals, policy, quote_ok):
    """Decide whether one registry entry may appear in a build of `mode` ('preview' or 'production').

    `quote_ok(entry)` returns (bool, reason) for verbatim-source approvals.
    """
    eid = entry.get("id", "?")
    state = entry.get("publication_status")
    if state not in STATES:
        return Decision(eid, False, False, f"unknown publication_status {state!r} (fail-closed)", state)
    if state in NEVER_PUBLIC:
        return Decision(eid, False, False, f"{state} is never published", state)
    category = entry.get("change_category")
    if category not in CATEGORIES:
        return Decision(eid, False, False, f"unknown change_category {category!r} (fail-closed)", state)
    h = content_hash(entry)
    valid, why = _valid_approval(eid, h, category, approvals, policy, quote_ok, entry)
    if mode == "production":
        if state not in PRODUCTION_STATES:
            return Decision(eid, False, False, f"{state} is not publishable in production", state)
        if not valid:
            return Decision(eid, False, False, why, state)
        return Decision(eid, True, False, why, state)
    if mode == "preview":
        if state not in PREVIEW_STATES:
            return Decision(eid, False, False, f"{state} not shown in preview", state)
        if valid and state in PRODUCTION_STATES:
            return Decision(eid, True, False, why, state)
        return Decision(eid, True, True, f"preview only: {why}", state)
    return Decision(eid, False, False, f"unknown build mode {mode!r}", state)


def owner_decision_covers(entry, approvals, policy):
    """True when a valid OWNER_DECISION approval binds the entry's current content hash.

    Such an approval covers the entry's text as a whole, so an incomplete verbatim claim
    is not what makes it publishable. Other approval kinds never count here.
    """
    eid = entry.get("id", "?")
    recs = [r for r in approvals.get(eid, []) if r.get("kind") == "OWNER_DECISION"]
    if not recs:
        return False
    ok, _ = _valid_approval(eid, content_hash(entry), entry.get("change_category"),
                            {eid: recs}, policy, lambda e: (False, "n/a"), entry)
    return ok


def _valid_approval(eid, h, category, approvals, policy, quote_ok, entry):
    recs = approvals.get(eid, [])
    if not recs:
        return False, "no approval recorded"
    stale = False
    for rec in recs:
        if rec.get("content_sha256") != h:
            stale = True
            continue
        kind = rec.get("kind")
        if kind not in APPROVAL_KINDS:
            continue
        if category not in KIND_ALLOWED_CATEGORIES[kind]:
            continue
        if not rec.get("reference") or not rec.get("approved_by"):
            continue
        if rec.get("approved_by", "").lower().startswith(("ai", "claude", "auto")) and kind == "OWNER_DECISION":
            continue  # an AI assessment alone never creates a publication mandate
        if kind == "PUBLISHED_SOURCE_VERBATIM":
            reuse = policy.get("verbatim_reuse", {})
            if not reuse.get("active") or not reuse.get("mandate"):
                return False, "re-use of published source text has no active owner mandate yet"
            ok, why = quote_ok(entry)
            if not ok:
                return False, f"verbatim check failed: {why}"
            return True, f"verbatim re-presentation of a published source ({rec['reference']})"
        if kind == "AUTOMATED_FLOW":
            flow = policy["automated_flows"].get(rec.get("flow", ""))
            if not flow or not flow.get("active") or not flow.get("mandate"):
                return False, f"automated flow {rec.get('flow')!r} has no active owner mandate"
            return True, f"automated flow {rec['flow']} under {flow['mandate']}"
        return True, f"owner decision {rec['reference']}"
    if stale:
        return False, "content changed after approval; the old approval is not reused"
    return False, "no approval of an allowed kind for this change category"
