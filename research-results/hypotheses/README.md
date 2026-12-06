# Research hypothesis catalogue

This directory records each registered hypothesis with its immutable dataset identity, code/config provenance, evaluation partition, metrics, and disposition.

- [H1 v1.0.0 — REJECTED_ON_VALIDATION](H1-v1.json): corrected half-open Validation v2 produced 559 completed trades, net expectancy −13.08 USDT/trade, and 0/6 positive walk-forward folds. Validation v1 is retained but superseded. The final Test remains unopened.
- [H2 v1.0.0 — IMPLEMENTED_NOT_EVALUATED](H2-v1.json): user-approved Donchian breakout with volume confirmation. Fixed Decimal signal rules and a Validation-only unified-lifecycle runner are implemented; synthetic CI tests pass. No historical dataset backtest, Validation, or Test run has been authorized or performed.

A Validation rejection is not a final-Test result. Parameters must not be changed and re-labelled as the same hypothesis version. The current untouched Test family contains H1 and H2; any additional candidate must be added to the multiplicity family before Test access, with the adjustment recalculated prospectively.
