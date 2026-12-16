import os
import unittest

from helpers import RunCase, add_backlog_item, defect, run_ok, run_script, write_file
import loading
import paths
import run_files as rf

sf = loading.load_script("stale-findings.py")


class FollowUpCommitCase(RunCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        self.reviewed = self.repo.git("rev-parse", "HEAD")
        self.fix = self.repo.commit("feat: send exportId back")
        self.later = self.repo.commit("feat: other work")
        self.write_merged()
        self.write_target("branch", self.repo.base, self.reviewed)
        self.follow_up = add_backlog_item(self.repo.path, "followup", "Send exportId back", "--origin", "web abc1234")

    def close_with(self, ref):
        run_ok("backlog", "set", self.repo.path, self.follow_up, "done", "--ref", ref)

    def full(self, short):
        return self.repo.git("rev-parse", short)

    def labels(self):
        return sf.followup_labels(self.repo.path)

    def delta_kinds(self):
        rows = run_ok("stale-findings", self.run_dir, "--delta", "--repo", self.repo.path).splitlines()[1:]
        return {row.split("\t")[0]: row.split("\t")[1] for row in rows if "\t" in row}


class FollowUpLabelTests(FollowUpCommitCase):
    def test_an_owed_follow_up_labels_no_commit(self):
        self.assertEqual(self.labels(), {})

    def test_the_commit_a_follow_up_was_done_in_is_labelled_with_its_id(self):
        self.close_with(self.fix)
        self.assertEqual(self.labels(), {self.full(self.fix): self.follow_up})

    def test_an_outcome_that_also_names_the_brief_still_labels_the_commit(self):
        self.close_with(f"{self.fix} (BRIEF-62)")
        self.assertEqual(self.labels(), {self.full(self.fix): self.follow_up})


class WhenTheWorkspaceNamesAMissingHubTests(FollowUpCommitCase):
    def setUp(self):
        super().setUp()
        self.close_with(self.fix)
        write_file(paths.workspace(self.repo.path), f"Hub: {self.path('gone')}\n")

    def test_the_commit_a_follow_up_was_done_in_is_still_labelled(self):
        self.assertEqual(self.labels(), {self.full(self.fix): self.follow_up})


class NarrowCoveredCase(FollowUpCommitCase):
    def write_narrow(self, directory, head):
        write_file(os.path.join(directory, "narrow.txt"), f"{head}\n{self.reviewed}\n{head}\n")

    def covered(self):
        return sf.narrow_covered(self.repo.path)


class NarrowCoveredTests(NarrowCoveredCase):
    def test_a_narrow_run_covers_the_commits_it_read(self):
        self.write_narrow(paths.run(self.repo.path, "20261110-0900-narrow"), self.fix)
        self.assertEqual(self.covered(), {self.full(self.fix)})


class WhenTheUserKeepsNotesAndLogsTests(NarrowCoveredCase):
    def setUp(self):
        super().setUp()
        for name in ("notes", "logs"):
            self.write_narrow(os.path.join(paths.clerk_dev(self.repo.path), name), self.later)

    def test_their_directories_are_not_read_as_runs(self):
        self.assertEqual(self.covered(), set())


class DeltaTests(FollowUpCommitCase):
    def setUp(self):
        super().setUp()
        self.close_with(self.fix)

    def test_marks_the_follow_ups_commit_follow_up(self):
        self.assertEqual(self.delta_kinds()[self.full(self.fix)], "follow-up")

    def test_leaves_other_commits_unreviewed(self):
        self.assertEqual(self.delta_kinds()[self.full(self.later)], "unreviewed")


class OpenCountTests(RunCase):
    def setUp(self):
        super().setUp()
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"))
        self.write_numbers({1: "fix", 2: "look"})

    def open_count(self):
        return rf.open_count(self.run_dir)

    def test_counts_every_numbered_finding_left_unmarked(self):
        self.assertEqual(self.open_count(), 2)

    def test_leaves_out_a_finding_whose_status_closes_it(self):
        self.write_status({1: ("fixed", "abc1234")})
        self.assertEqual(self.open_count(), 1)

    def test_leaves_out_a_finding_whose_instruction_closes_it(self):
        self.write_instructions({2: ("defer", "")})
        self.assertEqual(self.open_count(), 1)

    def test_leaves_out_a_finding_with_no_number(self):
        self.write_numbers({1: "fix"})
        self.assertEqual(self.open_count(), 1)

    def test_leaves_out_credits(self):
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"), defect(3, "c.py", lens="credit"))
        self.write_numbers({1: "fix", 2: "look", 3: "credit"})
        self.assertEqual(self.open_count(), 2)


class OpenFindingsTests(RunCase):
    def test_names_the_open_numbered_ids_from_the_state_it_is_given(self):
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"), defect(3, "c.py"))
        self.write_numbers({1: "fix", 2: "look"})
        self.write_status({1: ("fixed", "abc1234")})
        self.assertEqual(rf.open_findings(rf.load_findings(self.run_dir), *rf.review_state(self.run_dir)), [2])


class UnmarkedTests(RunCase):
    def setUp(self):
        super().setUp()
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"), defect(3, "c.py"))
        self.write_numbers({1: "fix", 2: "look", 3: "credit"})

    def unmarked(self):
        return rf.unmarked(self.run_dir)

    def test_lists_open_findings_with_no_choice_in_a_triage_section(self):
        self.assertEqual(self.unmarked(), [1, 2])

    def test_leaves_out_a_finding_with_a_choice(self):
        self.write_instructions({1: ("fix", "")})
        self.assertEqual(self.unmarked(), [2])

    def test_leaves_out_a_closed_finding(self):
        self.write_status({2: ("fixed", "abc1234")})
        self.assertEqual(self.unmarked(), [1])

    def test_leaves_out_a_finding_in_another_section(self):
        self.write_numbers({1: "fix", 2: "credit", 3: "credit"})
        self.assertEqual(self.unmarked(), [1])


class ReportOrderCase(RunCase):
    """Two open findings whose files changed since the review: merged id 2 is shown
    first, and merged id 1, shown second, has the id that sorts first."""

    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.reviewed = self.repo.git("rev-parse", "HEAD")
        self.repo.commit("feat: touch a", "a.py")
        self.repo.commit("feat: touch b", "b.py")
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"))
        self.write_target("branch", self.repo.base, self.reviewed)
        self.ids = self.write_number_rows([("x7qa4tn", 2, "fix"), ("9bz3e1w", 1, "fix")])

    def stale_findings(self, *args):
        return run_ok("stale-findings", self.run_dir, "--repo", self.repo.path, *args).splitlines()


class CandidatesTests(ReportOrderCase):
    def test_heads_the_first_column_finding(self):
        self.assertEqual(self.stale_findings()[0], "finding\tmerged_id\tinstruction\tfile\tcommits\tlabels")

    def test_lists_the_findings_by_their_whole_ids_in_report_order(self):
        self.assertEqual([row.split("\t")[0] for row in self.stale_findings()[1:-1]], [self.ids[2], self.ids[1]])


class OpenInTests(ReportOrderCase):
    def test_lists_the_open_in_findings_by_their_whole_ids_in_report_order(self):
        self.assertEqual([row.split("\t")[0] for row in self.stale_findings("--open-in", "a.py", "b.py")[1:]], [self.ids[2], self.ids[1]])


class RecordTests(ReportOrderCase):
    def record(self, spec):
        return run_script("stale-findings", self.run_dir, "--repo", self.repo.path, "--record", spec, "--through", "HEAD")

    def test_records_a_judgment_for_the_finding_its_typed_id_names(self):
        self.record("F-9bz3=still")
        self.assertEqual(list(sf.through_map(self.run_dir)), [1])

    def test_refuses_a_merged_id_after_a_hash_with_the_usage(self):
        self.assertEqual(self.record("#1=still"), (1, "bad --record '#1=still'; use <finding>=still, <finding>=resolved:<note>, <finding>=changed:<note>"))

    def test_refuses_text_that_names_no_finding(self):
        self.assertEqual(
            self.record("F-zzzz=still"), (1, f"F-zzzz names no finding of this run; its findings are in {os.path.realpath(self.run_dir)}/numbers.tsv")
        )


if __name__ == "__main__":
    unittest.main()
