import os
import shutil
import unittest

from helpers import (
    FeatureRepoCase,
    TempCase,
    build_id,
    created,
    init_repo,
    log_error,
    log_unlinked_commit,
    printed_id,
    record_id,
    ref_id,
    typed_id,
    write_feature_md,
    write_log,
    write_record,
)
import paths
import build


def block_keys(repo, entry_id):
    keys = []
    on = False
    for line in repo.log_text().splitlines():
        if line.startswith("- [") and f" {entry_id}. " in line:
            on = True
        elif on and line.startswith("  - "):
            keys.append(line[4:].split(":")[0])
        elif on:
            break
    return keys


class BuiltTests(FeatureRepoCase):
    def built(self, record, commit, *extra):
        return self.repo.build_ok("built", record, "--commit", commit, *extra)

    def test_built_on_a_decision(self):
        out = self.built(self.feature.decision, self.c1)
        entry = printed_id(out)
        self.assertEqual(out, f"{entry} built: {self.feature.decision} in {self.c1}")
        self.assertEqual(self.repo.field(entry, "Record"), self.feature.decision)
        self.assertEqual(self.repo.field(entry, "Spec"), "")
        self.assertEqual(self.repo.field(entry, "Status"), "done")
        self.assertEqual(self.repo.field(entry, "Commit"), self.c1)

    def test_built_takes_the_record_title(self):
        entry = self.repo.logged("built", self.feature.decision, "--commit", self.c1)
        self.assertIn(f"- [x] {entry}. Decision one\n", self.repo.log_text())

    def test_built_on_a_plan_step_is_titled_with_its_piece(self):
        step = ref_id(self.feature.plan, 2)
        entry = self.repo.logged("built", typed_id(step), "--commit", self.c2)
        self.assertEqual(self.repo.field(entry, "Record"), step)
        self.assertIn(f"- [x] {entry}. Piece two, the second thing\n", self.repo.log_text())

    def test_built_on_a_whole_spec_takes_a_given_title(self):
        entry = self.repo.logged("built", self.feature.brief_six, "--commit", self.c3, "--title", "Spec six whole.")
        self.assertEqual(self.repo.field(entry, "Record"), self.feature.brief_six)
        self.assertIn(f"- [x] {entry}. Spec six whole\n", self.repo.log_text())

    def test_built_writes_the_subject(self):
        first = self.repo.logged("built", self.feature.decision, "--commit", self.c1)
        second = self.repo.logged("built", self.feature.brief_six, "--commit", self.c3)
        self.assertEqual(self.repo.field(first, "Subject"), "feat: decision one")
        self.assertEqual(self.repo.field(second, "Subject"), "feat: spec six")

    def test_record_and_subject_sit_in_field_order(self):
        entry = self.repo.logged("built", self.feature.decision, "--commit", self.c1)
        self.assertEqual(
            block_keys(self.repo, entry),
            ["Record", "Status", "Commit", "Subject", "Created", "Started"],
        )

    def test_one_entry_per_commit_for_a_record(self):
        self.built(self.feature.decision, self.c1)
        out = self.built(self.feature.decision, self.c2)
        self.assertEqual(out, f"{printed_id(out)} built: {self.feature.decision} in {self.c2}")

    def test_done_writes_the_subject(self):
        entry = self.repo.logged("add", "Five piece", "--spec", self.feature.brief_five, "--reqs", "1")
        self.repo.build_ok("done", entry, "--commit", self.c4)
        self.assertEqual(self.repo.field(entry, "Subject"), "feat: spec five piece")
        self.assertEqual(self.repo.field(entry, "Commit"), self.c4)

    def test_done_with_covered_records_each_requirement_status(self):
        entry = self.repo.logged("add", "Five piece", "--spec", self.feature.brief_five, "--reqs", "1,2")
        self.repo.build_ok("done", entry, "--commit", self.c4, "--covered", "1:done,2:partial: no retry yet")
        self.assertEqual(self.repo.field(entry, "Requirements"), "1 done, 2 partial (no retry yet)")

    def test_done_with_an_unreadable_covered_spec_is_refused_and_leaves_the_entry_open(self):
        entry = self.repo.logged("add", "Five piece", "--spec", self.feature.brief_five, "--reqs", "1")
        code, out = self.repo.build("done", entry, "--commit", self.c4, "--covered", "1:finished")
        self.assertEqual(code, 1)
        self.assertIn("cannot read '1:finished' in --covered", out)
        self.assertNotEqual(self.repo.field(entry, "Status"), "done")

    def test_a_whole_spec_is_one_entry_per_commit(self):
        self.built(self.feature.brief_six, self.c3)
        second = self.repo.logged("built", self.feature.brief_six, "--commit", self.c4)
        self.assertIn(f"{self.feature.brief_six} Spec six: 2 of 2", self.repo.build_ok("progress"))
        self.assertEqual(self.repo.field(second, "Record"), self.feature.brief_six)


