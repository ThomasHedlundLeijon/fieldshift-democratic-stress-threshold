###############################################################################
# hl_ratio_of_sums.R
# Reproduces the headline figure ℋ = 1.724 (109.4 / 63.5) shown on
# fieldshift.org and in the dashboard.
#
# FieldShift.org — Thomas Hedlund Leijon
#
# WHAT IS COMPUTED (definition D4 in hl_calc.html)
#   For every country c and year t, the annual change of V-Dem's liberal
#   democracy index is  Δ(c,t) = D(c,t) − D(c,t−1).
#   ℋ₂ = Σ Δ⁺ / Σ |Δ⁻|
#   i.e. the sum of all annual increases divided by the sum of all annual
#   decreases, pooled over all countries and years 1789–2024.
#
# WHY THIS DIFFERS FROM hemp_calculation_v3.R
#   hemp_calculation_v3.R pairs an erosion EPISODE with the recovery episode
#   that follows it and divides mean magnitudes (definition D3). That gives
#   1.55–1.96 depending on the episode definition. This script uses no
#   episodes at all; it pools every annual change. The two are different
#   estimators of "recovery is larger than erosion" and should not be
#   expected to give the same number.
#
# WHAT THE NUMBER MEANS (proved in README_replication.md)
#   Σ Δ⁺ − Σ |Δ⁻| = Σ_c [ D(c, last year) − D(c, first year) ]
#   so  ℋ₂ = 1 + (net change summed over countries) / Σ |Δ⁻|.
#   ℋ₂ > 1 therefore says that, summed over countries, democracy ended the
#   period higher than it started. It measures the long-run upward trend
#   as much as an asymmetry between falling and recovering.
#
# INPUT  : V-Dem Country-Year Full+Others v16 (V-Dem-CY-Full+Others-v16.csv),
#          free after registration at https://v-dem.net/data/
# OUTPUT : HL_ratio_of_sums.csv in the working directory
# RUN    : Rscript hl_ratio_of_sums.R  [path/to/V-Dem-CY-Full+Others-v16.csv] [min_change]
# NOTE   : the original figure used V-Dem v15; v16 revises earlier years.
###############################################################################

suppressPackageStartupMessages(library(tidyverse))

args  <- commandArgs(trailingOnly = TRUE)
path  <- if (length(args) >= 1) args[1] else "V-Dem-CY-Full+Others-v16.csv"
FIRST <- 1789
LAST  <- 2024
# Changes smaller than MIN_CHANGE are ignored. The original analysis (March 2026)
# used 0.01, "one percentage point", following Lührmann and Lindberg (2019).
MIN_CHANGE <- if (length(args) >= 2) as.numeric(args[2]) else 0.01

# ---------------------------------------------------------------------------
# Step 1. Load the liberal democracy index
# ---------------------------------------------------------------------------
vdem <- read_csv(path, col_select = c(country_text_id, year, v2x_libdem),
                 show_col_types = FALSE) %>%
  filter(year >= FIRST, year <= LAST, !is.na(v2x_libdem)) %>%
  arrange(country_text_id, year)

# ---------------------------------------------------------------------------
# Step 2. Annual changes, only between CONSECUTIVE years of the same country
#         (a gap in a country's series is not bridged)
# ---------------------------------------------------------------------------
chg <- vdem %>%
  group_by(country_text_id) %>%
  mutate(delta = if_else(year - lag(year) == 1, v2x_libdem - lag(v2x_libdem), NA_real_)) %>%
  ungroup() %>%
  filter(!is.na(delta), abs(delta) >= MIN_CHANGE)

# ---------------------------------------------------------------------------
# Step 3. The ratio of sums
# ---------------------------------------------------------------------------
up   <- sum(chg$delta[chg$delta > 0])
down <- sum(abs(chg$delta[chg$delta < 0]))
H2   <- up / down

# ---------------------------------------------------------------------------
# Step 4. Check the identity  up − down = Σ net change per country
#         (exact only when MIN_CHANGE = 0)
# ---------------------------------------------------------------------------
net_total <- sum(chg$delta)
cat(sprintf("Identity check: up − down = %.4f, sum of all Δ = %.4f\n", up - down, net_total))

# ---------------------------------------------------------------------------
# Step 5. Bootstrap by country (all years of a country are drawn together,
#         because years within a country are not independent)
# ---------------------------------------------------------------------------
set.seed(42)
by_ctry <- chg %>% group_by(country_text_id) %>%
  summarise(up = sum(delta[delta > 0]), down = sum(abs(delta[delta < 0])), .groups = "drop")
B <- 10000
boot <- replicate(B, {
  i <- sample.int(nrow(by_ctry), replace = TRUE)
  sum(by_ctry$up[i]) / sum(by_ctry$down[i])
})
ci <- quantile(boot, c(0.025, 0.975))

# ---------------------------------------------------------------------------
# Step 6. Report
# ---------------------------------------------------------------------------
out <- tibble(
  estimator          = "D4 ratio of sums, v2x_libdem",
  years              = sprintf("%d-%d", FIRST, LAST),
  n_countries        = n_distinct(chg$country_text_id),
  n_annual_changes   = nrow(chg),
  n_country_years    = nrow(vdem),
  sum_increases      = round(up, 2),
  sum_decreases      = round(down, 2),
  H2                 = round(H2, 4),
  ci_low_country_bs  = round(ci[[1]], 3),
  ci_high_country_bs = round(ci[[2]], 3),
  net_change_share   = round((up - down) / down, 4)
)
print(as.data.frame(out))
write_csv(out, "HL_ratio_of_sums.csv")

cat("\nPublished figures: Σ Δ⁺ = 109.38, Σ |Δ⁻| = 63.46, ℋ = 1.7236 (25,709 observations).\n")
cat(sprintf("This run:          Σ Δ⁺ = %.2f, Σ |Δ⁻| = %.2f, ℋ = %.4f (%d annual changes, %d country-years).\n",
            up, down, H2, nrow(chg), nrow(vdem)))
cat(if (abs(H2 - 1.7236) < 0.0005) "MATCH: the published ℋ is reproduced.\n"
    else "NO EXACT MATCH: report the difference (data version, year range or gap handling).\n")
