# Market Moving-Average Width Scanning

QuantSkills Community Project, maintained by `WesleyWu2020`. Research and education only; not investment advice and not an official endorsement by PandaData, an exchange, an index provider, or QuantSkills.

## Install

```bash
cd market-moving-average-width-scanning
python -m pip install -e .
```

The default configuration is `config/defaults.yml`. Gateway credentials are process-environment inputs only; never pass, commit, log, or publish credentials.

## Four CLI commands

```bash
python scripts/scan.py daily --config config/defaults.yml --output-dir output
python scripts/scan.py backfill --start-date 2023-08-13 --end-date 2026-08-11 --output-dir output
python scripts/validate.py --offline --config-only --config config/defaults.yml
python scripts/validate.py --online --config config/defaults.yml
```

`daily` scans one completed trading date; `backfill` scans a completed-date range; `validate --offline --config-only` performs offline checks without production artifacts; `validate --offline --output PATH` validates a separately authorized publication; `validate --online` checks configuration and calendar access. The default range is three years ending on the latest completed trading day. Output modes are `all`, `json`, `markdown`, `parquet`, and `manifest`.

## Configuration and outputs

Defaults use 5/20/60/120-day moving averages, a prior-only 250-observation percentile window, 5/20-day changes, 60 listing trading days, 0.90/0.95 coverage gates, 0.10/0.90 state percentiles, two confirmation days, 1% arrangement tolerance, a 20-day peak lookback, and a 5% drop threshold. Publications contain Parquet history (`universe_membership`, `breadth`, `derived_indicators`, `market_states`, `index_comparison`, `pairwise_spreads`), latest JSON/quality, Markdown, and a SHA-256 `MANIFEST.json`.

## Validation, limitations, and non-goals

Publication gates cover schema, primary keys, dates, causality, coverage, Parquet round-trips, report completeness, and manifest hashes. Coverage below 90% blocks classification; 90%–95% warns. Known limitations include suspensions, risk-warning filters, IPO history, historical membership snapshots, source revisions, missing long-window prices, and unadjusted-price effects. This is not a trading executor, forecast, return promise, personalized service, or official data replacement.

Every answer must state the data date and say that it is for research and education only, not investment advice. See `market-moving-average-width-scanning/SKILL.md` and `references/` for formulas and schemas.

License: GPL-3.0-only; see [LICENSE](LICENSE).
