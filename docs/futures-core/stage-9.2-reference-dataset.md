# Stage 9.2 — Frozen reference dataset

**Status:** COMPLETE — frozen on 2026-12-06  
**Dataset ID:** `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`  
**Research scope:** Bybit V5, `category=linear`, BTCUSDT USDT perpetual  
**Range:** `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)` (730 UTC days)  
**Next gate:** Stage 9.3 — control baselines

## 1. Immutable artifact identity

The experiment input is the exact ZIP already committed to `main`:

- Repository path: `research-results/inbox/BTCUSDT_historical_bundle 2.zip`
- Archive size: `20,324,470` bytes
- Archive SHA-256: `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`
- Archive Git blob SHA-1: `6b1d2f0ab373096594075769af79c35ac48b9b67`
- Top-level manifest inside the ZIP: `BTCUSDT_historical_bundle_manifest.json`
- Top-level manifest SHA-256: `331b3af510248bfac44ef0cc9130ee5fb47cf21739999fed7155ff3b459e3c74`
- Intake/audit report: `research-results/reports/BTCUSDT_historical_bundle 2.report.json`
- Intake report Git blob SHA (Git object identifier, **not** a SHA-256): `7f524a8fb75aa7b2e98e2428ab792efe255a4bff`

The machine-readable canonical record is `research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json`; this document is its human-readable companion. The archive SHA-256 is the primary immutable identity; Git blob SHA-1 identifies the exact Git object and is not interchangeable with SHA-256. Do not overwrite, repackage, normalize, or regenerate this ZIP under the same dataset ID. Any changed byte, new retrieval, altered range, or replacement snapshot creates a new dataset version and requires a new audit and freeze record.

## 2. Dataset inventory and payload hashes

All five required datasets are present. Hashes below are SHA-256 values recorded in the bundle manifest and independently matched by the Stage 9.0 audit report.

| Dataset | Rows | SHA-256 |
|---|---:|---|
| Last Price 15m OHLCV — `BTCUSDT_last_price_15m.csv` | 70,080 | `906b318a2eb2bcb14cff0d42f86f651329bfa3e9a29d0f41936ba88ac68ae7e5` |
| Last Price 1h OHLCV — `BTCUSDT_last_price_1h.csv` | 17,520 | `350ef9a8e8fc18f283ed6e39da6312c1821ae94a1265276971b2b9390edcdd98` |
| Mark Price 15m OHLC — `BTCUSDT_mark_price_15m.csv` | 70,080 | `a1018039611f3d4c3cb9b6412956722a898ea9727cd9da797f89cd2a5ab1cc2c` |
| Mark Price 1h OHLC — `BTCUSDT_mark_price_1h.csv` | 17,520 | `f47828046f2b83f6a5fcc4af66d2f195ca91638615feaeeded7cae2922f635dd` |
| Funding Rate events — `BTCUSDT_funding_rate_funding.csv` | 2,190 | `f8a3945cc6e294560b9298d3ca66b92d519879ae816c17f21e4475f3099d80d9` |

Per-dataset manifest hashes:

| Manifest | SHA-256 |
|---|---|
| `BTCUSDT_last_price_15m-manifest.json` | `1dd24e13e4a6b9a870f51830a97e4598b1889762350f62eea52977f4a2815b91` |
| `BTCUSDT_last_price_1h-manifest.json` | `533d7378393c842626a2ebc53a0b1f57a3793f6dfb775f270f77685cc2c8e3c2` |
| `BTCUSDT_mark_price_15m-manifest.json` | `358a098da0012b2c9e6c06c5184666d7153f6f388dec88aada523da2b3e99886` |
| `BTCUSDT_mark_price_1h-manifest.json` | `1779bd66e4ca11251ebf3802370741759745a618955dee81ab33b8747cfd4547` |
| `BTCUSDT_funding_rate_funding-manifest.json` | `884f0c5007f2dae96e208e97523d10681f3aa661e8dea44293ac4d84b69e8381` |

