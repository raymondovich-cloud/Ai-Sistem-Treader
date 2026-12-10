---
name: documentation-maintenance
description: Maintain the Python trading core's README, architecture, model specifications, research records, verification status, and dated history.
version: 1.0.0
---

# Skill: Documentation Maintenance

## When to use

Use when creating or changing documentation, architecture, data contracts, financial models, strategy specifications, research methodology, test evidence, dependencies, operational procedures, release information, or implementation findings.

## Documentation hierarchy

- `AGENTS.md`: mandatory repository-wide agent entrypoint.
- `docs/agent.md`: project scope, trading safety, engineering standards, workflow, and acceptance criteria.
- `docs/agent-skill/*.md`: task-specific agent procedures.
- `README.md`: concise current status, project baseline, documentation version, latest significant update, and links. It is not a changelog.
- Focused architecture/domain documents: current architecture, module responsibilities, data contracts, and financial-model specifications.
- Research documents: hypotheses, datasets, methodology, experiment configuration, evaluation, and limitations.
- Verification documents: test strategy, reference cases, audit findings, and known gaps.
- `docs/history/`: dated significant milestones and superseded historical records.

The directory layout may be refined as the implementation grows. Do not create speculative empty directories; introduce them with the first substantive document they contain.

## Required update workflow

1. Inspect the implementation, tests, configuration, and existing documentation relevant to the change.
2. Determine which factual statements, contracts, assumptions, or verification statuses have changed.
3. Update the authoritative detailed specification or document first.
4. Update affected architecture, model, research, or verification documents.
5. Update the root README's current status and latest-update snapshot. Replace the previous snapshot; do not append an activity log.
6. Add a dated record under `docs/history/` for a significant milestone, material model/architecture change, research decision, or verification transition. Do not create a history entry for every trivial edit.
7. Update `docs/agent.md` or relevant skills only when the process, safety rules, or engineering standards themselves change.
8. Verify relative links, paths, dates, version labels, formulas, units, and consistency across documents.
9. Review the diff for stale claims, unsupported conclusions, missing assumptions, and accidental loss of historical evidence.

## README rules

The README must quickly answer:

- What is this repository and what is explicitly outside its scope?
- What is the current implementation state?
- Which components are implemented, partial, experimental, planned, blocked, or absent?
- What are the current project/documentation versions, if assigned?
- What is the latest significant verified update?
- Where are the authoritative specifications, research records, and agent rules?

The latest-update section is one current snapshot. Replace it on the next significant update. Keep detailed chronology and superseded states in `docs/history/`.

Do not put a task-by-task log, unverified performance figures, or obsolete statuses in README.

## Versioning rules

Keep these version concepts separate:

- **Software release version:** only assign when an actual release process and release artifact exist.
- **Trading model/strategy version:** identify the exact model implementation and assumptions used by an experiment.
- **Data version:** identify the dataset snapshot, source, schema, and integrity state used by an experiment.
- **Documentation-system version:** tracks the documentation structure and policy, not trading functionality.

Do not increment a software version for documentation-only changes. Do not infer a model or data version from a Git branch name. Record commit SHAs, PR numbers, CI run IDs, dataset IDs, and results only after verification.

Use semantic versioning for software releases only when the release process is approved. A research hypothesis or unaccepted model is not a product release.

## Financial and research documentation rules

For every material financial formula or model, document as applicable:

- Definitions, symbols, units, and sign conventions.
- Instrument category and relevant exchange specification/version.
- Inputs and their provenance.
- Price source (including Mark Price versus Last Price where relevant).
- Precision, Decimal context, quantization, and rounding mode.
- Preconditions, boundary conditions, and invalid states.
- Event ordering and state transitions.
- Fees, funding, margin, and liquidation assumptions.
- Independent reference examples and expected outputs.
- Known limitations and cases not represented by the model.

For each research experiment, record:

- Hypothesis and acceptance/rejection criteria.
- Historical period and data version.
- Strategy/model version and configuration.
- Execution, fee, funding, and risk assumptions.
- Methodology, train/validation/test separation, and leakage controls.
- Results with relevant uncertainty and limitations.
- Exact code revision and reproducibility instructions.

Never present a hypothesis as confirmed without the required evidence. Preserve rejected and inconclusive outcomes.

## Accuracy and evidence rules

- Label status precisely: implemented, partial, experimental, proposed, rejected, blocked, not implemented, or superseded.
- Separate a design proposal from behavior present in code.
- Do not claim exchange parity without validated specifications and reference tests.
- Do not claim a calculation is correct merely because unit tests pass; explain the tested scope and remaining assumptions.
- Do not claim tests ran unless they actually ran.
- Do not present backtest performance without the period, data version, model version, methodology, and limitations.
- Never silently rewrite historical research conclusions when later evidence changes. Add a new record and mark the earlier conclusion as superseded where appropriate.
- Keep secrets, private API credentials, private URLs, and personal data out of documentation.

## Review checklist

- [ ] README status matches the implementation and authoritative documents.
- [ ] Software, model, data, and documentation versions are not conflated.
- [ ] Latest-update block describes only the latest significant verified milestone.
- [ ] Architecture and specifications distinguish implemented from proposed behavior.
- [ ] Financial formulas include units, assumptions, precision, and rounding where relevant.
- [ ] Research records identify period, data/model versions, and methodology.
- [ ] Rejected, inconclusive, and superseded results remain traceable.
- [ ] Verification claims match checks actually executed.
- [ ] Relative links and referenced paths resolve.
- [ ] No secrets or unsupported performance claims are present.
