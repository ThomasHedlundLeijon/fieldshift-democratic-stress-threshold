"""FSRI Website Engine (FSRI-WEB-AUTOMATION-001).

A small, deterministic, registry-driven static site generator for fieldshift.org. Standard library only.

Layers (kept apart on purpose, see docs/architecture/ADR-0001-fsri-website-engine.md):
  1 authoritative research sources (read only)   -> sources.py, voteshift.py, zenodo.py
  2 publicly approved metadata                  -> website/registry/*.json + approvals.json
  3 synchronisation engine                      -> sync.py
  4 validation engine                           -> schema.py, policy.py, quotes.py
  5 shared web templates                        -> website/templates, components.py
  6 language data                               -> website/content/{en,sv}
  7 static build                                -> build.py
  8 quality gate                                -> gate.py
  9 publication artefact                        -> release.py (candidate + digest)
 10 deployment and rollback                     -> release.py, .github/workflows (prepared, not active)
"""

ENGINE_VERSION = "1.0.0"
