# SPDX-License-Identifier: MIT
"""CLI tests for ita-bhata-guard. Author: Abu Samet Ibna Haque."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ita_bhata_guard.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class TestCli(unittest.TestCase):
    def test_audit_examples(self):
        code, out, _ = run_cli([
            "audit",
            "--moulding", str(EXAMPLES / "moulding.csv"),
            "--kiln", str(EXAMPLES / "kiln.csv"),
            "--sorting", str(EXAMPLES / "sorting.csv"),
            "--sales", str(EXAMPLES / "sales.csv"),
            "--labour", str(EXAMPLES / "labour.csv"),
            "--today", "2026-12-30",
            "--season-end", "2027-02-28",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Moulded (green): 5,20,000", out)
        self.assertIn("COAL_OUTLIER", out)
        self.assertIn("LABOUR_OVERPAID", out)

    def test_audit_bn_json_csv_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "report.json"
            csv_path = Path(tmp) / "flags.csv"
            code, out, _ = run_cli([
                "audit", "--sales", str(EXAMPLES / "sales.csv"),
                "--today", "2026-12-30", "--lang", "bn",
                "--json", str(json_path), "--csv", str(csv_path),
            ])
            self.assertEqual(code, 0)
            self.assertIn("টাকার হিসাব", out)
            report = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(report["tool"], "ita-bhata-guard")
            self.assertIn("BUYER_DUE", csv_path.read_text(encoding="utf-8"))

    def test_strict_warnings_exit_code(self):
        code, _, _ = run_cli([
            "audit", "--sales", str(EXAMPLES / "sales.csv"),
            "--today", "2026-12-30", "--strict-warnings",
        ])
        self.assertEqual(code, 2)

    def test_no_input_is_error(self):
        code, _, err = run_cli(["audit"])
        self.assertEqual(code, 2)
        self.assertIn("at least one register", err)

    def test_missing_column_is_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.csv"
            bad.write_text("date,group\n2026-12-01,A\n", encoding="utf-8")
            code, _, err = run_cli(["audit", "--moulding", str(bad)])
            self.assertEqual(code, 2)
            self.assertIn("missing required column", err)

    def test_init_writes_templates_and_skips_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run_cli(["init", tmp])
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / "moulding.csv").exists())
            self.assertTrue((Path(tmp) / "labour.csv").exists())
            code, out, _ = run_cli(["init", tmp])
            self.assertEqual(code, 0)
            self.assertIn("skip (exists)", out)


if __name__ == "__main__":
    unittest.main()
