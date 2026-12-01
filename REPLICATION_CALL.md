# Call for independent replication

FieldShift has two empty rungs on its evidence ladder: **independent replication** and **peer review**. This file asks for the first.

## What to replicate
1. **The recovery–erosion asymmetry ℋ** – `scripts/hemp_calculation_v3.R`, output `scripts/Hemp_summary_both_definitions.csv`.
2. **The early-warning tests** – `scripts/Demshift_analysis.R`, output `scripts/early_warning_results.csv`.

Instructions, prerequisites (R ≥ 4.0, V-Dem Country-Year Full+Others v16) and expected numbers are in [`scripts/README_replication.md`](scripts/README_replication.md).

## How to report
- Open a GitHub issue titled `Replication: <your name or handle> – <ℋ / early warning>` with your R version, the V-Dem file you used, your output CSV and any differences.
- Or send a short note to kontakt@fieldshift.org.
- Reports that **contradict** the published numbers are as welcome as reports that confirm them.

## What happens next
Every replication report, positive or negative, is listed in the scorecard on https://fieldshift.org/#scorecard with the replicator's name (or handle, if preferred) and a link to the report. Nothing is removed.

## Known open questions worth testing
- Rebuild the CDRS with independent sources (for example Freedom House or BTI): do the 2024–2025 warnings survive?
- The indicators and the outcome classification both build on V-Dem. How much of the signal is shared measurement error?
- Specificity was 0.53 in the 2024–2025 test. Which second-stage signal separates breakdowns from stable, stressed democracies?

---

## Svenska: inbjudan till oberoende replikering
Kör de två R-skripten i `scripts/` enligt `scripts/README_replication.md`, jämför med CSV-filerna och rapportera utfallet som ett GitHub-ärende eller till kontakt@fieldshift.org. Varje replikering, positiv eller negativ, listas i facit på https://fieldshift.org/#scorecard.
