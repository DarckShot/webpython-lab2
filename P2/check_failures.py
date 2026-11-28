"""Reproduce P2's error cases without generating errors on the live service."""

from email.message import Message
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).parent / "release-watch"))
from pypi_snapshot import run


class Response(io.BytesIO):
    status = 200


def response(name):
    return Response(json.dumps({"info": {"name": name, "version": "1.2.3",
                                         "requires_python": ">=3.10"}}).encode())


class FailureBehavior(TestCase):
    def test_partial_does_not_invent_a_version(self):
        def open_source(request, timeout):
            name = request.full_url.split("/")[-2]
            if name == "django":
                return response(name)
            if name == "fastapi":
                return Response(b'{"info": {}}')
            raise URLError("test: host unreachable")

        with TemporaryDirectory() as directory:
            root = Path(directory)
            result = run(root, opener=open_source)
            self.assertEqual(result["status"], "partial")
            self.assertEqual([s["status"] for s in result["sources"]], ["ok", "empty", "unavailable"])
            self.assertEqual(result["rows"], 1)
            content = (root / result["run_id"] / "packages.csv").read_text()
            self.assertNotIn("fastapi", content)
            self.assertNotIn("uvicorn", content)

    def test_empty_returns_header_only(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            result = run(root, opener=lambda request, timeout: Response(b""))
            self.assertEqual(result["status"], "empty")
            self.assertEqual(result["rows"], 0)
            content = (root / result["run_id"] / "packages.csv").read_text()
            self.assertEqual(content, "project,version,requires_python,source\n")

    def test_rate_limit_reports_delay_and_never_retries(self):
        calls = []

        def open_source(request, timeout):
            calls.append(request.full_url)
            headers = Message()
            headers["Retry-After"] = "120"
            raise HTTPError(request.full_url, 429, "test: Too Many Requests", headers, None)

        with TemporaryDirectory() as directory:
            result = run(Path(directory), opener=open_source)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(len(calls), 3)
            self.assertEqual(len(set(calls)), 3)
            self.assertEqual(result["rows"], 0)
            for source in result["sources"]:
                self.assertEqual(source["status"], "rate_limited")
                self.assertEqual(source["retry_after_seconds"], 120)

    def test_invalid_metadata_is_not_exported(self):
        with TemporaryDirectory() as directory:
            result = run(Path(directory), opener=lambda request, timeout: response("other-project"))
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["rows"], 0)
            self.assertTrue(all(s["status"] == "invalid" for s in result["sources"]))


if __name__ == "__main__":
    main(verbosity=2)
