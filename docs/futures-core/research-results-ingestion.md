# Research results intake

**Stage:** 9.0 — historical data acquisition and audit  
**Status:** intake automation implemented; semantic Stage 9.0 audit remains mandatory.

## User workflow

1. Download a ZIP bundle from the website.
2. Upload it unchanged to `research-results/inbox/` on the repository's `main` branch.
3. Commit the upload.
4. Tell the assistant: `Загрузил`.

A push-triggered GitHub Actions workflow checks ZIP CRC/integrity, rejects unsafe paths and oversized expanded archives, inventories CSV/JSON members, parses JSON documents, and verifies SHA-256 declarations it can resolve. It writes a JSON report to `research-results/reports/<archive-name>.report.json`.

## Important limitations

- The intake report is not a Stage 9.0 quality approval. It does not by itself prove complete candle coverage, duplicate-free timestamps, Last/Mark grid equality, exact 15m-to-1h aggregation, or historical funding cadence.
- A manifest hash proves byte consistency against that manifest, not cryptographic authenticity of the original Bybit response.
- Instrument metadata and Risk Limit tiers in the website bundle are current retrieval-time snapshots, not historical snapshots for the requested candle range.
- The assistant's GitHub connector can read the generated text report and repository text files, but it does not download binary ZIP archives. Deep semantic auditing must therefore be performed by deterministic repository code/CI and reported in machine-readable text.
- ZIP files committed to Git increase repository history size. Do not overwrite or repeatedly upload the same archive. If archive sizes or retention become material, move raw bundles to external object storage rather than Git history.

## Naming

Use unique, descriptive names, for example:

`BTCUSDT_bybit_2025-12-01_to_2026-12-01.zip`

Avoid spaces and reuse of filenames.