Snapshot hashes:

| Snapshot | SHA-256 | Semantics |
|---|---|---|
| `instrument-metadata.json` | `66167fd3ec0a9ff4014f8f3f4041356a36147673b207c1c8b8b04f142119e71d` | One BTCUSDT record; retrieved 2026-12-06T05:24:36.019Z |
| `risk-limit.json` | `860614d0ad0cde77ae954a9f7ec1f38b5cdab23cec04f3c809bf5c08883f8ac8` | 35 BTCUSDT rows; retrieved 2026-12-06T05:24:36.463Z |

## 3. Frozen audit evidence

Authoritative machine-readable evidence for this freeze:

`research-results/reports/BTCUSDT_historical_bundle 2.report.json`

The report records:

- `status=INTAKE_OK`, `zip_integrity=passed`, no intake errors or warnings.
- Stage 9.0 `data_quality_status=PASS`, audit `status=PASS_WITH_LIMITATIONS`.
- Last and Mark 15m: 70,080 expected/observed rows each; zero missing, duplicate, invalid, or out-of-range rows.
- Last and Mark 1h: 17,520 expected/observed rows each; zero missing, duplicate, invalid, or out-of-range rows.
- Last/Mark timestamp grids match at 15m and 1h.
- Exact Decimal 15m→1h OHLC aggregation has zero mismatches for both price series; Last Price base and quote volume aggregation also passes.
- Funding: 2,190 unique in-range events; 2,189 observed intervals, all 8 hours apart.
- All five CSV hashes, five dataset-manifest hashes, both snapshot hashes, and the top-level manifest declarations match.

This freeze adopts the already audited bytes. It does not claim that SHA-256 proves the original responses were authentic Bybit responses.

## 4. Limitations that remain binding

1. **Historical funding schedule:** the supplied event series has 2,189 observed 8-hour intervals. This does not prove that Bybit's configured funding interval remained 8 hours throughout the full 730-day range.
2. **Historical instrument metadata:** the instrument metadata is a retrieval-time snapshot from 2026-12-06, not a time series of historical parameter changes.
3. **Historical Risk Limit tiers:** the 35-row Risk Limit file is a retrieval-time snapshot from 2026-12-06; historical tier changes cannot be reconstructed from it.
4. **Source authenticity:** matching archive, payload, and manifest hashes establish byte consistency and reproducibility, not cryptographic provenance of the original Bybit API responses.
5. **Account-specific fees:** public market-data artifacts do not establish the user's historical account fee tier.

These limitations must be carried into all later experiment specifications and reports. Do not silently substitute current snapshots for historical facts or invent missing historical values.

## 5. Reproducibility contract

Every experiment using this reference dataset must record at minimum:

- Dataset ID above.
- Archive SHA-256 above.
- Top-level manifest path and SHA-256 above.
- Code commit SHA.
- Strategy/hypothesis version and parameter/config hash.
- Exact train/validation/test and walk-forward boundaries.
- Execution, fee, spread, impact, funding and risk assumptions.
- Result artifact hashes.

The input ZIP and its payload are immutable. If any of these inputs changes, create a new dataset/experiment identity; never overwrite this freeze record in place.

## 6. Gate decision

**Stage 9.2: COMPLETE.** The exact 730-day candidate has an identified immutable archive, UTC range, top-level manifest hash, payload inventory, and machine-readable audit evidence.

**Stage 9.3: NEXT.** Establish and verify the NO_TRADE, buy-and-hold (descriptive benchmark), and random-entry controls under documented, comparable assumptions. Do not implement H1 or run strategy-performance tests in Stage 9.3. Strategy implementation and performance evaluation remain gated behind the baseline stage and begin no earlier than Stage 9.4.

No paper trading, testnet execution, or live trading is authorized by this dataset freeze.