class BuiltRefusalTests(FeatureRepoCase):
    def refuses(self, want, *args):
        code, out = self.repo.build("built", *args)
        self.assertNotEqual(code, 0, out)
        self.assertIn(want, out)
        self.assertFalse(os.path.exists(paths.build_log(self.repo.path)))

    def test_a_record_not_in_the_hub(self):
        missing = record_id("decision", 99)
        self.refuses(f"{missing} is not a record in the hub", missing, "--commit", self.c1)

    def test_an_inactive_record_names_its_successor(self):
        self.refuses(f"{self.feature.old_decision} is superseded by {self.feature.new_decision}", self.feature.old_decision, "--commit", self.c1)

    def test_a_step_of_an_inactive_plan(self):
        self.refuses(f"plan {self.feature.old_plan} is superseded (by {self.feature.plan})", ref_id(self.feature.old_plan, 1), "--commit", self.c1)

    def test_a_missing_plan_step(self):
        self.refuses(f"plan {self.feature.plan} has no step 9", ref_id(self.feature.plan, 9), "--commit", self.c1)

    def test_a_plan_whose_steps_sit_under_a_heading_names_the_cause(self):
        headed = write_record(self.repo.path, 9, "plan", "Headed plan", body="## Steps\n\n1. Piece one. Done: when it is.")
        self.refuses(f"plan {headed} has numbered steps under a '## ' heading", ref_id(headed, 1), "--commit", self.c1)

    def test_a_step_of_a_record_that_is_not_a_plan(self):
        self.refuses(f"{self.feature.brief_five} is not a plan record", ref_id(self.feature.brief_five, 1), "--commit", self.c1)

    def test_a_type_that_is_not_decision_plan_or_spec(self):
        self.refuses(f"{self.feature.brainstorm} names no id of this feature", self.feature.brainstorm, "--commit", self.c1)

    def test_a_commit_that_does_not_exist(self):
        self.refuses("is not a commit here", self.feature.new_decision, "--commit", "deadbeef")

    def test_a_bare_plan_points_at_its_steps(self):
        self.refuses(f"{self.feature.plan} is a plan; log its steps instead, such as {ref_id(self.feature.plan, 1)}", self.feature.plan, "--commit", "HEAD")

    def test_a_second_entry_for_the_same_record_and_commit(self):
        entry = printed_id(self.repo.build_ok("built", self.feature.decision, "--commit", self.c1))
        before = self.repo.log_text()
        code, out = self.repo.build("built", self.feature.decision, "--commit", self.c1)
        self.assertNotEqual(code, 0)
        self.assertIn(f"{entry} already logs {self.feature.decision} as built in {self.c1}", out)
        self.assertEqual(self.repo.log_text(), before)

    def test_a_whole_brief_that_already_has_handoffs(self):
        entry = self.repo.logged("add", "Five piece", "--spec", self.feature.brief_five, "--reqs", "1")
        self.repo.build_ok("done", entry, "--commit", self.c4)
        code, out = self.repo.build("built", self.feature.brief_five, "--commit", self.c4)
        self.assertNotEqual(code, 0)
        self.assertIn(
            f"{self.feature.brief_five} already has handoffs in the build log ({entry}); log its remaining requirements as handoffs instead",
            out,
        )
        self.assertNotIn("Record:", self.repo.log_text())

    def test_a_whole_plan_is_never_logged(self):
        code, out = self.repo.build("built", self.feature.plan, "--commit", self.c1)
        self.assertNotEqual(code, 0, out)
        self.assertFalse(os.path.exists(paths.build_log(self.repo.path)))

    def test_a_commit_is_required(self):
        code, out = self.repo.build("built", self.feature.decision)
        self.assertNotEqual(code, 0, out)


