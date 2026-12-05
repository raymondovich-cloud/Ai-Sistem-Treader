# Skill: Pytest and Regression Testing

## Scope

Use whenever behavior changes, especially for parsers, financial calculations, pagination, storage, data quality, or backtesting.

## Test conventions

- Use pytest and the existing test layout under `tests/`.
- Keep unit tests offline and deterministic.
- Mock HTTP with the existing HTTP client tooling; do not call public exchange APIs from unit tests.
- Prefer small fixtures that expose the exact input and expected output.
- Test public behavior and contracts rather than private implementation details unless the private behavior is itself the defect.
- Avoid adding dependencies solely for one test without approval.

## Financial test design

For every financial formula include:
- A hand-calculated reference vector.
- LONG and SHORT cases.
- Zero, negative, minimum, and boundary inputs.
- Exact tick/quantity-step rounding cases.
- Risk tier transitions and the exact tier threshold.
- Decimal precision assertions.
- Error/fail-closed behavior for missing or invalid metadata.

For candle-based simulation include:
- Event at candle open, high/low boundary, and close.
- Stop and target both touched in one candle.
- Liquidation and protective exit both possible in one candle.
- Funding timestamp inside a candle.
- Missing next candle and end-of-data behavior.
- No-lookahead timing.

## Regression policy

- Every fixed bug gets a regression test that fails before the fix and passes after it.
- Do not delete or weaken an existing assertion to make a suite green without explaining why the old assertion was invalid.
- When a fixture represents exchange data, identify endpoint, category, symbol, retrieval/documentation date, and any normalization.
- Prefer exact `Decimal("...")` expectations to approximate float comparisons.

## Verification sequence

```bash
python -m pytest -q tests/test_<relevant_module>.py
python -m pytest -q
```

If a command cannot run, report the reason and do not imply success. Inspect GitHub Actions for the latest relevant commit when the task depends on CI. Separate unit tests from optional network smoke tests.
