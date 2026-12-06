from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

from tools.research_results.inspect_bundle import inspect_archive, safe_name


def test_safe_name_rejects_traversal_and_absolute_paths() -> None:
    assert safe_name("data/file.csv")
    assert not safe_name("../file.csv")
    assert not safe_name("/tmp/file.csv")
    assert not safe_name(r"data\file.csv")


def test_inspect_archive_checks_manifest_hashes_and_reports_csv(tmp_path: Path) -> None:
    csv_payload = b"timestamp_ms,close\n0,100\n900000,101\n"
    manifest = {
        "files": [{
            "name": "candles.csv",
            "sha256": __import__("hashlib").sha256(csv_payload).hexdigest(),
        }]
    }
    archive = tmp_path / "bundle.zip"
    report_path = tmp_path / "report.json"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("candles.csv", csv_payload)
        bundle.writestr("manifest.json", json.dumps(manifest))

    report = inspect_archive(str(archive), str(report_path))

    assert report["status"] == "INTAKE_OK"
    assert report["zip_integrity"] == "passed"
    assert report["hash_checks"][0]["status"] == "passed"
    csv_entry = next(item for item in report["entries"] if item["path"] == "candles.csv")
    assert csv_entry["csv_data_rows"] == 2
    assert json.loads(report_path.read_text(encoding="utf-8"))["status"] == "INTAKE_OK"


def test_inspect_archive_rejects_manifest_hash_mismatch(tmp_path: Path) -> None:
    archive = tmp_path / "bundle.zip"
    report_path = tmp_path / "report.json"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("candles.csv", b"timestamp_ms,close\n0,100\n")
        bundle.writestr("manifest.json", json.dumps({
            "files": [{"name": "candles.csv", "sha256": "0" * 64}]
        }))

    report = inspect_archive(str(archive), str(report_path))

    assert report["status"] == "REJECTED"
    assert any("SHA-256 mismatch" in error for error in report["errors"])


def test_inspect_archive_rejects_invalid_zip(tmp_path: Path) -> None:
    archive = tmp_path / "broken.zip"
    report_path = tmp_path / "report.json"
    archive.write_bytes(b"not a zip")

    report = inspect_archive(str(archive), str(report_path))

    assert report["status"] == "REJECTED"
    assert report["errors"]