def add_following(repo, feature, *decisions):
    return repo.logged("add", "Five piece", "--brief", feature.brief_five, "--reqs", "1", "--decisions", ",".join(decisions))


class HandoffDecisionsTests(FeatureRepoCase):
    def test_add_stores_the_decisions_as_full_ids(self):
        entry = add_following(self.repo, self.feature, typed_id(self.feature.decision), typed_id(self.feature.new_decision))
        self.assertEqual(self.repo.field(entry, "Decisions"), f"{self.feature.decision}, {self.feature.new_decision}")

    def test_add_refuses_an_unknown_decision(self):
        missing = record_id("decision", 99)
        code, out = self.repo.build("add", "Five piece", "--brief", self.feature.brief_five, "--reqs", "1", "--decisions", missing)
        self.assertIn(f"{missing} not found", out)
        self.assertFalse(os.path.exists(paths.build_log(self.repo.path)))

    def test_add_refuses_a_superseded_decision_and_names_its_successor(self):
        code, out = self.repo.build("add", "Five piece", "--brief", self.feature.brief_five, "--reqs", "1", "--decisions", self.feature.old_decision)
        self.assertNotEqual(code, 0)
        self.assertIn(f"{self.feature.old_decision} is superseded by {self.feature.new_decision}", out)
        self.assertFalse(os.path.exists(paths.build_log(self.repo.path)))

    def test_resend_refuses_a_superseded_decision_and_writes_nothing(self):
        entry = add_following(self.repo, self.feature, self.feature.decision)
        before = self.repo.log_text()
        code, out = self.repo.build("resend", entry, "--decisions", self.feature.old_decision)
        self.assertNotEqual(code, 0)
        self.assertIn(f"{self.feature.old_decision} is superseded by {self.feature.new_decision}", out)
        self.assertEqual(self.repo.log_text(), before)

    def test_resend_replaces_the_decisions(self):
        entry = add_following(self.repo, self.feature, self.feature.decision)
        self.repo.build_ok("resend", entry, "--decisions", f"{self.feature.new_decision},{self.feature.decision}")
        self.assertEqual(self.repo.field(entry, "Decisions"), f"{self.feature.new_decision}, {self.feature.decision}")

    def test_list_shows_the_decisions_a_handoff_follows(self):
        entry = add_following(self.repo, self.feature, self.feature.decision)
        lines = self.repo.build_ok("list").splitlines()
        self.assertIn(f"{entry} Five piece  [{self.feature.brief_five}: 1; handed-off; sonnet medium; follows {self.feature.decision}]", lines)


class DecisionLookupTests(FeatureRepoCase):
    def build_template(self):
        super().build_template()
        write_record(self.repo.path, 2, "decision", "Old decision", body="## Decision\n\nOld.")
        self.handed_off = add_following(self.repo, self.feature, self.feature.old_decision)
        self.stopped = add_following(self.repo, self.feature, self.feature.decision, self.feature.old_decision)
        self.repo.build_ok("stop", self.stopped, "--question", "Which store?")
        done = add_following(self.repo, self.feature, self.feature.old_decision)
        self.repo.build_ok("done", done, "--commit", self.c4)
        abandoned = add_following(self.repo, self.feature, self.feature.old_decision)
        self.repo.build_ok("abandon", abandoned)
        add_following(self.repo, self.feature, self.feature.decision)
        self.unlogged = self.repo.logged("add", "Six piece", "--brief", self.feature.brief_five, "--reqs", "1")
        write_record(self.repo.path, 2, "decision", "Old decision", "superseded", f"superseded_by: {self.feature.new_decision}\n", "## Decision\n\nOld.")

    def test_finds_the_open_handoffs_citing_a_decision_by_its_short_id(self):
        out = self.repo.build_ok("list", "--open", "--decision", typed_id(self.feature.old_decision))
        self.assertEqual([printed_id(line) for line in out.splitlines()], [self.handed_off, self.stopped, self.unlogged])

    def test_marks_an_open_handoff_that_logged_no_decisions(self):
        out = self.repo.build_ok("list", "--open", "--decision", typed_id(self.feature.old_decision))
        self.assertIn("; decisions not logged]", out.splitlines()[-1])


