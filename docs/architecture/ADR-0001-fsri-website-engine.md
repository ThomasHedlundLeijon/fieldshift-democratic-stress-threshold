# ADR-0001: FSRI Website Engine

Status: proposed, owner review pending (FSRI-WEB-AUTOMATION-001). Date: 2026-12-04.

## Context

fieldshift.org is a single hand-edited page served by the domain host, and GitHub Pages serves the repository's
`main` branch. Research outputs (VS-WORLD forecasts, Zenodo archives, dashboards) change faster than the page.
The institute needs a site that stays current without anyone editing HTML, and must never publish something the
owner has not approved.

## Decision

1. **Static generator in the Python standard library** (`tools/fsri_engine/`). No framework, no package install,
   no runtime server. The same inputs give a byte-identical artifact. This is checked with an artifact digest.
2. **Registry as the single source of truth** (`website/registry/*.json`, validated against `website/schemas/`).
   English and Swedish pages are rendered from one structure, so language parity is enforced by construction.
3. **Fail-closed publication policy** (`policy.py`). Every entry has a state and a change category.
   - A production build shows an entry only with a valid approval bound to the SHA-256 of its public content.
     A changed entry loses its approval automatically.
   - Owner approvals are recorded only interactively by the owner.
   - Verbatim re-use of published text and automated flows exist as approval kinds but stay inert until the
     owner activates them with a mandate.
4. **Sources are read, never written.**
   - VS-WORLD is read from committed git objects only, and each lock is verified with the same hash rule as
     `vsworld.py`.
   - Zenodo is read from allowlisted concept records only, with GET requests, sanitised and cached.
   - No Research Ledger exists yet, so that adapter reports NOT_FOUND.
5. **Legacy URLs are kept byte for byte.** Every file that `main` served at the baseline commit is copied through
   an explicit allowlist. The two regenerated start pages are archived under dated names. The anchors of the
   former single page are aliases on the new start page.
6. **A gate separate from INFRA's `tools/quality_gate.py`** (`tools/gate_website.py`). It reuses INFRA's
   convention (`FSRI_SEPARATION_PATTERN` from a secret) but does not edit INFRA's file, so the two efforts do not
   collide. A check that cannot run is BLOCKED, never PASS.
7. **Release by digest.**
   - A production candidate is stored under its artifact digest and re-verified before deployment and rollback.
   - The deploy workflow publishes only the digest the owner typed in, only when
     `vars.FSRI_PRODUCTION_AUTHORIZED == 'true'`, and only after an environment reviewer approves.

## Consequences

- Nothing reaches fieldshift.org until the owner approves the interface text, the entries and the deployment.
  Today a production build is BLOCKED by design.
- Moving production to Pages "GitHub Actions" mode, and pointing the Namecheap domain at it, are owner decisions
  outside this ADR. DNS, SPF and MX are not touched.
- The images of the former single page (about 5.8 MB) are not carried over; they await an owner decision.
- Some legacy files contain things that need owner decisions: local Windows paths in two CDRS documents, and
  compiled Python files. They are kept so that no URL breaks, and the gate lists them as WARN.
