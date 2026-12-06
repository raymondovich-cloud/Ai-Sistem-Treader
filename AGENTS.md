# Repository instructions for AI agents

## Mission and language

This repository contains the Python research and backtesting engine for USDT linear perpetual futures, with Bybit V5 as the primary exchange and BTCUSDT as the first risk-model instrument. The web application is maintained separately in `raymondovich.online`; do not move UI responsibilities into this repository.

Use Russian for user-facing explanations unless asked otherwise. Use English for Python identifiers, code comments, commit messages, and technical names.

## Mandatory workflow

Before every task:

1. Read this file and every nested `AGENTS.md` in directories you will change.
2. Read the relevant documents under `docs/`, especially `docs/agent.md`, the skills index, and the relevant futures-core documents.
3. Select and read the applicable local skills under `docs/agent-skill/`. Do not load unrelated skills.
4. Inspect the current implementation, tests, configuration, recent history, and GitHub Actions state. Do not rely on old summaries as proof of current repository state.
5. State the task scope, acceptance criteria, assumptions, files likely to change, risks, and verification plan before implementation.

If an instruction file or required document is missing or inaccessible, report that fact. Never invent its contents.

After implementation:

1. Run focused tests, then the full relevant test suite when feasible.
2. Review the complete diff for correctness, unintended changes, secrets, and documentation drift.
3. Update documentation whenever behavior, architecture, data contracts, configuration, commands, or project status changes.
4. Report exact commands and results. Distinguish passed, failed, not run, and blocked checks.

## Project-specific non-negotiable rules

### Python-first engineering

- Python is the primary implementation language. Follow the existing package layout under `src/`; do not introduce a framework, package manager, or dependency without a concrete reason and approval.
- Target Python 3.11+. CI currently uses Python 3.12.
- Use type hints, small cohesive functions, dataclasses or validated models where appropriate, and explicit error handling.
- Use `Decimal` for all prices, quantities, rates, fees, margin, PnL, and other financial values. Do not convert financial values to binary floating point. Floats may be used only for non-financial operational controls such as sleep durations when appropriate.
- Keep exchange I/O at adapter boundaries. Core calculations must be deterministic, side-effect-free functions.
- Preserve async/sync conventions of the existing module being changed.

### Market data and Bybit

- Bybit V5 `category=linear` is the primary source for BTCUSDT USDT perpetual research.
- Last Price and Mark Price are different series. Never relabel one as the other, merge them, or silently substitute one for the other.
- Liquidation and maintenance-margin trigger checks must use Mark Price. Signal and simulated execution prices must be separately identified.
- Store timestamps in UTC; use integer epoch milliseconds for exchange boundaries and explicit interval alignment.
- Validate source, symbol, category, interval, OHLC, ordering, duplicates, gaps, candle closure, and pagination.
- Do not infer missing data by interpolation or fill it from another exchange.
- Instrument metadata and risk-limit tiers are exchange inputs, not constants to memorize. Record retrieval time/source and verify current official Bybit V5 documentation before changing parsing or interpretation.
- Treat exchange API responses as untrusted input. Fail closed on malformed, conflicting, incomplete, or unsupported responses.

### Futures risk and accounting