class LoggedSampleCase(FeatureRepoCase):
    def build_template(self):
        super().build_template()
        self.step = ref_id(self.feature.plan, 2)
        self.decision_entry = self.repo.logged("built", self.feature.decision, "--commit", self.c1)
        self.step_entry = self.repo.logged("built", self.step, "--commit", self.c2)
        self.brief_entry = self.repo.logged("built", self.feature.brief_six, "--commit", self.c3, "--title", "Spec six whole.")
        self.later_decision_entry = self.repo.logged("built", self.feature.decision, "--commit", self.c2)
        self.piece_entry = self.repo.logged("add", "Five piece", "--spec", self.feature.brief_five, "--reqs", "1")
        self.repo.build_ok("done", self.piece_entry, "--commit", self.c4)
        self.all = [self.decision_entry, self.step_entry, self.brief_entry, self.later_decision_entry, self.piece_entry]


class ReaderTests(LoggedSampleCase):
    def test_a_whole_spec_entry_counts_every_requirement(self):
        self.assertIn(f"{self.feature.brief_six} Spec six: 2 of 2 requirements done", self.repo.build_ok("progress"))

    def test_decision_and_step_entries_appear_under_no_spec(self):
        out = self.repo.build_ok("progress")
        self.assertNotRegex(out, rf"(?m)^({self.feature.decision}|{self.feature.plan})")
        self.assertIn(f"{self.feature.brief_five} Spec five: 1 of 2", out)

    def test_checklist_attributes_a_whole_spec_to_its_entry(self):
        out = self.repo.build_ok("checklist", "--spec", self.feature.brief_six)
        self.assertEqual(sum(l.startswith("- [x] ") and l.endswith(f" ({self.brief_entry})") for l in out.splitlines()), 2)

    def test_list_prints_a_record_entry_with_its_record(self):
        lines = self.repo.build_ok("list").splitlines()
        self.assertIn(f"{self.decision_entry} Decision one  [{self.feature.decision}; done; {self.c1}]", lines)
        self.assertIn(f"{self.step_entry} Piece two, the second thing  [{self.step}; done; {self.c2}]", lines)

    def test_list_prints_a_spec_piece_as_before(self):
        lines = self.repo.build_ok("list").splitlines()
        self.assertIn(f"{self.piece_entry} Five piece  [{self.feature.brief_five}: 1 done; done; sonnet medium; {self.c4}]", lines)

    def test_records_prints_one_line_per_record_entry(self):
        expected = "\n".join(
            [
                f"{self.feature.decision} built in {self.c1} ({self.decision_entry})",
                f"{self.feature.decision} built in {self.c2} ({self.later_decision_entry})",
                f"{self.step} built in {self.c2} ({self.step_entry})",
                f"{self.feature.brief_six} built in {self.c3} ({self.brief_entry})",
            ]
        )
        self.assertEqual(self.repo.build_ok("records"), expected)


