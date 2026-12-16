import os
import unittest

from helpers import TempCase, created, init_repo, pass_id, run_script, write_file
import loading
import pass_ledger
import paths

passes = loading.load_script("passes.py")

CHECK = "pass-p3-1016; ran edge-cases; edge-cases 2"


def checked(check=CHECK):
    return {"f": {"Status": "checked", "Check": check}}


class CheckRunTests(TempCase):
    def test_label_is_the_first_part_of_check(self):
        self.assertEqual(pass_ledger.check_label(checked()), "pass-p3-1016")

    def test_label_is_empty_without_a_check(self):
        self.assertEqual(pass_ledger.check_label({"f": {}}), "")

    def test_findings_are_none_without_merged_findings(self):
        self.assertIsNone(pass_ledger.check_findings(self.path("wt"), checked()))

    def test_findings_are_none_without_a_label(self):
        self.assertIsNone(pass_ledger.check_findings(self.path("wt"), checked("")))

    def test_findings_are_the_label_and_the_open_count_once_merged(self):
        wt = self.path("wt")
        run = paths.run(wt, "pass-p3-1016")
        write_file(os.path.join(run, "merged.md"), "")
        self.assertEqual(pass_ledger.check_findings(wt, checked()), ("pass-p3-1016", 0))


class RangeRunTests(TempCase):
    def target(self, wt, label, text, finished=True):
        run = paths.run(wt, label)
        write_file(os.path.join(run, "target.txt"), text)
        write_file(os.path.join(run, "merged.md"), "")
        if finished:
            write_file(os.path.join(run, "report.md"), "")
        return os.path.join(run, "target.txt")

    def test_none_without_runs(self):
        self.assertIsNone(passes.range_run(self.path("wt"), "1a2b3c4", "5d6e7f8"))

    def test_finds_the_run_whose_target_is_the_range(self):
        wt = self.path("wt")
        self.target(wt, "other", "branch\n0000000\n5d6e7f8\n")
        self.target(wt, "pass-p3-1016", "1a2b3c4..5d6e7f8\n1a2b3c4\n5d6e7f8\n")
        self.assertEqual(passes.range_run(wt, "1a2b3c4", "5d6e7f8"), "pass-p3-1016")

    def test_matches_full_commits_against_short_ones(self):
        wt = self.path("wt")
        self.target(wt, "pass-p3-1016", "HEAD~2..HEAD\n1a2b3c4d5e6f\n5d6e7f8a9b0c\n")
        self.assertEqual(passes.range_run(wt, "1a2b3c4", "5d6e7f8"), "pass-p3-1016")

    def test_prefers_the_newest_matching_run(self):
        wt = self.path("wt")
        os.utime(self.target(wt, "b-older", "1a2b3c4..5d6e7f8\n"), (1, 1))
        self.target(wt, "a-newer", "1a2b3c4..5d6e7f8\n")
        self.assertEqual(passes.range_run(wt, "1a2b3c4", "5d6e7f8"), "a-newer")

    def test_skips_a_run_that_stopped_before_its_report(self):
        wt = self.path("wt")
        os.utime(self.target(wt, "b-finished", "1a2b3c4..5d6e7f8\n"), (1, 1))
        self.target(wt, "a-crashed", "1a2b3c4..5d6e7f8\n", finished=False)
        self.assertEqual(passes.range_run(wt, "1a2b3c4", "5d6e7f8"), "b-finished")


PASS_LOG = """# Passes

- [ ] {pass_id}. edge-cases
  - Mode: claude
  - Lenses: edge-cases
  - Status: {status}
  - Start: 1a2b3c4
  - End: {end}
  - Created: {created}
  - Started: 2026-11-30
"""


class RunCommandTests(TempCase):
    def setUp(self):
        super().setUp()
        self.wt = self.path("wt")
        init_repo(self.wt, with_origin=False)
        self.pass_id = pass_id(3)

    def log(self, status="ended", end="5d6e7f8"):
        write_file(paths.passes(self.wt), PASS_LOG.format(pass_id=self.pass_id, status=status, end=end, created=created(3)))

    def run_command(self):
        return run_script("passes", "run", self.wt, self.pass_id)

    def test_prints_the_label_of_the_run_that_reviewed_the_range(self):
        self.log()
        run = paths.run(self.wt, "pass-p3-1016")
        write_file(os.path.join(run, "target.txt"), "1a2b3c4..5d6e7f8\n")
        write_file(os.path.join(run, "report.md"), "")
        self.assertEqual(self.run_command(), (0, "pass-p3-1016"))

    def test_fails_when_no_run_reviewed_the_range(self):
        self.log()
        code, out = self.run_command()
        self.assertNotEqual(code, 0)
        self.assertIn("no run reviews 1a2b3c4..5d6e7f8", out)

    def test_fails_for_a_pass_that_has_not_ended(self):
        self.log(status="open", end="")
        code, out = self.run_command()
        self.assertNotEqual(code, 0)
        self.assertIn("end it first", out)


if __name__ == "__main__":
    unittest.main()
