> English translation of [FORECAST_LOCKING.md](FORECAST_LOCKING.md). The Swedish original is the reference version.

# Forecast protection and hash chain

## Purpose

Every public forecast is locked with a SHA-256 hash value before election day.
This makes it possible to verify afterwards that the forecast has not been modified.

## What the hash includes

- forecast_id
- model_version, gtt_version, calibration_version
- election_id, timestamp
- party_shares (all party percentage figures)
- left_pct, right_pct, block_margin
- PSI, zone, threshold limits used
- predicted_winner, win_probability
- previous_forecast_hash (chain link)

## Cryptographic hash chain

Each forecast references the hash of the preceding forecast.
The chain can be verified in full back to the first forecast.

```
prognos_1: previous=NULL  → hash_1
prognos_2: previous=hash_1 → hash_2
prognos_3: previous=hash_2 → hash_3
```

*(In the block above, "prognos" = forecast.)*

If any forecast is modified, the chain breaks and the discrepancy is detected.

## Verification

```python
from audit.forecast_lock import ForecastLock
lock = ForecastLock()
result = lock.verify("forecast-id-här")
print(result["valid"])  # True/False
```

*(In the code above, "forecast-id-här" is a placeholder meaning "forecast-id-here".)*

## Forecast status

| Status | Description |
|--------|-------------|
| draft | Internal draft |
| internal | Internal review |
| locked | Locked, not public |
| public | Public forecast |
| evaluated | Compared with the actual election result |