class RelinkTests(LoggedSampleCase):
    def test_nothing_is_re_pointed_before_a_rebase(self):
        self.assertEqual(self.repo.state(), ([], []))

    def test_the_log_re_finds_rebased_commits_by_subject(self):
        self.repo.main_moves()
        self.assertEqual(self.repo.state(), (self.all, []))

    def test_a_reader_does_not_write(self):
        self.repo.main_moves()
        before = self.repo.log_text()
        self.repo.state()
        self.repo.build_ok("list")
        self.assertEqual(self.repo.log_text(), before)

    def test_list_shows_the_re_found_hash(self):
        self.repo.main_moves()
        lines = self.repo.build_ok("list").splitlines()
        self.assertIn(f"{self.decision_entry} Decision one  [{self.feature.decision}; done; {self.repo.find('feat: decision one')}]", lines)

    def test_an_entry_on_a_moved_commit_is_re_pointed_by_its_own_subject(self):
        self.repo.main_moves()
        out = self.repo.build_ok("list")
        self.assertRegex(out, rf"{self.later_decision_entry} .*\[{self.feature.decision}; done; {self.repo.find('feat: plan step two')}\]")

    def test_relink_persists_the_re_found_hashes(self):
        self.repo.main_moves()
        out = self.repo.build_ok("relink")
        self.assertEqual(self.repo.field(self.decision_entry, "Commit"), self.repo.find("feat: decision one"))
        self.assertEqual(self.repo.field(self.brief_entry, "Commit"), self.repo.find("feat: spec six"))
        self.assertIn("re-pointed: " + ", ".join(self.all), out)
        self.assertEqual(self.repo.state(), ([], []))

    def test_progress_is_unchanged_by_the_re_find(self):
        self.repo.main_moves()
        self.assertIn(f"{self.feature.brief_six} Spec six: 2 of 2 requirements done", self.repo.build_ok("progress"))

    def test_a_writer_persists_re_found_hashes(self):
        self.repo.main_moves()
        self.repo.build_ok("add", "Five two", "--spec", self.feature.brief_five, "--reqs", "2")
        self.assertEqual(self.repo.field(self.decision_entry, "Commit"), self.repo.find("feat: decision one"))
        self.assertEqual(self.repo.state(), ([], []))

    def test_a_reworded_subject_is_unlinked_and_keeps_its_commit(self):
        self.repo.commit("feat: new decision")
        entry = self.repo.logged("built", self.feature.new_decision, "--commit", "HEAD")
        old = self.repo.field(entry, "Commit")
        self.repo.git("commit", "-q", "--amend", "-m", "feat: reworded")
        self.assertEqual(self.repo.state(), ([], [entry]))
        self.assertEqual(log_unlinked_commit(self.repo.path, entry), old)
        out = self.repo.build_ok("relink")
        self.assertIn(f'unlinked: {entry} {old} "feat: new decision"', out)

    def test_relink_by_hand_re_points_and_refreshes_the_subject(self):
        self.repo.commit("feat: new decision")
        entry = self.repo.logged("built", self.feature.new_decision, "--commit", "HEAD")
        self.repo.git("commit", "-q", "--amend", "-m", "feat: reworded")
        self.repo.build_ok("relink", entry, "--commit", "HEAD")
        self.assertEqual(self.repo.field(entry, "Commit"), self.repo.head())
        self.assertEqual(self.repo.field(entry, "Subject"), "feat: reworded")
        self.assertEqual(self.repo.state(), ([], []))

    def test_relink_by_hand_needs_both_an_entry_and_a_commit(self):
        self.assertRefusesRelink("give both an entry and --commit", self.decision_entry)

    def test_relink_by_hand_refuses_an_open_handoff(self):
        entry = self.repo.logged("add", "Open handoff", "--brief", self.feature.brief_five, "--reqs", "2")
        self.assertRefusesRelink(f"{entry} is handed-off, not done", entry, "--commit", "HEAD")

    def test_relink_by_hand_refuses_an_unknown_entry(self):
        code, out = self.repo.build("relink", build_id(99), "--commit", "HEAD")
        self.assertNotEqual(code, 0, out)

    def test_relink_by_hand_refuses_a_commit_that_does_not_exist(self):
        code, out = self.repo.build("relink", self.decision_entry, "--commit", "deadbeef")
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.repo.field(self.decision_entry, "Commit"), self.c1)

    def assertRefusesRelink(self, want, *args):
        code, out = self.repo.build("relink", *args)
        self.assertNotEqual(code, 0, out)
        self.assertIn(want, out)

    def test_several_matching_subjects_leave_the_entry_unlinked(self):
        self.repo.commit("feat: same subject")
        second = self.repo.commit("feat: same subject")
        entry = self.repo.logged("built", self.feature.decision, "--commit", second)
        with open(os.path.join(self.repo.path, "file.txt"), "a") as f:
            f.write("more\n")
        self.repo.git("add", "file.txt")
        self.repo.git("commit", "-q", "--amend", "--no-edit")
        self.assertEqual(self.repo.state(), ([], [entry]))
        self.repo.build_ok("relink", entry, "--commit", "HEAD")
        self.assertEqual(self.repo.state(), ([], []))

    def test_an_entry_on_an_ancestor_of_the_base_is_never_touched(self):
        self.repo.commit("base")
        entry = self.repo.logged("built", self.feature.new_decision, "--commit", self.base)
        self.assertEqual(self.repo.state(), ([], []))
        self.assertEqual(self.repo.field(entry, "Commit"), self.base)

    def test_a_moved_entry_with_no_subject_is_unlinked(self):
        entry = self.repo.logged("built", self.feature.new_decision, "--commit", self.c4)
        text = self.repo.log_text()
        marker = f"- [x] {entry}."
        head, tail = text.split(marker)
        tail = "\n".join(l for l in tail.split("\n") if not l.startswith("  - Subject: "))
        write_log(self.repo.path, head + marker + tail)
        self.repo.main_moves()
        self.assertEqual(self.repo.state(), (self.all, [entry]))
        self.assertEqual(self.repo.field(entry, "Subject"), "")

    def test_a_squash_merged_branch_is_not_re_pointed(self):
        self.repo.main_moves()
        self.repo.build_ok("relink")
        self.repo.squash_merge()
        self.assertEqual(self.repo.state(), ([], []))
        before = self.repo.log_text()
        self.assertEqual(self.repo.build_ok("relink"), "nothing to re-point")
        self.assertEqual(self.repo.log_text(), before)

    def test_a_merged_branch_reset_onto_main_is_not_re_pointed(self):
        self.repo.main_moves()
        self.repo.build_ok("relink")
        kept = self.repo.field(self.decision_entry, "Commit")
        self.repo.squash_merge()
        self.repo.reset_to_origin()
        self.assertEqual(self.repo.state(), ([], []))
        self.assertEqual(self.repo.field(self.decision_entry, "Commit"), kept)

    def test_an_old_entry_with_no_subject_still_reads(self):
        old = init_repo(self.path("old"))
        self.write_records(old.path)
        entry = build_id(1)
        write_log(
            old.path,
            f"- [x] {entry}. Old\n  - Spec: {self.feature.brief_five}\n  - Requirements: 1 done\n  - Status: done\n"
            f"  - Commit: abc1234\n  - Created: {created(1)}\n  - Started: 2026-10-21\n",
        )
        self.assertEqual(old.build_ok("list"), f"{entry} Old  [{self.feature.brief_five}: 1 done; done; None; abc1234]")


