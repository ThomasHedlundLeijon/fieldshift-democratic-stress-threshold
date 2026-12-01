> English translation of [GTT_MODEL.md](GTT_MODEL.md). The Swedish original is the reference version.

# Geometric Threshold Theory (GTT) — Model description

## Theoretical foundation

GTT models the electoral system as a **structural threshold system**.

The core idea: near a critical threshold, small changes in public opinion can cause large changes in outcome. GTT quantifies this structurally.

---

## Political state vector

```
P_t = [S, V, C, MP, M, SD, KD, L]
```

Each component is a party's estimated vote share at time t.

*(Swedish parties: S = Socialdemokraterna (Social Democrats), V = Vänsterpartiet (Left Party), C = Centerpartiet (Centre Party), MP = Miljöpartiet (Green Party), M = Moderaterna (Moderates), SD = Sverigedemokraterna (Sweden Democrats), KD = Kristdemokraterna (Christian Democrats), L = Liberalerna (Liberals).)*

**Normalisation:** The sum of the parties is normalised to 100%.

---

## Bloc structure

```
Vänsterblock L_t = S_t + V_t + C_t + MP_t
Högerblock   R_t = M_t + SD_t + KD_t + L_t

Blockmarginal B_t = R_t − L_t
```

*(In the block above: Vänsterblock = left bloc, Högerblock = right bloc, Blockmarginal = bloc margin.)*

- B_t > 0: right bloc's advantage
- B_t < 0: left bloc's advantage
- B_t ≈ 0: structural equilibrium (threshold zone)

---

## PSI — Pressure Sensitivity Index

```
PSI_t = clip(0.5 + B_t / K, 0, 1)
```

K is a calibration constant estimated from historical elections.

| PSI | Interpretation |
|-----|----------|
| < 0.5 | Left structural advantage |
| ≈ 0.5 | Threshold zone |
| > 0.5 | Right structural advantage |

---

## Threshold zones

| Zone | PSI interval |
|-----|--------------|
| Left stable | < 0.42 |
| Left leaning | 0.42–0.48 |
| Threshold zone | 0.48–0.52 |
| Right leaning | 0.52–0.58 |
| Right stable | > 0.58 |

The thresholds are calibrated from historical elections and can be updated.

---

## Threshold sensitivity

```
sensitivity = 1 / (ε + |B_t|)
```

High value → the election is more sensitive to small changes near the threshold.

---

## Transition risk

Composite score [0, 1] based on:
- Distance to threshold (40%)
- Structural volatility (25%)
- Momentum direction (20%)
- Time to election (15%)

---

## Calibration

K is estimated from historical elections:

```
K = B_election / (PSI_empirical − 0.5)
```

If historical data are missing, the default value K = 20 is used.
