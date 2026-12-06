# Stage 9.3 — Control Baseline Specification

**Status:** SPECIFICATION FROZEN; Stage 9.3 controls were implemented, tested, executed and reproducibly verified on 2026-12-06. The shared Decimal risk-sizing extraction was subsequently verified by a full 1,000-path rerun (#52) with the original semantic checksum; current Random Entry/lifecycle dependencies are unchanged since that calculation revision.  
**Approval:** User approved the parameter package on 2026-12-06.  
**Reference dataset:** `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`.  
**Scope:** Offline control experiments only. H1 is a separate hypothesis and is not part of Stage 9.3 control calculations. No H1 parameter tuning, paper trading, testnet, private API, or live orders.

## 1. Purpose and separation

Stage 9.3 establishes control results against which the later H1 evaluation will be interpreted. The controls are not candidate strategies and must not be used to select H1 parameters.

**H1 and Random Entry have different roles.** H1 is the actual research hypothesis: every LONG, SHORT, or NO_TRADE decision must follow its approved market-analysis rules (1h/15m EMA trend and pullback confirmation). H1 must never use random numbers to create, suppress, or choose trading signals. The pseudo-random generator belongs exclusively to the Random Entry control, where it deliberately replaces market-based signal selection so that the H1 results can be compared with a non-predictive control under the same execution and risk assumptions. Random Entry is not an alternative implementation of H1 and is not used to generate production signals.

Three controls are required:

1. **NO_TRADE** — hold the initial USDT cash balance unchanged. This is the zero-trading baseline.
2. **Buy & Hold** — descriptive unleveraged BTC price exposure over the exact reference interval. It is not a directly comparable leveraged perpetual strategy.
3. **Random Entry** — 1,000 deterministic randomized trade paths, each sampling 1,000 unique eligible entry timestamps without replacement and processing them chronologically, using the same LONG/SHORT balance, position sizing, stop/target mechanics, lifecycle model, and cost model as the later candidate evaluation. Randomization replaces only the directional signal/selection process; it must not change the execution or risk model.

## 2. Frozen experiment assumptions

| Parameter | Frozen value | Semantics |
|---|---:|---|
| Initial capital | 10,000 USDT | Starting ledger balance for simulated controls |
| Per-trade risk budget | 0.5% | Fraction of current pre-entry equity at stop distance |
| Maximum leverage | 2x | Hard cap on gross notional / current equity |
| Margin mode | Isolated | Stage 8.6 supported model boundary |
| Position mode | One-Way | No simultaneous opposing positions |
| Contract | BTCUSDT USDT linear perpetual | Bybit V5, category `linear` |
| Entry fee | 0.055% | Taker |
| Exit fee | 0.055% | Taker |
| Spread | 1 bp per execution | Adverse half-spread/slippage charge applied per fill |
| Market impact | 1 bp per execution | Additional fixed adverse execution cost per actual fill; independent of participation |
| Stress case | +50% spread and impact | 1.5 bp spread and 1.5 bp fixed impact per actual fill |
| Funding | Frozen dataset events only | No interpolation or inferred events |
| Funding settlement price | Mark Price 15m Open at exact event timestamp | If exact timestamp mapping is unavailable, fail closed; do not substitute a nearby candle |
| Price for simulated fills | Last Price | Mark Price remains the risk/liquidation input |
| Random paths | 1,000 | Fixed, versioned deterministic seed |
| Random seed | 20261206 | Seed identifier for reproducibility; algorithm/version must be recorded with results |

All financial calculations, fees, position quantities, PnL and ledger postings must use `Decimal`. Apply instrument tick size and quantity step from the frozen current metadata snapshot; do not use binary floating-point arithmetic for financial values.

The 0.055% taker fee is the approved research assumption, not a claim about the user's account-specific fee tier. It must be treated as an assumption and included in sensitivity analysis. Spread and impact values are explicit scenario assumptions, not measured historical BTCUSDT order-book observations.

## 3. Shared execution and risk contract

- Signal/decision timestamps are after a fully closed 15m candle; earliest entry is the next 15m candle open. No same-candle execution.
- Entry and exit fills use Last Price; liquidation and maintenance-margin checks use Mark Price.
- One position at a time; no pyramiding, averaging down, or overlapping positions.
- Risk quantity is calculated from 0.5% of current pre-entry equity and the stop distance, then constrained by 2x notional leverage and current instrument filters.
- Reject a candidate entry if the stop is not protective relative to the next-candle executable entry, the rounded stop distance is zero/nonpositive, quantity is below minimum, or required risk metadata is unavailable.
- The Stage 8.6 conservative intrabar arbitration applies. If stop and target are both touched in an unresolved candle, use the conservative outcome; liquidation priority remains as defined by the lifecycle runner.
- Apply taker fees, 1 bp spread and 1 bp fixed impact independently to every actual fill, including entry, protective exit, partial fills and liquidation IOC fills. Both costs are per actual fill and are not multiplied by participation. Each Fill records spread_bps and impact_bps separately. Do not apply costs to unfilled quantity.
- Apply only explicit historical funding events. A funding timestamp must lie exactly on a 15m candle boundary; events strictly inside a candle fail closed. At a boundary T, settle after all modeled events of the preceding candle and its Mark Price close observation, then process funding against the remaining pre-boundary position, then record the next candle's Mark Price open observation, and only then process fills or liquidation settlement at T. The funding cashflow uses the pre-boundary position only; a new position opened after settlement is excluded. Do not infer the historical configured funding interval from the observed 8-hour event cadence.
- At the end of the evaluation window, close any remaining position using the documented end-of-data execution convention; record the convention and costs. Do not silently mark an open position as realized cash.
- Every run must preserve trade/event-level output and reconcile the Decimal ledger.

## 4. Control definitions

### 4.1 NO_TRADE

- Hold 10,000 USDT in cash for the full evaluation interval.
- No market exposure, fees, spread, impact, funding, or trades.
- Net PnL is zero; return is zero; drawdown is zero.
- This is a control for accounting/reporting and the cash hurdle, not a performance benchmark.

### 4.2 Buy & Hold

- Buy BTC at the first eligible Last Price 15m open in the reference interval and hold through the last available closed 15m candle.
- Use unleveraged, spot-like price return on the initial 10,000 USDT notional.
- Report gross price return and, separately, a clearly labeled cost-adjusted descriptive variant if costs are applied.
- Do not apply perpetual funding or futures liquidation to this spot-like descriptive benchmark.
- Do not compare its raw return directly with leveraged perpetual results; display its instrument/exposure distinction prominently.

### 4.3 Random Entry

Random Entry is a control only. It replaces H1's market-based signal selection
with a reproducible randomized selection process; it never creates or modifies
H1 signals.

#### Frozen selection algorithm

- PRNG: repository-owned **SplitMix64 v1** (`splitmix64-v1`), independent of
  Python and NumPy RNG implementations.
- Master seed: unsigned 64-bit integer `20261206`.
- Path i seed: unsigned big-endian integer from the first eight bytes of
  SHA-256 over ASCII `splitmix64-v1:<master_seed>:<path_index>`; path indices
  start at zero.
- SplitMix64 state transition: add `0x9E3779B97F4A7C15` modulo `2**64`,
  apply xor-shift/multiply constants `0xBF58476D1CE4E5B9` and
  `0x94D049BB133111EB`, then final xor-shift by 31. Bounded integers use
  rejection sampling.
- Candidate universe: every verified, aligned paired Last/Mark 15m candle
  whose next 15m execution candle exists. No EMA warm-up is required. The
  sorted unique candidate timestamp list is frozen and hashed before path
  generation.
- Each path independently selects exactly 1,000 unique timestamps
  uniformly without replacement from the full frozen eligible candidate
  universe. Selection uses partial Fisher-Yates with the path's SplitMix64-v1
  stream; the selected timestamps are sorted chronologically before lifecycle
  processing. The sample size is fixed per path, not a total across all paths.
- The PRNG state after timestamp sampling is continued for balanced LONG/SHORT
  side draws; no second independent RNG or runtime-specific random
  implementation is used.
- Process the 1,000 selected candidates in chronological order. A candidate
  is usable only if it is strictly later than both the previous processed
  candidate and the previous trade's exit-candle open timestamp. Every
  examined candidate advances the cursor, including rejected candidates.
  Candidates overlapping an open position are skipped.
- For each usable candidate, draw LONG/SHORT randomly when accepted-trade
  counts are equal; otherwise choose the currently underrepresented side.
  Increment side counts only after an entry passes risk checks and is accepted.
  The two accepted-side counts therefore differ by at most one.
- Use the selected signal candle's low as LONG stop and high as SHORT stop.
  Check stop geometry against the next candle's executable Last Price open.
  Reject and record the candidate if the stop is not protective, is not
  representable on tickSize, or risk/quantity/filter checks fail. The candidate
  remains consumed; continue through the remaining chronological sample without
  replacement. No future return or future candle range may influence the
  timestamp or side selection.
- Entry is no earlier than the next 15m candle open. One position at a time;
  no overlapping trades, pyramiding or averaging down. While a position is
  open, candidate timestamps are skipped.
- Target is fixed at 2R from the actual simulated average entry fill, not
  merely the next candle reference open. The lifecycle implementation must
  calculate this from actual fills and the signal-candle stop.
- Use the same frozen position-sizing, leverage, fill, fee, spread, impact,
  funding, liquidation and ledger model as the later candidate evaluation.
- Every path records its seed, PRNG version, candidate-universe hash, selected
  and rejected timestamps in processing order, sides, code revision,
  configuration hash and reference dataset ID.
- Generate exactly 1,000 deterministic paths. Report mean, median, 5th/95th
  percentiles and all path-level outcomes. Do not select or highlight the best
  random path. Failed paths must be reported, never silently dropped.

This control is deliberately random; H1 remains deterministic and must not
import or call the Random Entry module.

## 4.4 Implemented control and data primitives

- `src/backtesting/research_baselines.py` implements exact cash-only NO_TRADE
  and descriptive unleveraged Buy & Hold. Buy & Hold reports gross PnL,
  itemized taker fees, spread and fixed impact, net return, Decimal equity
  curve, peak-to-trough drawdown, drawdown duration, exposure time and turnover.
  It does not model perpetual funding, leverage or liquidation.
- `src/backtesting/random_entry.py` implements SplitMix64-v1, SHA-256 path-seed
  derivation, a deterministic partial Fisher-Yates sample of 1,000 unique
  timestamps per path sorted chronologically, sample/universe hashes, and
  balanced side selection.
- `PartialFillConfig` and `LiquidationExecutionConfig` support an optional
  fixed impact in basis points per actual fill. The legacy participation-scaled
  impact remains the default for backwards compatibility. Stage 9.3 must
  explicitly select the fixed mode.
- `src/backtesting/research_dataset.py` loads only the exact frozen Stage 9.2
  ZIP. It verifies the archive SHA-256, bundle manifest SHA-256, complete
  Stage 9.0 semantic audit, exact member inventory, UTC range, all five
  datasets, current Instrument Metadata and Risk Limit snapshots, and
  constructs paired Last/Mark 15m candles plus explicit funding events using
  the Mark Price 15m Open at each exact settlement timestamp.
- The integration test loads the actual committed 730-day ZIP in GitHub
  Actions. This is data-ingestion verification, not a control-performance run.

The NO_TRADE and Buy & Hold functions have hand-calculated unit tests and
have been executed against the frozen 730-day dataset. The committed report is
`research-results/baselines/stage-9.3-control-baselines.v1.json`, generated
from code revision `6ad6975e922344dbe7b44084dfc50f3ef11ebdf8`. Results:
NO_TRADE final equity 10,000 USDT, net return 0%, drawdown 0%; Buy & Hold gross
return −55.6014%, net return −55.7097%, maximum drawdown 67.2563%, final equity
4,429.0270 USDT. Buy & Hold remains an unleveraged spot-like descriptive
benchmark, not a directly comparable perpetual strategy.

The versioned execution-assumption contract is implemented and unit-tested.
The deterministic 1,000-timestamp-per-path sampling primitive and integrated
Random Entry lifecycle runner are implemented. The runner uses 70,079 eligible
signal-candle timestamps from the frozen 730-day 15m dataset, samples 1,000
unique timestamps without replacement per path, sorts each sample
chronologically, and processes 1,000 independently seeded paths. Each path
records its sample hash, decisions, trades, fills, and lifecycle transitions.
The first full 1,000 × 1,000 reference-dataset evaluation completed
INCOMPLETE under the earlier fail-closed timestamp policy (0/1,000 paths
completed). On 2026-12-06 the user approved a deterministic 15m boundary
ordering convention, now implemented in the unified lifecycle and ledger:
funding at a candle boundary is posted after the preceding candle's modeled
intrabar events and before fills or liquidation settlement at that timestamp;
funding inside a candle remains invalid. A boundary event at the first
supplied candle open is included and posted before its entry fill. The
full-dataset rerun is in progress; no Random Entry performance conclusion is
available until all 1,000 paths complete and artifacts are committed.
Dynamic 2R-from-average-fill and synthetic end-of-data settlement remain
integrated. Stage 9.3 was subsequently closed; see Section 10.

## 4.5 Funding boundary event ordering (approved 2026-12-06)

This is an explicit research-model convention approved by the user. It is
not a claim that the historical Bybit matching engine or account ledger has
been independently observed to use this exact internal event sequence.

1. Funding events are taken only from the frozen historical Funding dataset.
   Their settlement Mark Price is the Mark Price 15m Open at the exact event
   timestamp, as constructed by the frozen dataset loader.
2. Every funding timestamp must align exactly to the 15m candle grid. An event
   strictly inside a 15m candle is rejected; OHLC cannot establish its order
   relative to intrabar fills, stops, targets or liquidation.
3. For an event at candle boundary T, all modeled intrabar events belonging
   to the preceding candle are processed first, followed by that candle's
   Mark Price close observation. Funding is then posted at T against the
   position remaining after those events and uses the exact settlement Mark
   Price. The next candle's Mark Price open observation and fills follow.
4. Funding is processed before any fill or liquidation settlement carrying
   the same boundary timestamp in the next candle. Ledger replay enforces
   that ordering. If a same-timestamp fill or liquidation settlement appears
   before funding in the event stream, replay fails closed.
5. The position opened by a fill at T is not charged for the funding event
   at T. A flat account still records the explicit event with zero cashflow.
6. A funding event at the first supplied candle open is included in the
   lifecycle window. Because a per-trade lifecycle may begin at the next
   candle after its signal candle, the caller must pass the actual preceding
   candle Mark Price close. The lifecycle records that close, then funding,
   then the first supplied candle's Mark Price open and entry fill. Missing
   preceding-close data fails closed. Events at later candle boundaries are
   posted at the end of the preceding candle.
7. Funding at the exclusive end of the frozen data window is posted before
   the synthetic terminal close, as already specified by the terminal-close
   timestamp convention.

The lifecycle applies the boundary rule to both LONG and SHORT positions:
positive funding rates debit longs and credit shorts. A partially filled
protective/liquidation reduction leaves only the residual position exposed
to funding at the boundary; a fully closed or liquidated position receives
no additional funding cashflow. This policy removes ambiguity only for
boundary-aligned funding events. It does not resolve historical funding
interval configuration, intrabar event order within a candle, or tick-level
exchange execution.

## 5. Required outputs and checks

For each control and each random path, report at minimum:

- initial/final equity and net return;
- gross PnL, commissions, spread cost, impact cost and funding cashflow separately;
- net expectancy per completed trade (not applicable to NO_TRADE and Buy & Hold);
- completed, partial, rejected and open-at-end trade counts;
- maximum peak-to-trough drawdown and drawdown duration;
- exposure time, turnover and long/short counts where applicable;
- liquidation count and any unresolved/invalid lifecycle event;
- data/reference ID, code revision, configuration hash, seed and random generator version.

Acceptance checks for Stage 9.3:

1. NO_TRADE remains exactly 10,000 USDT with zero cashflows and zero trades.
2. Buy & Hold uses only the frozen Last Price series and has independently hand-calculated reference vectors.
3. Random Entry is deterministic: identical code/config/data/seed produces identical selected entries, fills, event log and metrics.
4. Every Random Entry path respects no-overlap, next-candle entry, risk sizing, leverage cap, fees, funding and ledger invariants.
5. The 1,000-path aggregate is complete; no failed path may be silently dropped.
6. All control results identify the frozen dataset and exact assumptions.
7. No H1 strategy code or H1 performance result is introduced in Stage 9.3.

## 6. Known limitations and unresolved validation

### 6.1 Frozen Stage 9.3 execution scenario (v1)

The user authorized selecting and freezing explicit research assumptions on
2026-12-06. The v1 scenario is implemented in
`src/backtesting/stage_9_3_execution.py`. These values are not measurements of
Bybit order-book liquidity or guarantees of real execution:

| Parameter | Frozen v1 assumption |
|---|---:|
| Entry candle-volume participation cap | 5% |
| Protective-exit candle-volume participation cap | 10% |
| Liquidation IOC candle-volume participation cap | 10% |
| Partial-fill policy | Carry |
| Maximum entry/exit carry duration | 3 candles (45 minutes on 15m data) |
| End-of-data convention | Synthetic full close at last closed Last Price candle close |
| End-of-data fill capacity | Full remaining position; no candle-volume cap |
| End-of-data cost | Taker fee 0.055%, spread 1 bp and fixed impact 1 bp, adverse side |
| Stress costs | Spread 1.5 bp and fixed impact 1.5 bp per actual fill |

The end-of-data close is a synthetic terminal accounting convention, not a
claim that the full position could have been executed at that price in the
market. It exists to avoid silently carrying unrealized exposure beyond the
frozen evaluation interval. Results must flag its use and quantity.

The 5%/10% participation caps and three-candle carry duration are explicit,
un-calibrated scenario assumptions selected for reproducibility and a bounded
fill horizon. Stage 9.7 must test their sensitivity.

The unified lifecycle runner now accepts a frozen positive Decimal R-multiple
and calculates the target from the actual weighted-average entry fill price
and signal-candle stop on every entry-fill update. Stage 9.3 Random Entry uses
2R. A non-protective stop after actual fills fails closed. LONG/SHORT tests
cover the exact target calculation and partial-entry average-price behavior.

The unified runner exposes an explicit opt-in `close_at_end=True` contract.
The Stage 9.3 harness must enable it: full residual quantity at the last
closed Last Price close, adverse spread and fixed impact, taker fee, and
adverse tick rounding. The synthetic Fill timestamp is one millisecond after
the exclusive dataset end so a funding event exactly at the boundary is
posted first. The last observed Mark Price close is carried forward by one
millisecond solely to satisfy the ledger's same-timestamp Mark Price/fill
contract; it is not a new market observation. Legacy lifecycle callers retain the previous `open_at_end`
behavior unless they explicitly opt in. This is terminal accounting, not an
executable-liquidity claim; reports must expose the terminal fill and its
quantity/costs.

Random Entry performance paths are implemented and synthetic-tested. The first
full run under the former timestamp policy was INCOMPLETE. After implementing
the approved boundary-ordering rule, the frozen-reference run completed
1,000/1,000 paths with zero failures. The mean net return was −93.05%, median
−93.14%, mean net expectancy −9.797 USDT per completed trade, and mean maximum
drawdown 93.12%. The full event-level archive is stored as a GitHub Actions
Artifact, not in Git. Its SHA-256 and exact run metadata are recorded in the
audit findings. In the initial run, artifact upload succeeded, but committing
the large gzip through the GitHub Contents API failed with HTTP 504. The
workflow has been corrected to retain the detailed archive as a 90-day
Actions Artifact and commit only the compact JSON summary. Deterministic
repeat run #38 (47638208735) is a historical timeout/cancellation checkpoint and is superseded by successful run #42. A checksum assertion for the expected path-archive SHA-256 has also
been added to the workflow; final reproducibility acceptance was completed by run #42; see Section 10.


- Funding series has 2,189 observed adjacent 8-hour intervals; this does not prove historical exchange funding-interval configuration.
- Instrument Metadata and Risk Limit are current snapshots retrieved 2026-12-06, not historical records. Historical tier/filter changes cannot be reconstructed from this dataset.
- The 0.055% taker fee is not account-specific; fee sensitivity is required later.
- Spread and impact assumptions are not measured from historical order-book data. The stress case is a scenario, not a confidence bound.
- OHLC does not reveal tick-level event order. Stage 8.6 conservative arbitration remains an approximation.
- Buy & Hold is spot-like descriptive exposure and is not directly comparable to leveraged perpetual controls.
- The repository-owned SplitMix64 v1 algorithm and SHA-256 path-seed derivation are runtime-independent; record their version, master seed, derived path seed, code revision and candidate-universe hash in every path artifact.

Stage 9.3 is **COMPLETE (2026-12-06)**. All three controls are implemented, tested, run against the frozen dataset, committed with reproducibility metadata, and independently repeat-verified in Section 10. The later Protocol 0.2.0 freeze superseded the original wait condition; H1 implementation is now tracked separately under Stage 9.4.


### Random Entry path accounting details

- A cancelled/expired entry with no position terminates at the close of its
  final permitted attempt candle. The lifecycle must not scan later market
  bars or funding events after an inactive flat entry order. This preserves
  chronological equity snapshots across subsequent sampled candidates.
- Each path reports partial-entry trade count and maximum drawdown duration
  (peak-to-recovery or peak-to-latest-observation, in milliseconds), in
  addition to completed trades, rejected/skipped candidates, unfilled entries,
  liquidations, exposure, turnover, fees, spread, impact and funding.


## 7. Frozen-reference Random Entry run — initial completed result

- GitHub Actions run: `47628485151`.
- Simulation code revision: `9a97ecf5b6bbeb34f605efa6c7de75f8be515734`.
- Frozen dataset: `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`.
- Candidate universe: 70,079 eligible paired timestamps.
- Paths: 1,000 requested, 1,000 completed, 0 failed.
- Sample: 1,000 unique timestamps per path, without replacement.
- Mean net return: −93.0498600982%; median: −93.1362847806%.
- Mean final equity: 695.0139901771 USDT; median: 686.3715219420 USDT.
- Mean maximum drawdown: 93.1181680621%.
- Mean net expectancy: −9.7970540845 USDT per completed trade.
- Mean completed trades per path: 949.837.
- Detailed gzip archive: 158,628,607 bytes; SHA-256
  `ae9765f1e9b80e45c832c1e41f7badb709372008eedb541e2ebfa4b5ed6d37a3`.
- Storage: GitHub Actions Artifact, 90-day retention; no event-level archive
  is committed to the repository. The compact JSON summary remains committed.
- The initial artifact's gzip integrity check passed. A repeat run using the
  same simulation-code revision must produce the same archive SHA-256 before
  the deterministic control is accepted as reproducible.

This result is descriptive control evidence only. It is not H1 performance,
does not justify parameter tuning, and does not close Stage 9.3 by itself.


## 8. Incremental ledger execution and repeat-run provenance (2026-12-06)

The original lifecycle implementation called batch replay_ledger() on the full accumulated event list at each refresh and rescanned all historical snapshots for invariants. This caused repeated work proportional to the full path history.

The lifecycle now uses LedgerReplaySession: each event is validated and applied once, and the current snapshot is read without reconstructing the full LedgerResult on every candle. Newly created snapshots are checked incrementally. A complete immutable result is materialized once at lifecycle completion. Batch replay_ledger() is preserved as an independent oracle; exact result equality and same-timestamp ordering regressions are covered by tests.

The workflow code revision now includes the complete backtesting and research source trees, including ledger, margin, liquidation, fill and execution dependencies. The repeat gate checks the frozen archive hash, Random Entry configuration hash and a semantic SHA-256 over all ordered path records. The semantic checksum excludes only each path's `code_revision` provenance field; decisions, selected timestamps, fills, event logs, accounting values, trade metrics and all other fields remain included. The report-level code revision and compressed artifact SHA-256 are retained independently. A byte-for-byte gzip checksum is expected to differ when provenance changes.

After the provenance-aware checksum change, full Python tests and unit tests both passed 632 tests each. Run #42 completed all 1,000 paths; the semantic checksum and all path summaries/aggregates matched the original full run. Its raw gzip checksum, gzip integrity and artifact ZIP digest were independently verified. The calculation step took approximately 13m43s.


## 9. Run #41 — provenance-aware repeat validation

Run #41 (`47651586261`) completed the full calculation in approximately
11 minutes 37 seconds: 1,000/1,000 paths completed, zero path failures.
The frozen archive and Random Entry configuration hashes matched the
reference. The workflow's initial raw gzip checksum comparison failed:
`35b164d16d54eb44784ba8a6665ac09db1d87d6c295b1b4fa0a1caa4e63c8dd3`
versus the original
`ae9765f1e9b80e45c832c1e41f7badb709372008eedb541e2ebfa4b5ed6d37a3`.

Inspection identified the expected per-path `code_revision` field as a
run-provenance difference introduced by the Ledger performance refactor.
The original artifact was downloaded and independently streamed through
canonical JSON normalization, removing only that field. Its semantic
SHA-256 is
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.
This does not yet prove run #41's financial output is equivalent: its
detailed artifact was not uploaded because the raw-hash gate failed. The
workflow now compares the semantic checksum on the next full run while
retaining the full raw artifact checksum for byte integrity. Stage 9.3
remains open until that comparison passes and the new artifact is downloaded,
gzip-tested and independently verified.


## 10. Stage 9.3 closure evidence

Stage 9.3 was closed after successful GitHub Actions run #42
(`47653799523`). The frozen archive SHA-256 and Random Entry configuration
SHA-256 matched the approved reference. All three controls completed, and
all 1,000 Random Entry paths completed with zero failures.

The original run #37 path archive and run #42 path archive were downloaded.
Both gzip files passed integrity checks. A streaming canonicalization pass
over all 1,000 path objects excluded only `code_revision` and independently
reproduced the same semantic SHA-256:
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.
Every other field—including candidate decisions, selected timestamps,
fills, event records, trade details and financial metrics—was included.
The two compact reports differ only in provenance fields, raw gzip artifact
hash/size and the newly added semantic-checksum metadata. All control
outputs and all economic path content are identical.

Run #42 raw gzip: 158,624,403 bytes,
SHA-256 `902d6ccb4b5781769ff91517884c82e27d92d5c3f705a2ab6970b508c9e92edd`.
GitHub Actions Artifact ID `15990147388`, expires 2027-03-06.
Simulation code revision: `d4c04a4e7ea58d7da7890245f764c91908683ef3`.
Both Python CI workflows passed 632 tests; Pages build succeeded.

The control result remains strongly negative for Random Entry under the
frozen assumptions. This is a valid negative control result, not an H1
performance conclusion. H1 signal, shared Decimal risk sizing and a
Validation-only lifecycle runner are now implemented under Stage 9.4. The
frozen Test remains excluded; no H1 full-data performance result is included
in this control specification.


## 11. Shared risk-sizing extraction — semantic rerun pending (2026-12-06)

The duplicated Random Entry position-sizing implementation was extracted into src/backtesting/risk_sizing.py and is now shared by Random Entry and H1. The frozen risk assumptions and intended quantity formula were not changed. Unit and integration CI pass, but the refactor must not be assumed behavior-preserving solely from unit tests.

A full Stage 9.3 baseline workflow rerun is in progress/queued (workflow run #52: 47662251792; subsequent latest-source run #60: 47663708888). It must pass the frozen archive/config/semantic path checksum gate. Until the latest-source rerun passes, the historical Stage 9.3 closure evidence above remains valid for the prior implementation, but output equivalence of the current shared-sizing implementation is not yet re-established.


### Stage 9.3 shared risk-sizing extraction — verified

The Random Entry runner now imports the shared Decimal sizing function from src/backtesting/risk_sizing.py, also used by H1. Full workflow run #52 (47662251792) completed all controls and passed the deterministic repeat gate. Calculation source revision: 1b08cc9dd44df089f94acddf723bcd3cf2736dbc. The frozen archive SHA-256, Random Entry configuration SHA-256, and semantic SHA-256 all match the approved reference:

- Archive: 8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf.
- Random Entry configuration: 6cac3839766a886aa8a191de3ea2f4afea983fc34aa20e48b7e5798be87afdd7.
- Semantic path checksum: ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73.
- 1,000/1,000 paths completed; zero failures.
- Detailed artifact ID 15994135528, 160,021,205 bytes; uploaded artifact ZIP SHA-256 c8549d83bd34b3b28d579d9e9680a981cbe8579b880d4b143663b84f6c10c7e4. The gzip payload is 158,628,592 bytes with SHA-256 ac9bf849ad39eee6ddb3cb7a5ab70be978358b7212590353173f11bd46e5d367.

The source files that determine Random Entry sizing, lifecycle, ledger, fills, risk, data loading, execution assumptions, and the baseline runner were compared between revision 1b08cc9 and current main; all were byte-identical. Subsequent changes were confined to H1 Validation reporting/half-open funding boundary and documentation, not the Stage 9.3 calculation path. A redundant latest-source run #60 (47663708888) is in progress; run #52 already verifies the unchanged calculation dependencies.
