# Research data inbox

Upload each downloaded ZIP bundle into this folder through the GitHub web interface.

## User workflow

1. Open this folder in the repository.
2. Choose **Add file → Upload files**.
3. Select the ZIP downloaded from raymondovich.online.
4. Keep the original archive filename (or use a unique descriptive name).
5. Commit directly to `main`.
6. Return to ChatGPT and write: **«Загрузил»**.

A GitHub Actions workflow will inspect the ZIP and publish a JSON intake report under `research-results/reports/`. The report is committed automatically and can be read through the connected GitHub integration.

## Rules

- Use a new filename for every upload; do not overwrite a previous archive.
- Upload ZIP bundles only. Do not upload API keys, credentials, or private account data.
- Keep each archive below GitHub's file-size limits. GitHub's browser upload has a lower limit than Git's hard file limit; if an archive is rejected, do not split it manually—ask for an alternate storage path.
- The intake report checks archive integrity, inventory, manifests, and available SHA-256 declarations. It is an intake check, **not** the Stage 9.0 data-quality sign-off. The full audit must still verify candle coverage, duplicates, timestamp grids, 15m→1h aggregation, funding schedule limitations, and current-snapshot semantics.
