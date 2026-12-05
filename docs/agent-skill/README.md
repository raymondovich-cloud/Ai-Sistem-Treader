# Agent Skills — Python Trading Engine

These local skills provide task-specific operating procedures for AI agents working in this repository. Root `AGENTS.md` and `docs/agent.md` are always mandatory; skills supplement them and never grant permission to deploy, access private exchange APIs, or place orders.

## How to use

1. Classify the task by affected layer.
2. Read only the skills relevant to that task.
3. If a task crosses layers, read each applicable skill.
4. Follow the skill's verification checklist.
5. If a skill conflicts with repository policy, repository policy wins.

## Skills catalogue

| Skill | Read when |
|---|---|
| [python-engineering.md](python-engineering.md) | Any Python implementation, refactor, type, dependency, or package-layout change. |
| [bybit-v5-market-data.md](bybit-v5-market-data.md) | Bybit V5 public API, Kline, Mark Price, instrument metadata, risk-limit metadata, pagination, or rate limits. |
| [futures-risk-model.md](futures-risk-model.md) | Position sizing, IM/MM, Risk Limit tiers, liquidation, funding, fees, PnL, or margin accounting. |
| [pytest-and-regression.md](pytest-and-regression.md) | Adding/fixing behavior, financial formulas, adapters, parsing, data quality, or CI tests. |
| [market-data-quality.md](market-data-quality.md) | Historical data ingestion, normalization, storage, timestamps, gaps, duplicates, or audits. |
| [security-and-operations.md](security-and-operations.md) | Environment settings, secrets, network clients, Cloudflare Worker, workflows, deployment, or operational changes. |
| [documentation-maintenance.md](documentation-maintenance.md) | Any change to architecture, behavior, assumptions, setup, CLI, project stage, or these instructions. |

## Skill maintenance

- Keep skills short, actionable, and specific to this codebase.
- Update a skill when a repeated review finds a missing rule.
- Do not duplicate the full root policy in every skill.
- When a new recurring workflow appears, propose a dedicated skill instead of adding unrelated rules to a generic file.
- Skills must describe the current repository, not a desired future architecture as if it already existed.
