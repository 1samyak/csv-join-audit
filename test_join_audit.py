from collections import Counter
from pathlib import Path
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from join_audit import audit, evaluate, key_counts, render_html


SCRIPT = Path(__file__).with_name("join_audit.py")


class JoinTests(unittest.TestCase):
    def test_many_many(self):
        result = audit(Counter(a=2), Counter(a=3))
        self.assertEqual(result["inner_rows"], 6)
        self.assertEqual(result["relation"], "many-to-many")
        self.assertEqual(result["multiplication_preview"][0]["estimated_rows"], 6)
        self.assertEqual(result["extra_rows_above_larger_side"], 3)

    def test_one_many(self):
        self.assertEqual(audit(Counter(a=1), Counter(a=3))["relation"], "one-to-many")

    def test_many_one(self):
        self.assertEqual(audit(Counter(a=3), Counter(a=1))["relation"], "many-to-one")

    def test_unmatched(self):
        result = audit(Counter(a=1, b=2), Counter(a=1, c=3), 4, 5)
        for key, expected in {"left_join_rows": 7, "right_join_rows": 9,
                              "full_outer_join_rows": 15, "right_unmatched_rows": 8,
                              "left_input_rows": 7, "right_input_rows": 9}.items():
            self.assertEqual(result[key], expected)
        self.assertEqual(result["relation"], "one-to-one")

    def test_no_overlap(self):
        self.assertEqual(audit(Counter(a=1), Counter())["relation"], "no-match")

    def test_preview_limit_and_order(self):
        left = Counter({"secret-key-1": 4, "secret-key-2": 7, "secret-key-3": 2})
        right = Counter({"secret-key-1": 2, "secret-key-2": 4, "secret-key-3": 2})
        report = audit(left, right, preview_limit=2)
        self.assertEqual([row["estimated_rows"] for row in report["multiplication_preview"]], [28, 8])
        self.assertNotIn("secret-key", json.dumps(report))
        self.assertEqual(len(audit(left, right, preview_limit=0)["multiplication_preview"]), 0)

    def test_mixed_matched_keys(self):
        # Both sides exhibit duplicates, though no individual key fans out on both sides.
        result = audit(Counter(a=1, b=2), Counter(a=3, b=1))
        self.assertEqual(result["relation"], "many-to-many")
        self.assertEqual(result["extra_rows_above_larger_side"], 0)

    def test_invalid_counts(self):
        for left in (Counter(a=-1), Counter(a=0), Counter(a=1.5), Counter(a=True)):
            with self.subTest(left=left), self.assertRaises(ValueError):
                audit(left, Counter(a=1))
        with self.assertRaises(ValueError):
            audit(Counter(a=1), Counter(a=1), preview_limit=-1)

    def test_expectation_checks_unmatched_duplicates(self):
        r = audit(Counter(a=1, b=2), Counter(a=1))
        self.assertEqual(r["relation"], "one-to-one")
        self.assertFalse(evaluate(r, expectation="one-to-many")["passed"])
        self.assertTrue(evaluate(r, expectation="many-to-one")["passed"])

    def test_row_cap_and_no_match(self):
        report = audit(Counter(x=1), Counter(y=1))
        self.assertTrue(evaluate(report, join="full", max_rows=2)["passed"])
        self.assertFalse(evaluate(report, join="full", max_rows=1)["passed"])
        self.assertFalse(evaluate(report, require_matches=True)["passed"])

    def test_html_escapes_title_and_hides_values(self):
        report = audit(Counter({"<script>alert(1)</script>": 2}), Counter({"<script>alert(1)</script>": 3}))
        report["checks"] = evaluate(report, expectation="one-to-one")
        html = render_html(report, '<img src=x onerror="alert(2)">')
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;img src=x onerror=&quot;alert(2)&quot;&gt;", html)
        self.assertNotIn("secret-key", html)
        self.assertIn(">FAIL<", html)
        self.assertIn("<td>6</td>", html)


class CSVTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.left = self.dir / "left.csv"
        self.right = self.dir / "right.csv"
        self.left.write_text("id,region\na,x\n a ,x\na,y\n,z\na,\n", encoding="utf-8")
        self.right.write_text("client,region\na,x\na,z\na,x\n", encoding="utf-8")

    def test_original_single_key_api(self):
        counts, missing = key_counts(self.left, "id")
        self.assertEqual(counts, Counter(a=4))
        self.assertEqual(missing, 1)

    def test_composite_key_blanks(self):
        counts, missing = key_counts(self.left, ["id", "region"])
        self.assertEqual(counts, Counter({("a", "x"): 2, ("a", "y"): 1}))
        self.assertEqual(missing, 2)

    def test_composite_key_no_string_collision(self):
        self.left.write_text('a,b\n"a,b",c\na,"b,c"\n', encoding="utf-8")
        counts, _ = key_counts(self.left, ["a", "b"])
        self.assertEqual(len(counts), 2)

    def test_ragged_and_bad_header(self):
        for content in ("id,region\na\n", "id,id\na,a\n", 'id,region\n"not closed,x'):
            with self.subTest(content=content):
                self.left.write_text(content, encoding="utf-8")
                with self.assertRaises((ValueError, csv.Error)):
                    key_counts(self.left, "id")

    def run_cli(self, *extra):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.left), str(self.right),
                               "--left-key", "id", "--left-key", "region",
                               "--right-key", "client", "--right-key", "region", *extra],
                              text=True, capture_output=True)

    def test_cli_json_html_and_ci_fail(self):
        path = self.dir / "report.html"
        result = self.run_cli("--expect", "many-to-one", "--max-rows", "3", "--html", str(path),
                              "--title", '<script>bad()</script>')
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["inner_rows"], 4)
        self.assertEqual(report["full_outer_join_rows"], 8)
        self.assertEqual(len(report["checks"]["failures"]), 2)
        html = path.read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;bad()&lt;/script&gt;", html)

    def test_cli_pass_and_row_bound(self):
        r = self.run_cli("--expect", "many-to-many", "--join", "full", "--max-rows", "8")
        self.assertEqual(r.returncode, 0)
        self.assertTrue(json.loads(r.stdout)["checks"]["passed"])

    def test_cli_protect_input(self):
        before = self.left.read_bytes()
        r = self.run_cli("--html", str(self.left))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.left.read_bytes(), before)

    def test_cli_key_count_mismatch(self):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.left), str(self.right),
                            "--left-key", "id", "--left-key", "region",
                            "--right-key", "client"], capture_output=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