- Follow the ordered project gates in `docs/futures-core/architecture.md` and `docs/agent.md`. Do not skip a gate because a later feature is requested.
- Explicitly state position mode, margin mode, contract type, leverage, fee assumptions, funding assumptions, and liquidation-fee assumptions before implementing risk formulas.
- Distinguish initial margin, maintenance margin, liquidation price, bankruptcy price, liquidation trigger, and actual liquidation execution.
- Risk-limit tiers and maintenance-margin deductions must be modeled from verified exchange data. Never hardcode unverified values or formulas.
- Candle OHLC does not reveal intrabar event order. Use conservative documented assumptions or finer-grained data, with boundary tests.
- Stage 9 research funding convention (user-approved 2026-12-06): use only explicit frozen Funding events; timestamps must align exactly to the 15m candle grid; funding strictly inside a candle fails closed. At a boundary, process the preceding candle's modeled intrabar events and Mark Price close observation first, then funding against the remaining pre-boundary position, then next-candle Mark Price open observation and fills/liquidation settlement at the same timestamp. If a per-trade lifecycle starts at that boundary, its caller must supply the actual preceding signal candle Mark Price close; missing data fails closed. Ledger replay must enforce funding-first order. This is a research-model assumption, not proof of Bybit's internal historical event sequence.
- Maintain accounting invariants. At minimum, closed-trade net PnL must reconcile gross PnL, fees, and funding; portfolio equity must reconcile balance and unrealized PnL when those concepts are implemented.
- Backtest results must expose missing costs/data and must not be presented as decision-grade when material inputs are absent.
- Prevent look-ahead bias. Signals from a candle may only act at a later executable event.
- Win rate alone is not evidence of strategy quality. Include expectancy, costs, funding, slippage, and drawdown.

### Safety and scope boundaries

- This repository is research/simulation-first. No private order placement or live trading unless the user gives separate, explicit authorization for that work.
- Keep `ENABLE_LIVE_TRADING=false` and `TRADING_MODE=signals` as safe defaults. A flag is not authorization and does not prove execution is implemented.
- Do not add private exchange endpoints, credentials, or order execution as an incidental part of market-data or backtest work.
- Never put API keys, tokens, passwords, personal data, or secret environment values in source, tests, fixtures, logs, documentation, or commits.
- Do not bypass exchange regional/account restrictions.
- Do not change deployment, external services, production data, or account permissions without explicit approval.

### Testing and changes

- Use pytest. Tests must be offline and deterministic unless a task explicitly calls for a separately approved integration check.
- Mock HTTP responses; do not make public-network calls in unit tests.
- Add hand-calculated reference cases and boundary cases for every financial formula.
- Add regression tests for every fixed defect. Use property-based testing only if the dependency is already present or its addition is approved.
- Keep changes small and scoped. Do not rewrite unrelated modules.
- Never claim tests passed unless they were actually run; GitHub Actions results must be checked when relevant.

## Project stage order

The futures risk-engine sequence is:

1. Historical Mark Price candles and data-quality validation.
2. BTCUSDT instrument metadata.
3. Initial Margin and Maintenance Margin across Risk Limit tiers.
4. Liquidation Price.
5. Intrabar liquidation detection using Mark Price.
6. Partial-fill simulation.
7. Financial ledger reconciliation.
8. Comprehensive analytical-core regression tests.

A stage is complete only when its implementation, documented assumptions, and required tests are all present and passing. Adapters or data structures alone do not mean a stage is integrated or complete.

## Stage 9 historical research protocol

Stage 9 is governed by `docs/futures-core/stage-9-research-protocol.md` Protocol 0.2.0 and its frozen H1 specification. Do not bypass its ordered gates:

1. 9.0: audit the complete frozen historical Last/Mark 15m/1h and Funding datasets, metadata, manifests and hashes.
2. 9.1–9.2: pre-register the hypothesis and freeze the exact reference dataset.
3. 9.3: run NO_TRADE, Buy & Hold and Random Entry controls.
4. 9.4: implement a no-lookahead backtest; signal at close N, execution no earlier than open N+1.
5. 9.5–9.6: chronological Train/Validation/Test and the pre-registered walk-forward schedule. The final Test may be opened exactly once and only after the candidate survives Validation and all decisions are frozen.
6. 9.7–9.9: cost sensitivity, net expectancy/drawdown/trade-count and uncertainty/multiple-testing analysis.
7. 9.10: catalogue accepted and rejected hypotheses with code, configuration and dataset provenance.

