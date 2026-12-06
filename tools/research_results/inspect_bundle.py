"""Create a safe, deterministic intake report for uploaded research ZIP bundles."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import zipfile
from pathlib import PurePosixPath
from typing import Any

try:
    from .audit_market_bundle import audit_payloads
except ImportError:  # Direct CLI execution places this directory on sys.path.
    from audit_market_bundle import audit_payloads


MAX_ENTRIES = 2_000
MAX_UNCOMPRESSED_BYTES = 2_000_000_000


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in name


def collect_hash_declarations(value: Any) -> list[tuple[str, str]]:
    declarations: list[tuple[str, str]] = []
    if isinstance(value, dict):
        filename = value.get("file") or value.get("filename") or value.get("name") or value.get("path")
        digest = value.get("sha256") or value.get("SHA256")
        if isinstance(filename, str) and isinstance(digest, str) and re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            declarations.append((filename, digest.lower()))
        for child in value.values():
            declarations.extend(collect_hash_declarations(child))
    elif isinstance(value, list):
        for child in value:
            declarations.extend(collect_hash_declarations(child))
    return declarations


def inspect_archive(archive_path: str, report_path: str) -> dict[str, Any]:
    archive_bytes = open(archive_path, "rb").read()
    report: dict[str, Any] = {
        "schema_version": 1,
        "archive": archive_path,
        "archive_sha256": sha256(archive_bytes),
        "archive_size_bytes": len(archive_bytes),
        "status": "REJECTED",
        "zip_integrity": "not_checked",
        "entries": [],
        "json_documents": [],
        "hash_checks": [],
        "warnings": [],
        "errors": [],
    }

    try:
        with zipfile.ZipFile(archive_path) as bundle:
            infos = bundle.infolist()
            if len(infos) > MAX_ENTRIES:
                raise ValueError(f"archive contains too many entries: {len(infos)}")
            total_size = sum(info.file_size for info in infos)
            if total_size > MAX_UNCOMPRESSED_BYTES:
                raise ValueError(f"uncompressed archive exceeds {MAX_UNCOMPRESSED_BYTES} bytes")
            unsafe = [info.filename for info in infos if not safe_name(info.filename)]
            if unsafe:
                raise ValueError(f"unsafe archive paths: {unsafe[:10]}")
            bad_member = bundle.testzip()
            if bad_member:
                raise ValueError(f"CRC check failed for {bad_member}")

            report["zip_integrity"] = "passed"
            payloads: dict[str, bytes] = {}
            for info in infos:
                if info.is_dir():
                    continue
                payload = bundle.read(info)
                payloads[info.filename] = payload
                entry: dict[str, Any] = {
                    "path": info.filename,
                    "size_bytes": info.file_size,
                    "sha256": sha256(payload),
                }
                if info.filename.lower().endswith(".csv"):
                    try:
                        text = payload.decode("utf-8-sig")
                        rows = list(csv.reader(text.splitlines()))
                        entry["csv_header"] = rows[0] if rows else []
                        entry["csv_data_rows"] = max(0, len(rows) - 1)
                    except (UnicodeDecodeError, csv.Error) as exc:
                        entry["csv_error"] = str(exc)
                        report["warnings"].append(f"CSV could not be parsed as UTF-8: {info.filename}")
                report["entries"].append(entry)

            declarations: list[tuple[str, str, str]] = []
            for name, payload in payloads.items():
                if name.lower().endswith(".json"):
                    try:
                        document = json.loads(payload.decode("utf-8-sig"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        report["errors"].append(f"Invalid JSON {name}: {exc}")
                        continue
                    report["json_documents"].append({
                        "path": name,
                        "top_level_type": type(document).__name__,
                        "top_level_keys": sorted(document.keys()) if isinstance(document, dict) else [],
                    })
                    for target, digest in collect_hash_declarations(document):
                        declarations.append((name, target, digest))

            for manifest_name, target, expected in declarations:
                matches = [path for path in payloads if path == target or path.endswith("/" + target)]
                if len(matches) != 1:
                    report["hash_checks"].append({
                        "manifest": manifest_name, "target": target,
                        "status": "unresolved", "matches": matches,
                    })
                    report["warnings"].append(f"Manifest target not uniquely found: {target}")
                    continue
                actual = sha256(payloads[matches[0]])
                passed = actual == expected
                report["hash_checks"].append({
                    "manifest": manifest_name, "target": matches[0],
                    "expected": expected, "actual": actual,
                    "status": "passed" if passed else "failed",
                })
                if not passed:
                    report["errors"].append(f"SHA-256 mismatch: {matches[0]}")

            if not any(path.lower().endswith(".csv") for path in payloads):
                report["warnings"].append("No CSV datasets found in archive")
            if not any(path.lower().endswith(".json") for path in payloads):
                report["warnings"].append("No JSON manifests found in archive")
            report["stage_9_0_audit"] = audit_payloads(payloads)
            report["status"] = "INTAKE_OK" if not report["errors"] else "REJECTED"
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        report["errors"].append(str(exc))

    with open(report_path, "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write("\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    result = inspect_archive(args.archive, args.report)
    print(json.dumps({
        "status": result["status"],
        "archive_sha256": result["archive_sha256"],
        "entries": len(result["entries"]),
        "errors": result["errors"],
        "warnings": result["warnings"],
    }, ensure_ascii=False))
    if result["status"] != "INTAKE_OK":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
