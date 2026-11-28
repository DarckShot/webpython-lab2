#!/usr/bin/env python3
"""Export comparable PyPI metadata snapshots for a fixed research stack."""

import argparse
import csv
from datetime import UTC, datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PROJECTS = ("django", "fastapi", "uvicorn")
FIELDS = ("project", "version", "requires_python", "source")
MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 8


def utc_now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def digest(content):
    return hashlib.sha256(content).hexdigest()


def extract(project, url, payload):
    if payload is None or payload == {}:
        return None
    info = payload["info"]
    if not info or not info.get("version"):
        return None
    normalized = re.sub(r"[-_.]+", "-", info["name"]).lower()
    version = info["version"]
    requires_python = info.get("requires_python") or ""
    if normalized != project or not re.fullmatch(r"[0-9][0-9A-Za-z.!+_-]{0,79}", version):
        raise ValueError("invalid project or version")
    if not isinstance(requires_python, str) or not re.fullmatch(r"[<>!=~0-9.,* ]{0,120}", requires_python):
        raise ValueError("invalid requires_python")
    # JSON quoting is insufficient for formula interpretation by spreadsheets.
    if requires_python.lstrip().startswith("="):
        requires_python = "'" + requires_python
    return dict(zip(FIELDS, (project, version, requires_python, url), strict=True))


def fetch(project, snapshot_dir, opener):
    url = f"https://pypi.org/pypi/{project}/json"
    result = {"project": project, "url": url, "started_at": utc_now()}
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "WebPythonLab2/1.0"})
    try:
        with opener(request, timeout=TIMEOUT) as response:
            result["http_status"] = response.status
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        with error:
            result["http_status"] = error.code
            result["status"] = "rate_limited" if error.code == 429 else "unavailable"
            retry_after = error.headers.get("Retry-After", "") if error.headers else ""
            if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 8:
                result["retry_after_seconds"] = int(retry_after)
    except (URLError, OSError):
        result["status"] = "unavailable"
    else:
        if len(raw) > MAX_BYTES:
            result["status"] = "invalid"
        else:
            snapshot = snapshot_dir / f"{project}.json.gz"
            snapshot.write_bytes(gzip.compress(raw, mtime=0))
            result["snapshot"] = snapshot.name
            result["response_sha256"] = digest(raw)
            try:
                row = extract(project, url, json.loads(raw) if raw.strip() else None)
            except (ValueError, TypeError, AttributeError, KeyError):
                result["status"] = "invalid"
            else:
                result["status"] = "ok" if row else "empty"
                if row:
                    result["row"] = row
    result["finished_at"] = utc_now()
    return result


def run(output, origins=PROJECTS, opener=urlopen):
    start_clock = perf_counter()
    started_at = utc_now()
    if not origins or len(set(origins)) != len(origins):
        raise ValueError("project list must be non-empty and unique")
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=output))
    run_id = f"{started_at.replace('+00:00', 'Z').replace(':', '')}-{staging.name.removeprefix('.staging-')}"
    try:
        records = [fetch(project, staging, opener) for project in origins]
        rows = [record["row"] for record in records if record["status"] == "ok"]
        statuses = {record["status"] for record in records}
        if statuses == {"ok"}:
            status = "ok"
        elif rows:
            status = "partial"
        elif statuses == {"empty"}:
            status = "empty"
        else:
            status = "failed"
        csv_path = staging / "packages.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        report = {
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": utc_now(),
            "elapsed_seconds": round(perf_counter() - start_clock, 6),
            "status": status,
            "expected_rows": len(origins),
            "rows": len(rows),
            "sources": records,
            "csv_sha256": digest(csv_path.read_bytes()),
            "script_sha256": digest(Path(__file__).read_bytes()),
            "llm_requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
        }
        (staging / "run.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staging.rename(output / run_id)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "pypi-runs")
    arguments = parser.parse_args()
    print(json.dumps(run(arguments.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