class EdgeTests(FeatureRepoCase):
    def build_template(self):
        self.repo = self.registered_repo("edge")
        self.base = self.repo.base
        self.repo.git("checkout", "-q", "-b", "other")
        self.other = self.repo.commit("feat: on another branch")
        self.repo.git("checkout", "-q", "main")
        self.repo.git("checkout", "-q", "-b", "feat")
        self.own = self.repo.commit("feat: on this branch")
        self.feature = self.write_records(self.repo.path)

    def test_a_commit_on_the_branch_is_logged_with_no_note(self):
        out = self.repo.build_ok("built", self.feature.decision, "--commit", self.own)
        self.assertEqual(out, f"{printed_id(out)} built: {self.feature.decision} in {self.own}")

    def test_a_commit_on_main_is_noted_and_still_logged(self):
        out = self.repo.build_ok("built", self.feature.decision, "--commit", self.base)
        self.assertIn(
            f"note: {self.base} is not on this branch: it is on the main branch, older than this branch's base; logged anyway",
            out,
        )
        self.assertEqual(self.repo.field(printed_id(out), "Commit"), self.base)
        self.assertEqual(self.repo.state(), ([], []))

    def test_a_commit_head_does_not_reach_is_noted_and_unlinked(self):
        out = self.repo.build_ok("built", self.feature.decision, "--commit", self.other)
        entry = printed_id(out)
        self.assertIn(f"note: {self.other} is not on this branch: HEAD does not reach it", out)
        self.assertEqual(self.repo.field(entry, "Commit"), self.other)
        self.assertEqual(self.repo.state(), ([], [entry]))
        self.repo.build_ok("relink", entry, "--commit", self.own)
        self.assertEqual(self.repo.state(), ([], []))

    def test_an_odd_subject_is_stored_whole_on_one_line(self):
        sha = self.odd_commit()
        entry = self.repo.logged("built", self.feature.new_decision, "--commit", sha)
        self.assertEqual(self.repo.field(entry, "Subject"), self.stored_subject)
        self.assertEqual(self.repo.state(), ([], []))

    def test_an_odd_subject_is_re_found_exactly_after_a_rebase(self):
        sha = self.odd_commit()
        entry = self.repo.logged("built", self.feature.new_decision, "--commit", sha)
        self.repo.main_moves("main moves")
        self.assertEqual(self.repo.state(), ([entry], []))
        self.repo.build_ok("relink")
        self.assertEqual(self.repo.field(entry, "Commit"), self.repo.head())

    def odd_commit(self):
        subject = "  feat: lead\ttab   sep \x1c fs"
        self.stored_subject = subject.strip()
        with open(os.path.join(self.repo.path, "file.txt"), "a") as f:
            f.write("odd\n")
        self.repo.git("add", "file.txt")
        self.repo.git("commit", "-qm", subject)
        return self.repo.head()

    def add_legacy_entries(self):
        self.legacy_piece, self.legacy_record = build_id(1), build_id(2)
        write_log(
            self.repo.path,
            f"\n- [x] {self.legacy_piece}. Legacy piece\n  - Spec: {self.feature.brief_five}\n  - Requirements: 1 done\n  - Status: done\n"
            f"  - Commit: 1234567\n  - Created: {created(1)}\n  - Started: 2026-10-01\n\n"
            f"- [x] {self.legacy_record}. Legacy record\n  - Record: {self.feature.decision}\n  - Status: done\n  - Created: {created(2)}\n  - Started: 2026-10-01\n",
        )

    def test_a_legacy_entry_with_no_subject_and_a_missing_commit_is_unlinked(self):
        self.add_legacy_entries()
        self.assertEqual(self.repo.state(), ([], [self.legacy_piece]))

    def test_relink_gives_the_reason_it_cannot_follow_a_legacy_entry(self):
        self.add_legacy_entries()
        code, out = self.repo.build("relink")
        self.assertEqual(out, f"unlinked: {self.legacy_piece} 1234567 no subject to re-find it by")

    def test_records_reads_an_entry_with_no_commit(self):
        self.add_legacy_entries()
        code, out = self.repo.build("records")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.feature.decision} built in no commit logged ({self.legacy_record})", out)

    def test_list_reads_the_legacy_entries(self):
        self.add_legacy_entries()
        code, out = self.repo.build("list")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.legacy_piece} Legacy piece  [{self.feature.brief_five}: 1 done; done; None; 1234567]", out)
        self.assertIn(f"{self.legacy_record} Legacy record  [{self.feature.decision}; done]", out)

    def test_outside_a_git_repository_the_read_stops_with_git_reason(self):
        self.add_legacy_entries()
        bare = self.path("norepo")
        os.makedirs(paths.ledger(bare))
        shutil.copy(
            paths.build_log(self.repo.path),
            paths.build_log(bare),
        )
        self.assertIn(f"git rev-parse --git-dir failed in {bare}: fatal: not a git repository", log_error(bare))

    def test_a_corrupt_object_in_the_range_stops_the_read_on_one_line(self):
        self.repo.commit("feat: second")
        self.repo.build_ok("built", self.feature.decision, "--commit", "HEAD")
        middle = self.repo.git("rev-parse", "HEAD~1")
        os.remove(os.path.join(self.repo.path, ".git", "objects", middle[:2], middle[2:]))
        message = self.repo.error()
        self.assertIn(f"failed in {self.repo.path}: ", message)
        self.assertIn(middle, message)
        self.assertEqual(len(message.splitlines()), 1)


