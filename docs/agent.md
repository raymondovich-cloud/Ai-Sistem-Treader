# AI-SISTEM-TREADER — Agent Contract

**Document version:** 1.0.0  
**Status:** Initial documentation baseline  
**Repository:** `raymondovich-cloud/Ai-Sistem-Treader`  
**Default branch:** `main`  
**Project type:** Python trading and research core

## 1. Project identity and boundaries

AI-SISTEM-TREADER is the computational core of the AI-SISTEM trading system. It is responsible for market data ingestion and validation, research, strategy logic, simulated execution, financial calculations, risk controls, backtesting, and model validation.

This repository is the single source of truth for trading calculations and their reproducible validation.

Keep ecosystem boundaries explicit:

- `Ai-Sistem` / `ai-sistem.ru`: public product website and product presentation.
- `Ai-Sistem.online`: owner workspace and supporting tools.
- `Ai-Sistem-Treader`: Python trading core, data, models, simulation, risk, and research.
- `Raymondovich.ru`: ecosystem entry point.

Do not move website UI, owner-workspace features, authentication, billing, or unrelated product functionality into this repository. Integration with other projects is permitted only through documented, versioned APIs and data formats. Do not copy code, credentials, or responsibilities between repositories unless explicitly requested.

## 2. Non-negotiable trading safety

These rules override convenience, performance, and requested feature scope:

1. `ENABLE_LIVE_TRADING` must remain `false`.
2. Never place, modify, or cancel real exchange orders.
3. Never use private exchange API credentials for trade execution.
4. Never implement an implicit transition from research/test mode to live mode.
5. All exchange interaction for market data must use public endpoints or an explicitly approved safe test environment.
6. If data, instrument metadata, account state, or a calculation is incomplete or ambiguous, fail closed. Do not silently substitute defaults.
7. Changes to execution mechanisms or safety boundaries require separate, explicit user approval before implementation.

Do not expose secrets in source code, tests, fixtures, logs, documentation, commits, or examples.

## 3. Mathematical and market-model integrity

The model must represent the relevant exchange mechanics rather than simplify them to improve backtest results.

For Bybit USDT-M Linear instruments, explicitly account for applicable mechanics, including:

- Mark Price versus Last Price; never treat them as interchangeable.
- Instrument specifications, quantity/price steps, tick sizes, and contract constraints.
- Initial Margin and Maintenance Margin.
- Liquidation-price calculation and the price source used to trigger liquidation.
- Partial fills and execution ordering.
- Trading fees and funding where applicable.
- Realized and unrealized PnL, balance, and equity.
- Forced position closure and liquidation fees where applicable.
- Intrabar event ordering and liquidation within historical candles when the data supports that conclusion.

Do not claim exchange parity unless the formulas, assumptions, instrument parameters, and event ordering have been verified against authoritative specifications and reference cases.

Avoid look-ahead bias, survivorship bias, data leakage, and optimistic execution assumptions. Never alter a strategy or model solely to improve historical performance without a defensible methodological reason.

## 4. Python and financial engineering standards

- Use the Python version declared by the project configuration and CI. Do not silently raise the minimum supported version.
- Use `Decimal` for prices, quantities, fees, funding, margin, PnL, equity, and other financial values where exact decimal arithmetic is required.
- Do not convert financial values to binary `float` in calculation paths without a documented and justified reason.
- Define precision, rounding mode, and quantization explicitly; derive instrument-specific rounding from validated exchange metadata.
- Validate external data at system boundaries. Reject malformed, stale, incomplete, duplicated, or inconsistent records according to explicit rules.
- Use timezone-aware UTC timestamps for market and execution events.
- Prefer immutable, validated domain objects and explicit state transitions where appropriate.
- Keep market-data acquisition, domain calculations, execution simulation, risk, accounting, strategies, and reporting separated.
- Keep exchange/network I/O outside pure domain calculations.
- Keep dependencies minimal. A new dependency requires a concrete need and documented justification.
- Do not create placeholder implementations, fake exchange behavior, or test doubles that can be mistaken for real calculations.
- Make calculations deterministic and reproducible. Record model/data versions and relevant parameters for research runs.

## 5. Data integrity and research discipline

- Preserve original source data and provenance.
- Track source, instrument, interval, time range, retrieval time, schema/version, and integrity metadata where applicable.
- Validate continuity, timestamps, duplicates, gaps, OHLC relationships, numeric ranges, and cross-source consistency as relevant to the dataset.
- Never silently repair or discard questionable data. Record the validation outcome and reason.
- Keep rejected, incomplete, or suspect data segregated from datasets approved for calculations.
- Do not delete historical data, archives, experiment outputs, or failed research results without explicit approval.
- A hypothesis is not a result. Separate hypothesis definition, implementation, test design, evaluation, and acceptance.
- Do not tune parameters against the final evaluation interval or present in-sample performance as out-of-sample evidence.
- Preserve reproducibility: identify code revision, data version, model version, configuration, assumptions, and test methodology.

