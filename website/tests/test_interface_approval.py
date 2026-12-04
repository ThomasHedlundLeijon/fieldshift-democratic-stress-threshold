"""Interface text (website/content/<lang>/site.json) needs a hash-bound owner decision in production.

The tests never write to the real approvals file: approvals are built in memory.
"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import approve_content  # noqa: E402
from fsri_engine import policy  # noqa: E402
from fsri_engine.build import BuildBlocked, Builder  # noqa: E402

POL = {"verbatim_reuse": {"active": True, "mandate": "TEST"}, "automated_flows": {}}
NO_QUOTE = lambda e: (False, "not verbatim")  # noqa: E731


def approval(entry, kind="OWNER_DECISION", by="Thomas Hedlund Leijon"):
    return {entry["id"]: [{"entry_id": entry["id"], "kind": kind, "content_sha256": policy.content_hash(entry),
                           "change_category": entry["change_category"], "reference": "FSRI-TEST",
                           "approved_by": by, "date": "2026-12-04"}]}


class InterfaceApproval(unittest.TestCase):
    def setUp(self):
        self.builder = Builder("production", Path(tempfile.mkdtemp(prefix="ui-")))
        self.text = copy.deepcopy(self.builder.text)

    def ui(self, lang="en", status="APPROVED_FOR_PUBLICATION"):
        t = copy.deepcopy(self.text[lang])
        t["publication_status"] = status
        return t

    def test_pseudo_entry_is_owner_decision_only(self):
        e = policy.interface_entry("sv", self.ui("sv"))
        self.assertEqual((e["id"], e["change_category"]), ("FSRI-UI-SV", "F"))
        self.assertTrue(policy.decide(e, "production", approval(e), POL, NO_QUOTE).publish)
        for bad in (approval(e, kind="PUBLISHED_SOURCE_VERBATIM"), approval(e, kind="AUTOMATED_FLOW"),
                    approval(e, by="Claude (assessment)"), {}):
            self.assertFalse(policy.decide(e, "production", bad, POL, lambda x: (True, "ok")).publish)

    def test_status_is_volatile_but_text_is_bound(self):
        e = policy.interface_entry("en", self.ui())
        appr = approval(e)
        changed = self.ui()
        changed["ui"]["skip"] = "Skip"
        self.assertFalse(policy.decide(policy.interface_entry("en", changed), "production", appr, POL,
                                       NO_QUOTE).publish)
        review = policy.interface_entry("en", self.ui(status="OWNER_REVIEW"))
        self.assertEqual(policy.content_hash(review), policy.content_hash(e))
        self.assertFalse(policy.decide(review, "production", appr, POL, NO_QUOTE).publish)

    def test_production_build_requires_approval(self):
        b = self.builder
        b.text = {lang: self.ui(lang) for lang in self.text}
        b.policy = POL
        b.approvals = {}
        with self.assertRaisesRegex(BuildBlocked, "FSRI-UI-EN"):
            b.check_content()
        for lang in b.text:
            b.approvals.update(approval(policy.interface_entry(lang, b.text[lang])))
        b.check_content()  # approved and in a production state: passes
        b.text["sv"]["publication_status"] = "OWNER_REVIEW"
        with self.assertRaisesRegex(BuildBlocked, "owner approval needed"):
            b.check_content()

    def test_preview_unchanged(self):
        b = Builder("preview", Path(tempfile.mkdtemp(prefix="ui-")))
        b.approvals = {}
        b.check_content()  # OWNER_REVIEW interface text is shown in preview, as before

    def test_approve_tool_resolves_interface_ids(self):
        self.assertEqual(approve_content.interface_entry("FSRI-UI-EN")["id"], "FSRI-UI-EN")
        self.assertIsNone(approve_content.interface_entry("FSRI-UI-XX"))


if __name__ == "__main__":
    unittest.main()