class NoteWordingTests(TempCase):
    def test_with_no_remote_an_unreachable_commit_is_not_promised_a_warning(self):
        repo = self.registered_repo("nomain", with_origin=False)
        repo.git("checkout", "-q", "-b", "side")
        side = repo.commit("side")
        repo.git("checkout", "-q", "main")
        decision = self.write_hub(repo)
        out = repo.build_ok("built", decision, "--commit", side)
        self.assertIn("HEAD does not reach it, and nothing will flag that later", out)
        self.assertNotIn("status lists", out)

    def test_a_merge_commit_on_the_branch_is_not_called_a_main_commit(self):
        repo = self.registered_repo("merge")
        base = repo.base
        decision = self.write_hub(repo)
        repo.git("checkout", "-q", "-b", "feat")
        repo.commit("feat work")
        repo.git("checkout", "-q", "-b", "sub", base)
        repo.commit("sub work", "sub.txt")
        repo.git("checkout", "-q", "feat")
        repo.git("merge", "-q", "--no-ff", "sub", "-m", "merge sub")
        out = repo.build_ok("built", decision, "--commit", repo.head())
        self.assertIn("it is a merge commit", out)
        self.assertNotIn("main branch", out)

    def write_hub(self, repo):
        write_feature_md(repo.path)
        return write_record(repo.path, 1, "decision", "Decision one", body="## Decision\n\nOne.")


