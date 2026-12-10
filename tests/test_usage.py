import os
import subprocess
import sys
import unittest

from helpers import SCRIPTS, RunCase
from markdown_text import table_cells

LONG_NOTE = "The code path looks wrong because of the earlier branch. " * 12
BATCH_HEADER = "# verify batch 1\nmodel: sonnet  effort: medium  started: 10:00  finished: 10:07\nfindings: 7, 9\nusage: 61.4k tokens, 6m 40s\n\nbody\n"


class UsageCase(RunCase):
    def setUp(self):
        super().setUp()
        self.write("scope.md", "scope\n")
        self.touch("scope.md", 1000)

    def touch(self, name, mtime):
        os.utime(os.path.join(self.run_dir, name), (mtime, mtime))

    def write_new(self, name, text):
        self.write(name, text)
        self.touch(name, 2000)

    def usage(self, *flags):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "usage.py"), self.run_dir, *flags], capture_output=True, text=True, check=True).stdout

    def run_split(self):
        for merged_id in (7, 9):
            os.remove(os.path.join(self.run_dir, f"verify/{merged_id}.md"))
        batch = (
            self.read("verify-batches/1.md") + "id: 7 | verdict: confirmed | confidence: 80 | note: a\nid: 9 | verdict: confirmed | confidence: 80 | note: b\n"
        )
        self.write_new("verify-batches/1.md", batch)
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "split-verdicts.py"), self.run_dir], capture_output=True, text=True, check=True)
        for merged_id in (7, 9):
            self.touch(f"verify/{merged_id}.md", 2000)

    def verifier_table(self):
        return self.usage().split("### Verifiers")[1]

    def verifier_row_cells(self):
        return [table_cells(line) for line in self.verifier_table().splitlines() if line.startswith("|")]

    def assertHasRow(self, *cells):
        self.assertTrue(any(row[: len(cells)] == list(cells) for row in self.verifier_row_cells()), cells)


class PerFindingTest(UsageCase):
    def test_the_table_for_a_run_with_no_batch(self):
        self.write_new("verify/1.md", "verdict\nmodel: opus  usage: 30.0k tokens, 2m 00s\n")
        self.assertEqual(
            self.verifier_table().splitlines()[2:5],
            [
                "| scope    | model | instances | findings | tokens | total time | median time | unknown |",
                "| -------- | ----- | --------- | -------- | ------ | ---------- | ----------- | ------- |",
                "| verifier | opus  | 1         | 1        | 30k    | 2m 00s     | 2m 00s      | 0       |",
            ],
        )

    def test_usage_is_read_after_a_long_note(self):
        self.write_new("verify/1.md", f"{LONG_NOTE}\nmodel: opus  usage: 30.0k tokens, 2m 00s\n")
        self.assertHasRow("verifier", "opus", "1", "1", "30k", "2m 00s", "2m 00s", "0")

    def test_files_older_than_scope_are_left_out(self):
        self.write_new("verify/1.md", "model: opus  usage: 30.0k tokens, 2m 00s\n")
        self.write("verify/2.md", "model: opus  usage: 30.0k tokens, 2m 00s\n")
        self.touch("verify/2.md", 10)
        self.assertHasRow("verifier", "opus", "1", "1")


class BatchedTest(UsageCase):
    def setUp(self):
        super().setUp()
        self.write_new("verify-batches/1.md", BATCH_HEADER)
        self.write_new("verify/7.md", f"{LONG_NOTE}\nmodel: sonnet  batch: verify-batches/1.md\n")
        self.write_new("verify/9.md", "verdict\nmodel: sonnet  batch: verify-batches/1.md\n")

    def test_the_batched_verifier_is_its_own_row_with_its_findings(self):
        self.assertHasRow("batched verifier", "sonnet", "1", "2", "61k", "6m 40s", "6m 40s", "0")

    def test_batch_written_files_are_not_instances_and_not_unknown(self):
        table = self.verifier_table()
        self.assertNotIn(["verifier", "sonnet"], [row[:2] for row in self.verifier_row_cells()])
        self.assertIn("Total: 1 instances, 61k tokens.", table)

    def test_a_batch_file_older_than_scope_is_left_out(self):
        self.touch("verify-batches/1.md", 10)
        self.assertNotIn("batched verifier", self.verifier_table())

    def test_a_batch_file_with_no_usage_figure_is_unknown(self):
        self.write_new("verify-batches/1.md", BATCH_HEADER.replace("61.4k tokens, 6m 40s", "unknown"))
        self.assertHasRow("batched verifier", "sonnet", "1", "2", "-", "-", "-", "1")

    def test_a_batch_with_no_model_line_counts_its_findings_under_the_unknown_model(self):
        self.write_new("verify-batches/1.md", BATCH_HEADER.replace("model: sonnet  effort: medium  started: 10:00  finished: 10:07\n", ""))
        self.run_split()
        self.assertHasRow("batched verifier", "?", "1", "2")

    def test_no_batched_row_without_batch_files(self):
        os.remove(os.path.join(self.run_dir, "verify-batches/1.md"))
        self.assertNotIn("batched verifier", self.verifier_table())


class ReviewerLensTest(UsageCase):
    def test_a_raw_file_is_counted_under_the_lens_in_its_header(self):
        self.write_new("raw/security-reread.md", "# security on all\nmodel: opus  usage: 30.0k tokens, 2m 00s\n")
        reviewers = self.usage().split("### Reviewers")[1]
        self.assertIn("security", reviewers)
        self.assertNotIn("security-reread", reviewers)


class AppendTest(UsageCase):
    def setUp(self):
        super().setUp()
        self.write_new("verify/1.md", "verdict\nmodel: opus  usage: 30.0k tokens, 2m 00s\n")

    def test_the_table_is_added_after_the_plan(self):
        self.write("plan.md", "# Plan\n\nbody\n")
        printed = self.usage("--append")
        self.assertEqual(self.read("plan.md"), "# Plan\n\nbody\n\n" + printed)

    def test_an_earlier_table_is_replaced(self):
        self.write("plan.md", "# Plan\n\nbody\n\n## Actual usage\n\nearlier table\n")
        printed = self.usage("--append")
        self.assertEqual(self.read("plan.md"), "# Plan\n\nbody\n\n" + printed)


if __name__ == "__main__":
    unittest.main()
