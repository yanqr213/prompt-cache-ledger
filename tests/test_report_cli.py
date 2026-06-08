import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from prompt_cache_ledger.analysis import analyze_records
from prompt_cache_ledger.cli import main
from prompt_cache_ledger.config import BudgetConfig, LedgerConfig
from prompt_cache_ledger.models import LedgerRecord
from prompt_cache_ledger.report import render_junit, render_json, render_markdown, render_report


def sample_result(budget_fail=False):
    config = LedgerConfig(prefix_tokens=2)
    if budget_fail:
        config = LedgerConfig(prefix_tokens=2, budgets=BudgetConfig(min_cache_hit_rate=1.0))
    records = [
        LedgerRecord("a", "2026-06-08T01:00:00Z", "m", "one two a", "r", 3, 1, 0, 100),
        LedgerRecord("b", "2026-06-08T01:01:00Z", "m", "one two b", "r", 3, 1, 2, 50),
    ]
    return analyze_records(records, config)


def capture_main(args):
    stdout = StringIO()
    stderr = StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(args)
    return code, stdout.getvalue(), stderr.getvalue()


class ReportCliTests(unittest.TestCase):
    def test_render_json_parseable(self):
        data = json.loads(render_json(sample_result()))
        self.assertEqual(len(data["records"]), 2)

    def test_render_markdown_contains_title(self):
        self.assertIn("# Prompt Cache Ledger 报告", render_markdown(sample_result()))

    def test_render_markdown_budget_pass(self):
        self.assertIn("PASS", render_markdown(sample_result()))

    def test_render_junit_parseable(self):
        root = ET.fromstring(render_junit(sample_result()))
        self.assertEqual(root.tag, "testsuite")

    def test_render_junit_failure(self):
        root = ET.fromstring(render_junit(sample_result(budget_fail=True)))
        self.assertEqual(root.attrib["failures"], "1")

    def test_render_report_invalid_format(self):
        with self.assertRaises(ValueError):
            render_report(sample_result(), "xml")

    def test_cli_help(self):
        code, stdout, _ = capture_main([])
        self.assertEqual(code, 0)
        self.assertIn("analyze", stdout)

    def test_cli_version(self):
        code, stdout, _ = capture_main(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("0.1.0", stdout)

    def test_cli_validate_config(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text("{}", encoding="utf-8")
            code, stdout, _ = capture_main(["validate-config", str(path)])
            self.assertEqual(code, 0)
            self.assertIn("通过", stdout)

    def test_cli_validate_bad_config(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text("{", encoding="utf-8")
            code, _, stderr = capture_main(["validate-config", str(path)])
            self.assertEqual(code, 1)
            self.assertIn("error:", stderr)

    def test_cli_analyze_stdout(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "logs.jsonl"
            path.write_text('{"request_id":"a","prompt":"p"}\n', encoding="utf-8")
            code, stdout, _ = capture_main(["analyze", str(path), "--format", "json"])
            self.assertEqual(code, 0)
            self.assertIn("cache_hit_rate", stdout)

    def test_cli_analyze_output_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "logs.jsonl"
            out = Path(temp) / "report.md"
            path.write_text('{"request_id":"a","prompt":"p"}\n', encoding="utf-8")
            code, _, _ = capture_main(["analyze", str(path), "--output", str(out), "--quiet"])
            self.assertEqual(code, 0)
            self.assertTrue(out.exists())

    def test_cli_budget_exit_code(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "logs.jsonl"
            cfg = Path(temp) / "config.json"
            log.write_text('{"request_id":"a","prompt":"p","input_tokens":10}\n', encoding="utf-8")
            cfg.write_text('{"budgets":{"min_cache_hit_rate":1.0}}', encoding="utf-8")
            code, _, _ = capture_main(["analyze", str(log), "--config", str(cfg), "--fail-on-budget"])
            self.assertEqual(code, 2)

    def test_module_invocation(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-m", "prompt_cache_ledger.cli", "--version"],
            cwd=str(root),
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
