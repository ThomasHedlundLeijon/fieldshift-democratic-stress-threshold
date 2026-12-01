"""hl_ratio_of_sums.py – the same calculation as hl_ratio_of_sums.R, for readers without R.

Reproduces the headline figure ℋ = 1.724 (109.4 / 63.5): the sum of all annual
increases of V-Dem's liberal democracy index divided by the sum of all annual
decreases, pooled over all countries, 1789–2024 (definition D4 in hl_calc.html).

Uses only the Python standard library, so it can stream the large V-Dem file.

Run:  python hl_ratio_of_sums.py path/to/V-Dem-CY-Full+Others-v16.csv [min_change, default 0.01]

The original figure was computed on V-Dem v15; v16 revises earlier years, so a
small difference from 1.724 is expected.
"""
import csv, random, sys
from collections import defaultdict

FIRST, LAST = 1789, 2024
# Changes smaller than MIN_CHANGE are ignored. The original analysis (March 2026)
# used 0.01, "one percentage point", following Lührmann and Lindberg (2019).
# Set MIN_CHANGE = 0 to count every change.
MIN_CHANGE = float(sys.argv[2]) if len(sys.argv) > 2 else 0.01
path = sys.argv[1] if len(sys.argv) > 1 else "V-Dem-CY-Full+Others-v16.csv"
csv.field_size_limit(10**8)

# Step 1. Load country, year and the liberal democracy index
series = defaultdict(dict)
with open(path, newline="", encoding="utf-8") as f:
    r = csv.reader(f)
    head = next(r)
    ic, iy, iv = head.index("country_text_id"), head.index("year"), head.index("v2x_libdem")
    for row in r:
        y, v = row[iy], row[iv]
        if v in ("", "NA"):
            continue
        y = int(float(y))
        if FIRST <= y <= LAST:
            series[row[ic]][y] = float(v)

# Step 2. Annual changes between consecutive years of the same country
up = down = 0.0
per_country = {}
n_changes = 0
for c, s in series.items():
    cu = cd = 0.0
    for y in sorted(s):
        if y - 1 in s:
            d = s[y] - s[y - 1]
            if abs(d) < MIN_CHANGE:
                continue
            n_changes += 1
            if d > 0:
                cu += d
            elif d < 0:
                cd -= d
    per_country[c] = (cu, cd)
    up += cu
    down += cd

# Step 3. The ratio of sums, and the identity up − down = net change
H2 = up / down
print(f"Σ Δ⁺ = {up:.2f}   Σ |Δ⁻| = {down:.2f}   ℋ = {H2:.4f}")
print(f"countries = {len(series)}, annual changes = {n_changes}, "
      f"country-years = {sum(len(s) for s in series.values())}")
print(f"ℋ = 1 + (net change {up - down:.2f}) / (total decline {down:.2f})")

# Step 4. Bootstrap by country
random.seed(42)
vals = list(per_country.values())
boot = []
for _ in range(10000):
    smp = [random.choice(vals) for _ in vals]
    boot.append(sum(a for a, _ in smp) / sum(b for _, b in smp))
boot.sort()
print(f"95 % country bootstrap interval: {boot[249]:.3f}–{boot[9749]:.3f}")
print("Published: Σ Δ⁺ = 109.38, Σ |Δ⁻| = 63.46, ℋ = 1.7236 (25,709 observations)")
print("MATCH" if abs(H2 - 1.7236) < 0.0005 else "NO EXACT MATCH – report the difference")
