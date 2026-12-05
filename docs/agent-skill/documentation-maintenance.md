# Skill: Documentation Maintenance

## Scope

Use when changing or creating repository policies, architecture, market assumptions, CLI behavior, setup, dependencies, data formats, operational procedures, or stage status.

## Documentation hierarchy

- `AGENTS.md`: mandatory repository-wide policy for agents.
- `docs/agent.md`: detailed task workflow, Python conventions, project map, and definition of done.
- `docs/agent-skill/README.md`: skill selection catalogue.
- `docs/agent-skill/*.md`: task-specific procedures.
- `docs/futures-core/architecture.md`: intended futures model, boundaries, and ordered development gates.
- `docs/futures-core/audit-findings.md`: evidence-based current implementation state and blockers.
- `README.md`: setup, commands, user-facing capability/status summary.

## Rules

- Separate current implementation from planned design.
- Use precise status labels: implemented, adapter-only, integrated, tested, blocked, or not implemented.
- Never say a model is liquidation-aware, margin-accurate, or execution-ready unless code and tests support that claim.
- Record official source, API version, and verification date for exchange-specific rules.
- Document assumptions, units, timestamp semantics, file paths, and command examples.
- Update the audit when an implementation changes the findings or closes a blocker.
- Do not duplicate large sections across documents; link to the authoritative document.
- Keep commands executable against the current repository layout.
- Do not claim tests were run as part of a documentation-only change unless they actually were.

## Review checklist

- [ ] Documentation matches current code and tests.
- [ ] Planned capabilities are not described as implemented.
- [ ] Financial assumptions and unverified inputs are explicit.
- [ ] Commands and paths exist.
- [ ] Cross-document links and terminology are consistent.
- [ ] Security and live-trading boundaries remain explicit.