## 6. Repository and documentation conventions

- Keep this repository focused on the Python core; do not add website UI or site deployment logic.
- Keep documentation in `docs/`.
- Keep reusable agent procedures in `docs/agent-skill/`.
- Keep dated milestone records in `docs/history/`.
- Use lowercase kebab-case for new file and directory names, except established conventional files such as `README.md` and `AGENTS.md`.
- Prefer focused documents with one clear purpose.
- Do not create empty placeholder files or directories.
- Distinguish current, proposed, experimental, rejected, blocked, and superseded designs.
- Record formulas, assumptions, units, rounding, event ordering, and source references for financial models.
- Update documentation when architecture, behavior, data contracts, model assumptions, verification status, or operational procedures change.

## 7. Required workflow

For every task:

1. Read `AGENTS.md`, this contract, and applicable skills.
2. Confirm the repository, current branch, base branch, and working tree state.
3. Inspect the relevant implementation, tests, documentation, dependencies, and call sites before proposing changes.
4. Identify whether the task changes a financial formula, exchange mechanic, data contract, execution lifecycle, or safety boundary.
5. Define the smallest complete scope and acceptance criteria.
6. Make significant changes on a separate branch and submit a pull request to `main`. Do not modify `main` directly without explicit user authorization.
7. Add or update tests, including boundary and failure cases. Use independent reference calculations for material financial formulas.
8. Run the relevant test suite and quality checks when the execution environment permits. Never report a test as passed unless it was actually run and its result observed.
9. Review the complete diff for unintended changes, unsafe execution paths, float leakage into financial calculations, missing validation, and unsupported claims.
10. Update the documentation and report the exact verification status.

If the available environment cannot execute tests, state that limitation explicitly. Do not substitute static inspection for an executed test.

## 8. Required validation by change type

Choose checks appropriate to the change; do not assume that one test command covers the whole system.

- **Domain and financial calculations:** exact expected-value tests, precision/rounding tests, boundary cases, invalid inputs, and independent reference checks.
- **Market data:** schema validation, timestamp and interval integrity, gaps/duplicates, malformed records, source provenance, and deterministic replay.
- **Execution simulation:** order lifecycle, partial fills, fees, event ordering, rejected orders, position state, and no-live-execution assertions.
- **Margin and liquidation:** instrument-specific parameters, Mark Price trigger semantics, maintenance-margin boundaries, intrabar cases, and forced-close accounting.
- **Backtesting and strategies:** look-ahead/data-leakage checks, deterministic replay, out-of-sample separation, and reproducible configuration.
- **Documentation-only changes:** link/path validation, version consistency, factual claims, and alignment with repository state.
- **Security and operations:** secret scanning, safe configuration defaults, and confirmation that live trading remains disabled.

## 9. Documentation system

Follow [the documentation maintenance skill](agent-skill/documentation-maintenance.md) whenever project status, architecture, data contracts, financial models, verification findings, or documentation policy changes.

Documentation hierarchy:

- `README.md`: concise current project status, implementation baseline, documentation version, latest significant update, and links. It is not a chronological changelog.
- `AGENTS.md`: mandatory repository-wide agent entrypoint.
- `docs/agent.md`: detailed scope, safety, workflow, and acceptance contract.
- `docs/agent-skill/`: task-specific procedures.
- `docs/architecture/` or focused domain documentation: current architecture and contracts, with implemented and proposed behavior clearly distinguished.
- `docs/research/`: research hypotheses, methodology, experiment definitions, and evaluation records.
- `docs/history/`: dated significant milestones and superseded historical records.

For a significant milestone, update the authoritative detailed document first, update affected audit/status documents next, replace the README latest-update snapshot, and add a dated history entry. Keep software/model/data versions distinct from the documentation-system version.

## 10. Definition of done

A task is complete only when:

- The requested scope is implemented without unrelated changes.
- Financial behavior and data assumptions are explicit and validated to the level claimed.
- Relevant tests and checks have actually run, or the execution limitation is clearly stated.
- Live trading remains disabled and no real order execution path is introduced.
- Documentation reflects the resulting state and does not overstate implementation or verification.
- The final report distinguishes completed work, verified results, unverified aspects, next steps, and blockers.

## 11. Initial project state

The repository was initialized as a clean starting point with only a short README. No Python engine, test suite, dependency configuration, data model, or accepted trading strategy is assumed to exist until inspected and documented.

This contract establishes engineering rules; it does not assert that any trading functionality has already been implemented or validated.