Stage 9.4 H1/H2 implementation uses:
- `src/backtesting/strategy_contract.py`: shared completed-candle `StrategyDecision` contract; directional decisions convert to lifecycle `EntryIntent` only after interval-close validation. Optional positive Decimal `stop_distance` is carried into the lifecycle; the unified runner derives a tick-rounded Stop Loss from actual average entry fill.
- `src/backtesting/ema_atr_strategy.py`: Decimal EMA/ATR signal extraction only; it is a legacy compatibility baseline, not H1 and not an execution engine.
- `src/backtesting/engine.py`: retained only as an explicit float-based compatibility-test reference. It is not exported by `src/backtesting/__init__.py`; no runtime module under `src/` or `tools/` may import it. A regression test enforces this boundary. `src/backtesting/cli.py` and `src/backtesting/bundle_cli.py` are fail-closed stubs; the obsolete Last-only parser and one-minute Mark Price Funding proxy adapter have been removed from `bundle_cli.py`. `.github/workflows/backtest-six-datasets.yml` is disabled until complete paired Last/Mark/Funding/instrument/risk inputs are available. Do not use legacy execution results in Stage 9.
- `src/backtesting/h1_strategy.py` / `h1_backtest.py`: frozen H1 EMA20/EMA50 signal rules and Validation-only runner.
- `src/backtesting/h2_strategy.py` / `h2_backtest.py`: frozen H2 Donchian/volume signal rules and Validation-only runner; H2 is implemented but not historically evaluated.
- `src/backtesting/risk_sizing.py`: shared Decimal risk sizing for H1, H2 and Random Entry.
- `tools/research_results/run_h1_validation.py`: full Validation and six pre-registered monthly walk-forward folds.
- `.github/workflows/stage-9-4-h1-validation.yml`: reproducible report and byte-for-byte repeat check.

The H1 Validation runner must preserve half-open evaluation ranges. It must not pass market candles at or after the evaluation end into feature calculation, and must not pass Funding events at or after `evaluation_end_ms` into the lifecycle. Funding at the evaluation start is processed before any fill at that boundary. The runner must refuse dates outside the frozen Validation interval; it is not an interface for opening final Test.

**Current research disposition (2026-12-06):** H1 v1 is `REJECTED_ON_VALIDATION` on corrected report `research-results/validation/stage-9.4-h1-validation-v2.json`: 559 completed trades, net expectancy −13.0824 USDT/trade, and 0/6 positive walk-forward folds versus 5/6 required. The initial v1 report is superseded because it included Funding at the exclusive Validation/Test boundary. H2 v1 is `IMPLEMENTED_NOT_EVALUATED` in `research-results/hypotheses/H2-v1.json`: fixed Decimal Donchian/volume signals and a Validation-only lifecycle runner are implemented; synthetic tests pass. No historical H2 backtest, Validation, or final Test has run. The current untouched Test family contains H1 and H2 and uses Bonferroni family-wise alpha 0.05; H2's future Test bootstrap must use the two-sided 97.5% interval (1.25/98.75 percentiles). Final Test remains unopened. Do not tune H1 or re-label modified rules as H1 v1. Stage 9 as a whole remains open; no hypothesis has passed the full protocol.

The shared risk-sizing extraction was verified by Stage 9.3 workflow run #52. A post-dynamic-stop semantic repeat then passed in workflow run 47673337441 on code revision 87fbb119ca23513d80ceac9169cd46bc0b2a9b77: 1,000/1,000 Random Entry paths, zero failures, and the approved semantic SHA-256 ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73. Preserve this checksum gate for future changes to Random Entry or its lifecycle dependencies.

## Documentation ownership

- Root policy: `AGENTS.md`.
- Detailed agent workflow and project gates: `docs/agent.md`.
- Skill catalogue and task-specific guidance: `docs/agent-skill/`.
- Futures architecture and risk assumptions: `docs/futures-core/architecture.md`.
- Verified audit state and blockers: `docs/futures-core/audit-findings.md`.
- User setup and command reference: `README.md`.

Keep these documents consistent. Update the smallest relevant set whenever implementation changes.