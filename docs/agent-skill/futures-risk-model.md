# Skill: Futures Risk Model

## Scope

Use for position sizing, leverage, initial/maintenance margin, Risk Limit tiers, liquidation, funding, fees, slippage, PnL, and ledger work.

## Preconditions

Before changing a financial model, establish and document:
- Bybit V5, linear USDT perpetual contract.
- Instrument and quote/settlement currency.
- Isolated or cross margin.
- One-way or hedge position mode.
- LONG/SHORT side and quantity convention.
- Entry/fill price and Mark Price semantics.
- Leverage and position margin/wallet balance treatment.
- Applicable Risk Limit tier and transition rules.
- Initial margin rate, maintenance margin rate, and maintenance-margin deduction.
- Maker/taker fees, funding, liquidation fee, and any other relevant costs.
- Tick size, quantity step, and rounding behavior.

If any required input is unknown, do not substitute a remembered or illustrative value. Mark the model incomplete or ask one precise question.

## Separation of concepts

Never conflate:
- Initial Margin (capital required to open/maintain the intended exposure).
- Maintenance Margin (minimum margin requirement).
- Liquidation Price (exchange-defined trigger estimate under specified assumptions).
- Bankruptcy Price (price at which position equity is exhausted under the model).
- Mark Price trigger observation.
- Actual liquidation process and execution price.

A liquidation-price formula is only valid for its declared margin mode, position mode, fee treatment, tier, and account assumptions. It must not be presented as a universal Bybit formula.

## Implementation requirements

- Pure calculations belong in isolated functions with explicit typed inputs/outputs.
- Use `Decimal` throughout; no binary floating-point financial arithmetic.
- Make tier selection and mmDeduction handling explicit.
- Model both long and short positions.
- Handle exact boundaries, zero/negative inputs, minimum size, maximum leverage, and tier transitions.
- Keep data retrieval outside formulas.
- Unknown or missing metadata must fail closed; never silently use a default margin rate.
- Record assumptions and provenance with any result so a UI or report cannot present an unqualified liquidation number.

## Intrabar semantics

OHLC does not reveal the order of events inside a candle. If stop, target, funding, and liquidation could occur within one candle:
- Use a documented conservative ordering, or
- Use a sufficiently granular verified data series.

Do not claim tick-level event accuracy from OHLC. Mark Price high/low must drive liquidation checks; last-price high/low must not.

## Accounting

Maintain explicit event records for fills, fees, funding, realized PnL, and margin changes as the model evolves. Required reconciliation targets include:
- `net_pnl = gross_pnl - fees - funding` (adapt signs explicitly if ledger conventions differ).
- `equity = balance + unrealized_pnl`.
- Opening and closing postings reconcile.
- Final equity equals initial equity plus all realized cashflows and remaining unrealized PnL.

Do not advance to partial fills or ledger completion until earlier model gates have passing tests.

## Acceptance evidence

Every formula change requires:
1. A written derivation tied to current official documentation or a clearly labeled mathematical derivation.
2. Hand-calculated examples with intermediate values.
3. LONG and SHORT tests.
4. Boundary and tier-transition tests.
5. Decimal precision and rounding tests.
6. Regression tests for previously accepted vectors.
7. Explicit limitations and unverified assumptions in the audit documentation.
