# Research intake reports

GitHub Actions writes one JSON report here for every new ZIP uploaded to `research-results/inbox/`.

Reports record:
- source archive and SHA-256;
- ZIP integrity and safe-entry checks;
- archive inventory and CSV row counts;
- parsed JSON manifests and declared file hashes;
- current-vs-historical snapshot declarations where present;
- warnings and intake status.

An intake report does not replace the Stage 9.0 market-data audit. Never treat a structurally readable archive as proof of complete or authentic exchange history.
