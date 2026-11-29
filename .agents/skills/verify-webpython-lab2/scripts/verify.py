"""Rebuild and validate P2 rows using the saved HTTP bodies and cron records."""

import csv
from datetime import datetime
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[4]
EVIDENCE = ROOT / "P2/evidence"
PROJECTS = ("django", "fastapi", "uvicorn")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(content):
    return sha256(content).hexdigest()


class LabEvidence(unittest.TestCase):
    def test_structure(self):
        for path in ("question.pdf", "T4/protocol.md", "T4/analysis.md", "P2/release-watch/SKILL.md",
                     "Ход работы/compose.yaml", "Защита.md", "Отчёт.pdf"):
            with self.subTest(path=path):
                artifact = ROOT / path
                self.assertTrue(artifact.is_file() and artifact.stat().st_size, path)
        self.assertTrue((ROOT / "Отчёт.pdf").read_bytes().startswith(b"%PDF-"))

    def test_messenger_evidence(self):
        stand = ROOT / "Ход работы"
        proof = read_json(stand / "evidence/telegram-memory.json")
        before, after = proof["messages"]
        self.assertEqual((before["role"], after["role"]), ("user", "assistant"))
        self.assertNotIn("КЕДР-274", before["text"])
        self.assertNotIn("индиго", before["text"])
        self.assertEqual(after["text"], "КЕДР-274, индиго.")
        self.assertIn("КЕДР-274", (stand / "hermes/memories/MEMORY.md").read_text())
        self.assertIn("индиго", (stand / "hermes/memories/USER.md").read_text())
        self.assertTrue(proof["runtime"]["both_markers_in_prompt"])
        self.assertEqual(proof["runtime"]["api_calls"], 1)
        self.assertGreater(datetime.fromisoformat(after["utc"]), datetime.fromisoformat(before["utc"]))
        evidence = stand / "evidence"
        self.assertTrue((evidence / "telegram-desktop.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue((evidence / "telegram-denied.jpg").read_bytes().startswith(b"\xff\xd8"))
        gateway = (evidence / "gateway-extract.log").read_text()
        self.assertIn("telegram connected", gateway)
        self.assertIn("Blocked unauthorized user [ID]", gateway)

    def test_manual_skill_run(self):
        evidence = read_json(EVIDENCE / "manual-check.json")
        self.assertEqual(evidence["skill"], "release-watch")
        self.assertEqual(evidence["exit_code"], 0)
        self.assertEqual(evidence["tool_exit_code"], 0)
        self.assertEqual(evidence["tool_calls"], 1)
        self.assertEqual(evidence["summary"]["status"], "ok")
        csv_path = EVIDENCE / "manual-packages.csv"
        self.assertEqual(sha(csv_path.read_bytes()), evidence["csv_sha256"])
        with csv_path.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), evidence["summary"]["rows"])
        self.assertEqual([row["project"] for row in rows], list(PROJECTS))

    def test_failure_cases(self):
        subprocess.run([sys.executable, str(ROOT / "P2/check_failures.py")], check=True)

    def test_cron_artifacts(self):
        runs = sorted((EVIDENCE / "runs").glob("*/run.json"))
        self.assertGreaterEqual(len(runs), 3, "expected three autonomous Hermes runs")
        self.assertEqual(len(runs), len({path.parent.name for path in runs}))
        starts = set()
        script_digest = sha((ROOT / "P2/release-watch/pypi_snapshot.py").read_bytes())
        cron_outputs = {
            report["run_id"]: report
            for report in map(read_json, (EVIDENCE / "cron").glob("*.json"))
        }
        executions = read_json(EVIDENCE / "executions.json")
        self.assertEqual(len(executions), len(runs))
        self.assertEqual(len(cron_outputs), len(runs))
        self.assertEqual(len({event["job_id"] for event in executions}), 1)
        daily = EVIDENCE / "daily"
        daily_event = read_json(daily / "execution.json")
        self.assertNotIn(daily_event["job_id"], {event["job_id"] for event in executions})
        daily_header, daily_stdout = (daily / "cron-output.md").read_text().split("\n---\n", 1)
        self.assertIn(f'**Job ID:** {daily_event["job_id"]}', daily_header)
        self.assertIn("**Mode:** no_agent (script)", daily_header)
        daily_report = json.loads(daily_stdout)
        cron_outputs[daily_report["run_id"]] = daily_report
        runs.append(daily / daily_report["run_id"] / "run.json")
        executions.append(daily_event)
        self.assertEqual(len({event["scheduled_instant"] for event in executions}), len(runs))
        for path, event in zip(runs, executions, strict=True):
            with self.subTest(run=path.parent.name):
                report = read_json(path)
                self.assertEqual(report["run_id"], path.parent.name)
                self.assertEqual(cron_outputs.get(report["run_id"]), report)
                self.assertEqual(report["script_sha256"], script_digest)
                self.assertEqual(report["status"], "ok")
                self.assertEqual(report["rows"], len(PROJECTS))
                self.assertEqual(report["expected_rows"], len(PROJECTS))
                start = datetime.fromisoformat(report["started_at"])
                finish = datetime.fromisoformat(report["finished_at"])
                self.assertGreater(report["elapsed_seconds"], 0)
                self.assertGreaterEqual(finish, start)
                self.assertEqual(event["source"], "builtin")
                self.assertEqual(event["status"], "completed")
                self.assertEqual(event["delivery_outcome"], "suppressed")
                scheduled = datetime.fromisoformat(event["scheduled_instant"])
                launched = datetime.fromisoformat(event["started_at"])
                recorded = datetime.fromisoformat(event["finished_at"])
                self.assertLessEqual(scheduled, launched)
                self.assertLessEqual(launched, start)
                self.assertLessEqual(finish, recorded)
                self.assertNotIn(start, starts)
                starts.add(start)
                for counter in ("llm_requests", "input_tokens", "output_tokens"):
                    self.assertEqual(report[counter], 0)

                csv_path = path.with_name("packages.csv")
                self.assertEqual(sha(csv_path.read_bytes()), report["csv_sha256"])
                with csv_path.open(encoding="utf-8", newline="") as file:
                    rows = list(csv.DictReader(file))
                self.assertEqual([row["project"] for row in rows], list(PROJECTS))
                self.assertEqual([source["project"] for source in report["sources"]], list(PROJECTS))
                for source, row in zip(report["sources"], rows, strict=True):
                    self.assertEqual(source["http_status"], 200)
                    self.assertEqual(source["status"], "ok")
                    original = gzip.decompress(path.with_name(source["snapshot"]).read_bytes())
                    self.assertEqual(sha(original), source["response_sha256"])
                    info = json.loads(original)["info"]
                    self.assertEqual(row["version"], info["version"])
                    self.assertEqual(row["requires_python"].removeprefix("'"), info["requires_python"] or "")
                    self.assertEqual(info["name"].lower(), row["project"])
                    self.assertEqual(row["source"], f"https://pypi.org/pypi/{row['project']}/json")


if __name__ == "__main__":
    unittest.main(verbosity=2)
