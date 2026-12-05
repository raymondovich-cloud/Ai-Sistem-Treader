# Skill: Security and Operations

## Scope

Use for settings, secrets, HTTP clients, GitHub Actions, Cloudflare Worker, deployment, data sharing, and operational workflows.

## Secrets and credentials

- Never commit API keys, access tokens, passwords, cookies, or private account data.
- Keep `.env` ignored; `.env.example` contains names and safe placeholders only.
- Public market-data tasks do not require private Bybit credentials. Do not request or add them.
- If a future private integration is separately authorized, secrets must be stored in an approved server-side secret store, never in browser code, fixtures, logs, or artifacts.
- Do not enable withdrawal permissions. Do not add order execution without separate explicit authorization.

## Network and external services

- Keep public market-data adapters read-only.
- Validate response bodies and bound timeouts, retries, and pagination.
- Unit tests must not require live services.
- Do not bypass regional or account restrictions.
- Treat public share links as accessible to anyone possessing the link; never include private information in shared bundles.

## Configuration

- Follow `src/config/settings.py` and Pydantic Settings conventions.
- Preserve safe defaults: `trading_mode=signals`, `enable_live_trading=false`.
- Validate configuration values at startup where invalid values could affect financial or safety behavior.
- Never print secret values when reporting configuration.

## CI and operations

- Inspect the workflow before changing it.
- Preserve least-privilege GitHub Actions permissions.
- Pin or constrain dependencies according to existing project conventions.
- Distinguish offline unit tests from workflows that download market data or create artifacts.
- No deployment, Worker mutation, production data deletion, or permission changes without explicit approval.
