# Validation analysis report

This committed acceptance evidence is synthetic/offline-only. It contains no
licensed provider response, raw market data, credential, or production result.

## Offline configuration acceptance

- Command: `python market-moving-average-width-scanning/scripts/validate.py --offline --config-only --config market-moving-average-width-scanning/config/defaults.yml`
- Result: **PASS**
- Scope: configuration, repository fixtures, deterministic formulas, JSON schema,
  and golden-file hash checks only.

## Synthetic manual sample acceptance

- Sample: `market-moving-average-width-scanning-production/validation/manual_sample.csv`
- Seed: `20260813`
- Result: **PASS**; 20 synthetic weekday rows, exact agreement 100.00%.
- The sample is illustrative contract evidence and is not derived from licensed
  market data.

## Publication state

- The committed production map is manifest-only: `MANIFEST.json` records the
  canonical mapping and `validation_status: pass`, while `latest/` and
  `history/` contain no data artifacts.
- A production answer is unavailable until a separately authorized, validated
  publication is present.

## Offline validation

- Command: `python market-moving-average-width-scanning/scripts/validate.py --offline --config-only --config market-moving-average-width-scanning/config/defaults.yml`
- Result: **PASS**
- Checks: 7

## Manual agreement

- Sample: `market-moving-average-width-scanning-production/validation/manual_sample.csv`
- Agreement: **100.00%** (PASS; exact-row agreement)
