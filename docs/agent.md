# AI Agent Development Guide

**Repository:** `raymondovich-cloud/Ai-Sistem-Treader`  
**Primary language:** Python  
**Runtime target:** Python 3.11+ (CI currently runs Python 3.12)  
**Primary exchange:** Bybit V5, `category=linear`, BTCUSDT USDT perpetual  
**Operating mode:** research and simulation; no live order execution

This document expands the mandatory rules in the root `AGENTS.md`. In a conflict, follow platform/safety requirements first, then explicit user authorization, then root `AGENTS.md`, this document, and finally the relevant local skill.

## 1. Repository map

The current repository is a small Python package with supporting static documentation and a separate Cloudflare Worker:

- `src/exchange/`: exchange-specific public API clients and parsers.
- `src/market_data/`: normalized market-data models, historical download, persistence, quality checks, and audit CLI.
- `src/backtesting/`: backtest engine, CLI/bundle workflows, and Bybit-specific read-only Mark Price/instrument/risk-tier adapters.
- `src/config/`: Pydantic Settings configuration.
- `tests/`: pytest unit and regression tests.
- `docs/futures-core/`: futures architecture and engineering audit.
- `docs/market-data-downloader/`: browser-based downloader UI.
- `cloudflare/market-data-share/`: standalone Worker for sharing public market-data bundles.
- `.github/workflows/`: CI, data audits, and multi-dataset workflows.
- `main.py`: simple market snapshot entry point.

Do not assume this map is exhaustive or unchanged. Inspect the current tree before each task.

## 2. Required task workflow

### Phase A — Understand

1. Read root and nested `AGENTS.md` files.
2. Read this guide and the relevant futures-core documentation.
3. Read the applicable skills from `docs/agent-skill/README.md`.
4. Inspect the current target code, callers, models, tests, requirements, workflows, and recent commits.
5. Establish what is implemented, what is only an adapter, and what is not implemented. Do not infer integration from a filename or commit title.

### Phase B — Specify

Write down:

- User-visible outcome and acceptance criteria.
- Current stage in the ordered futures-engine plan.
- Data flow and trust boundary.
- Inputs, units, timestamps, and source semantics.
- Explicit trading assumptions and unknowns.
- Files expected to change.
- Focused tests, regression tests, and CI checks.
- Failure behavior; default to fail-closed when financial correctness is uncertain.

If a material assumption cannot be resolved from the repository or verified official documentation, ask one precise question or mark the item as unverified. Do not invent a default.

### Phase C — Implement

- Make the smallest change that satisfies the acceptance criteria.
- Preserve public function signatures and stored-data formats unless the task explicitly requires a migration.
- Keep pure domain calculations separate from HTTP, filesystem, CLI, and UI code.
- Parse exchange strings directly into `Decimal`; never parse through `float`.
- Keep UTC and epoch-millisecond conversions explicit.
- Validate all external payloads before constructing domain objects.
- Use injected clients or small protocols for HTTP boundaries so tests can mock them.
- Do not silently downgrade data quality, skip malformed rows, fill gaps, or change source types.
- Avoid new dependencies. `requirements.txt` is the dependency source of truth.

### Phase D — Verify

Run the narrowest relevant tests first, then the full suite when feasible:

```bash
python -m pytest -q tests/test_<relevant_module>.py
python -m pytest -q
```

Also run relevant CLI smoke tests with local fixtures or temporary files. Do not run workflows that trigger external data collection unless explicitly requested.

Report:
- Exact command.
- Passed/failed/skipped counts or exact failure.
- Whether network access was used.
- Whether CI was checked.
- Checks not run and why.

### Phase E — Review and document

- Review the full diff, not only changed lines.
- Check for accidental secrets, float-based financial calculations, source confusion, timezone errors, and weakened validation.
- Update README and relevant `docs/` files if commands, behavior, architecture, assumptions, or status changed.
- Update audit findings when a blocker is fixed or when new evidence changes the current state.
- Keep the stage status truthful: implemented, adapter-only, tested, integrated, or blocked are different states.

## 3. Python conventions

- Use Python 3.11+ syntax and standard library where possible.
- Use type hints on public functions and nontrivial internal interfaces.
- Prefer immutable `dataclass(frozen=True, slots=True)` value objects for small domain records when consistent with nearby code.
- Use Pydantic Settings for environment configuration, following `src/config/settings.py`.
- Use `Decimal` for all financial quantities. Construct from strings or integers; do not construct from binary floats.
- Do not use global mutable state for calculations.
- Keep exception messages useful and avoid swallowing unexpected exceptions.
- Preserve existing sync/async client ownership and close semantics.
- Keep HTTP retry policies bounded and limited to retryable failures.

## 4. Data and market conventions

- Primary research instrument: BTCUSDT, Bybit V5 linear USDT perpetual.
- Other symbol download utilities may exist, but that does not expand the risk-model scope.
- Last Price candles are not Mark Price candles. Name fields and files to preserve that distinction.
- Mark Price is required for liquidation and maintenance-margin trigger checks.
- Do not assume the last row is a closed candle without checking the requested time boundary and exchange semantics.
- Historical ranges should use explicit interval boundaries and documented half-open/closed semantics.
- Sort normalized history ascending by candle-open timestamp; detect conflicting duplicates.
- No cross-exchange substitution. Binance/OKX reference feeds are diagnostics only unless the user explicitly approves another architecture.

## 5. Financial model governance

Before adding or changing any margin/liquidation formula, document:

- Linear contract and quote/settlement currency.
- Isolated or cross margin.
- One-way or hedge position mode.
- Position side and quantity semantics.
- Entry price and Mark Price semantics.
- Initial/maintenance margin rates and tier thresholds.
- Maintenance-margin deduction and tier selection rules.
- Wallet/position margin and extra margin treatment.
- Trading fees, liquidation fee, and funding.
- Rounding rules, tick size, and quantity step.
- Exchange documentation/API version and date verified.

A formula must have:
1. A cited/recorded authoritative source or an explicitly stated derivation.
2. A hand-calculated reference example.
3. Long and short coverage where applicable.
4. Boundary tests, including tier transitions and exact liquidation thresholds.
5. Decimal-only financial arithmetic.
6. A documented limitation where exchange behavior cannot be reproduced from available data.

Do not conflate theoretical liquidation price, bankruptcy price, trigger observation, and actual liquidation execution.

## 6. Ordered delivery gates

Follow the sequence in `AGENTS.md` and `docs/futures-core/architecture.md`:

1. Historical Mark Price data.
2. Instrument metadata.
3. Initial and Maintenance Margin by Risk Limit tier.
4. Liquidation Price.
5. Intrabar liquidation.
6. Partial fills.
7. Ledger.
8. Comprehensive analytical-core tests.

Do not implement later stages while the current stage has unresolved correctness or test gaps. A read-only adapter is not proof that its data is used by the backtester.

## 7. Safety boundaries

- Default to `TRADING_MODE=signals` and `ENABLE_LIVE_TRADING=false`.
- No private endpoints, private account reads, order placement, cancellation, or position modification as part of ordinary research tasks.
- Do not add API credentials to tests or examples.
- Public market-data adapters should remain read-only.
- No claim of profitability or readiness for live trading from unit tests or a backtest alone.
- No deployment or external resource mutation without explicit authorization.

## 8. Definition of done

A task is done only when:
- Acceptance criteria are met.
- The change is scoped and reviewed.
- Relevant tests are added/updated and run.
- Existing regression tests pass, or failures are clearly reported.
- Documentation reflects the resulting behavior and actual stage status.
- No unsupported market assumptions or hidden safety regressions remain.