class SpecProgressDoneTests(unittest.TestCase):
    def test_done_is_the_requirements_whose_state_is_done(self):
        state = {1: ("done", "", build_id(1)), 2: ("partial", "", build_id(2)), 3: ("done", "", build_id(3))}
        row = build.SpecProgress(record_id("brief", 1), {}, {1: "a", 2: "b", 3: "c"}, state, [], {})
        self.assertEqual(row.done, {1, 3})


def spec_row(state=None, handoffs=(), record=None):
    return build.SpecProgress(record_id("brief", 1), record, {1: "a", 2: "b", 3: "c"}, state or {}, list(handoffs), {})


def handoff(status, reqs):
    return {"id": build_id(9), "f": {"Status": status, "Requirements": reqs}}


class SpecProgressTests(unittest.TestCase):
    def test_title_is_the_briefs_title(self):
        self.assertEqual(spec_row(record={"title": "The brief"}).title, "The brief")

    def test_title_says_when_the_brief_is_not_in_the_hub(self):
        self.assertEqual(spec_row().title, "(not found in the hub)")

    def test_partial_lists_the_partial_requirements_in_order(self):
        row = spec_row({3: ("partial", "", build_id(3)), 1: ("partial", "", build_id(1)), 2: ("done", "", build_id(2))})
        self.assertEqual(row.partial, [1, 3])

    def test_busy_maps_each_requirement_to_its_open_handoff(self):
        stopped = handoff("stopped", "2")
        self.assertEqual(spec_row(handoffs=[stopped, handoff("done", "3")]).busy, {2: stopped})

    def test_not_started_leaves_out_done_and_busy_requirements(self):
        row = spec_row({1: ("done", "", build_id(1))}, [handoff("handed-off", "2")])
        self.assertEqual(row.not_started, [3])


class TotalsTests(unittest.TestCase):
    def test_counts_a_brief_two_logs_report_once(self):
        rows = [spec_row({1: ("done", "", build_id(1))}), spec_row({2: ("done", "", build_id(2))})]
        self.assertEqual(build.totals(rows), (2, 3))


if __name__ == "__main__":
    unittest.main()
