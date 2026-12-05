# Skill: Python Engineering

## Scope

Use for all Python source changes, including adapters, domain logic, CLIs, configuration, and refactoring.

## Repository rules

- Target Python 3.11+; CI currently runs 3.12.
- Preserve the existing `src/` package layout and import conventions.
- Dependencies are declared in `requirements.txt`; do not add Poetry, uv, a build backend, or a framework without approval.
- Follow the surrounding sync/async style. Do not block an async event loop with synchronous network or sleep calls.
- Use typed interfaces and small functions with one responsibility.
- Prefer immutable dataclasses for domain values where appropriate.
- Keep HTTP, filesystem, CLI parsing, and domain calculations in separate layers.

## Numeric correctness

- Financial inputs arrive as strings or integers and are parsed directly into `Decimal`.
- Never convert a financial `Decimal` to `float` for arithmetic, comparison, serialization, or persistence.
- Avoid `Decimal(float_value)`; it preserves binary floating-point artifacts.
- Validate finiteness and domain constraints (positive price, nonnegative quantity/fees where required).
- Apply tick/quantity rounding only where the exchange contract requires it, with an explicit rounding mode.
- Float is acceptable only for non-financial operational parameters such as bounded sleep durations.

## Error handling

- Raise specific, actionable exceptions at module boundaries.
- Do not silently swallow malformed rows or exchange errors.
- Retry only transient network/HTTP failures, with bounded attempts and backoff.
- Ensure clients created by a function are closed in `finally` or context managers; do not close injected clients owned by callers.
- Avoid logging full request URLs if they may contain sensitive query parameters.

## Review checklist

- [ ] Public functions have useful type hints.
- [ ] Financial arithmetic is Decimal-only.
- [ ] No hidden network/filesystem side effects in domain calculations.
- [ ] Resource ownership and async behavior are correct.
- [ ] Exceptions preserve useful context without leaking secrets.
- [ ] Existing public contracts remain compatible or migration is documented.
