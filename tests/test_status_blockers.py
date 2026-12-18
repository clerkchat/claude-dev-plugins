import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

from helpers import (
    RunCase,
    StartsFromTemplate,
    add_backlog_item,
    branch_notes,
    check_file,
    check_id,
    created,
    defect,
    drop_backlog_title,
    ids,
    init_repo,
    ledger_entry,
    orphan_idea,
    pass_id,
    run_ok,
    short_id,
    typed_id,
    write_backlog_item,
    write_feature_md,
    write_file,
    write_finding_rows,
    write_record,
    write_workspace,
)
import config
import gh_api
import gitutil
import loading
import markdown_text
import paths
import run_files
import status

link = loading.load_script("link-latest.py")

AREA_NEEDS_TEXT = "--area needs the name of an area or the id of a record"

CHECK = """# Design check: {brief} Spec five

Checked 2026-10-21: {brief}.

- [ ] Q-1. Which store holds it?
  - Weight: settle-first
- [ ] Q-2. What is the name?
  - Weight: minor
"""

FINDING = "- id: {n}\n  lens: tests\n  severity: minor\n  file: a.py\n  line: 1\n  title: Finding {n}\n"


class BlockersCase(StartsFromTemplate, RunCase):
    def build_template(self):
        self.repo = self.registered_repo("work", "api")
        self.repo.git("checkout", "-q", "-b", "feat")
        self.run_dir = paths.latest(self.repo.path)
        write_feature_md(self.repo.path)
        self.brief = write_record(self.repo.path, 5, "brief", "Spec five", body="## Requirements\n\n1. One.\n\n## Baseline\n\nClean.")

    def blockers(self):
        code, out = self.repo.status("--focus", "blockers")
        self.assertEqual(code, 0, out)
        return out

    def setup_gaps(self):
        code, out = self.repo.status("--setup")
        self.assertEqual(code, 0, out)
        return out

    def short(self, canonical):
        return short_id(self.repo.path, canonical)

    def write_check(self, brief=None):
        brief = brief or self.brief
        checks = paths.checks_dir(self.repo.path)
        os.makedirs(checks, exist_ok=True)
        self.design_check = check_id(brief, 1)
        with open(os.path.join(checks, check_file(self.design_check)), "w") as f:
            f.write(CHECK.format(brief=brief))

    def id_list(self, *mids, indent="  "):
        return "\n".join(f"{indent}- {self.finding_of(mid)}" for mid in self.in_report_order(*mids))

    def write_run(self, sections, instructions=(), statuses=()):
        self.write_merged(*(FINDING.format(n=n) for n in sections))
        self.write_target("branch", self.repo.git("rev-parse", "main"), self.repo.git("rev-parse", "HEAD"))
        self.write_numbers(sections)
        self.write_instructions({n: (c, "") for n, c in instructions})
        self.write_status({n: (s, "abc") for n, s in statuses})


class BlockersTests(BlockersCase):
    def test_nothing_blocking(self):
        out = self.blockers()
        self.assertIn("## What blocks", out)
        self.assertIn("Nothing blocking.", out)
        self.assertNotIn("**Next:**", out)

    def test_a_stopped_handoff_appears_with_its_question(self):
        entry = self.repo.logged("add", "Five piece", "--spec", self.brief, "--reqs", "1")
        self.repo.build_ok("stop", entry, "--question", "Which store holds it?")
        out = self.blockers()
        self.assertIn("**Handoffs stopped on a question:**", out)
        self.assertIn(self.short(entry), out)
        self.assertIn("Which store holds it?", out)
        self.assertNotIn("Nothing blocking.", out)
        self.assertIn("1. Answer the question of the stopped handoff", out)

    def test_a_settle_first_question_appears_and_another_does_not(self):
        self.write_check()
        out = self.blockers()
        self.assertIn("**Settle-first design questions:**", out)
        check, brief = self.short(self.design_check), self.short(self.brief)
        self.assertIn(f"- {check} (design check of {brief}):\n  - {check}.Q-1: Which store holds it?", out)
        self.assertNotIn(f"{brief} (brief", out)
        self.assertNotIn("Q-2", out)
        self.assertIn("walk the design questions", out)

    def test_an_open_follow_up_appears_and_status_seen_is_not_written(self):
        add_backlog_item(self.repo.path, "followup", "Send exportId back", "--origin", "api abc1234")
        out = self.blockers()
        self.assertIn("**Follow-ups owed here:**", out)
        self.assertIn("Send exportId back", out)
        self.assertIn("go through the follow-ups", out)
        self.assertFalse(os.path.exists(paths.seen_backlog(self.repo.path)))

    def test_a_fix_section_finding_appears_whatever_its_mark_and_a_closed_one_does_not(self):
        self.write_run(
            {1: "fix", 2: "fix", 3: "fix", 4: "look"},
            instructions=[(2, "fix"), (3, "ignore")],
        )
        out = self.blockers()
        self.assertIn(f"**Findings to fix before merging:** 2\n{self.id_list(1, 2, indent='')}\n", out)
        self.assertIn("work the queue", out)

    def test_findings_to_fix_follow_report_order_not_merged_or_id_order(self):
        self.write_run({1: "fix", 2: "fix", 3: "fix"})
        self.write_number_rows([(2, 3, "fix"), (3, 1, "fix"), (1, 2, "fix")])
        out = self.blockers()
        in_report_order = "".join(f"- {self.finding_of(mid)}\n" for mid in (3, 1, 2))
        self.assertIn(f"**Findings to fix before merging:** 3\n{in_report_order}", out)

    def test_a_fixed_finding_does_not_appear(self):
        self.write_run({1: "fix"}, statuses=[(1, "fixed")])
        self.assertIn("Nothing blocking.", self.blockers())

    def test_other_sections_do_not_block(self):
        self.write_run({1: "look", 2: "debt"})
        self.assertIn("Nothing blocking.", self.blockers())


class WhenAnotherRunsNumbersTsvCannotBeReadTests(BlockersCase):
    def write_other_run(self, text):
        write_file(os.path.join(paths.runs_dir(self.repo.path), "20260101-0000", "numbers.tsv"), text)

    def test_status_prints_beside_an_old_form_numbers_tsv(self):
        self.write_other_run("number\tmerged_id\tsection\n12\t7\tfix\n")
        self.assertIn("Nothing blocking.", self.blockers())

    def test_status_prints_beside_a_run_without_one(self):
        os.makedirs(os.path.join(paths.runs_dir(self.repo.path), "20260101-0000"))
        self.assertIn("Nothing blocking.", self.blockers())

    def test_status_prints_beside_a_numbers_tsv_that_is_not_text(self):
        self.write_other_run("")
        with open(os.path.join(paths.runs_dir(self.repo.path), "20260101-0000", "numbers.tsv"), "wb") as f:
            f.write(b"\xff\xfe")
        self.assertIn("Nothing blocking.", self.blockers())


class WhenAFindingIdPrintedByStatusIsTypedBackTests(BlockersCase):
    def setUp(self):
        super().setUp()
        self.run_dir = os.path.join(paths.runs_dir(self.repo.path), "20261202-0900")
        rows = {1: ids.worktree_id("api", "feat", ids.F, "k3f9xa2"), 2: ids.worktree_id("api", "feat", ids.F, "9bz3e1w")}
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"))
        self.confirm(*rows)
        self.write_target("branch", self.repo.git("rev-parse", "main"), self.repo.git("rev-parse", "HEAD"))
        write_finding_rows(self.run_dir, ((finding, mid, "fix") for mid, finding in rows.items()))
        link.link_latest(self.repo.path, self.run_dir)
        self.printed = re.findall(r"F-[0-9a-z]+", self.blockers())

    def test_status_prints_each_finding_by_a_short_id(self):
        self.assertEqual(self.printed, ["F-k3f9", "F-9bz3"])

    def test_render_report_sets_the_status_of_the_finding_it_names(self):
        run_ok("render-report", self.run_dir, "--target", "t", "--repo", self.repo.path, "--set", f"{self.printed[1]}=fixed:abc1234")
        self.assertEqual({mid: row["status"] for mid, row in run_files.read_status(self.run_dir).items()}, {2: "fixed"})

    def test_stale_findings_records_the_judgment_of_the_finding_it_names(self):
        run_ok("stale-findings", self.run_dir, "--repo", self.repo.path, "--record", f"{self.printed[1]}=still", "--through", "HEAD")
        recorded = run_files.read_keyed(os.path.join(self.run_dir, "stale.tsv"), ("through", "verdict", "note", "date"))
        self.assertEqual({mid: row["verdict"] for mid, row in recorded.items()}, {2: "still"})


class ShortIdCase(BlockersCase):
    def setUp(self):
        super().setUp()
        self.write_check(write_record(self.repo.path, "4tn8v2c", "brief", "Spec four", at=10))


class ShortIdTests(ShortIdCase):
    def test_an_id_prints_with_the_shortest_number_its_kind_holds_once(self):
        self.assertIn("- BRIEF-4tn8.CHECK-1 (design check of BRIEF-4tn8):\n  - BRIEF-4tn8.CHECK-1.Q-1: Which store holds it?", self.blockers())


class WhenAnotherBriefStartsWithTheSameNumberTests(ShortIdCase):
    def setUp(self):
        super().setUp()
        write_record(self.repo.path, "4tn8x0a", "brief", "Spec other", at=11)

    def test_the_number_grows_until_it_holds_once(self):
        self.assertIn("- BRIEF-4tn8v.CHECK-1 (design check of BRIEF-4tn8v):\n  - BRIEF-4tn8v.CHECK-1.Q-1: Which store holds it?", self.blockers())


class SettleFirstListTests(BlockersCase):
    def setUp(self):
        super().setUp()
        self.write_check()
        self.question = f"{self.short(self.design_check)}.Q-1"

    def test_each_view_lists_a_settle_first_question_on_its_own_line(self):
        for args in (("--focus", "design"), ("--focus", "implementation"), ("--area", self.brief), ()):
            with self.subTest(args):
                code, out = self.repo.status(*args)
                self.assertEqual(code, 0, out)
                self.assertIn(f"settle-first:\n  - {self.question}: Which store holds it?", out)
                self.assertNotIn("settle-first: BRIEF", out)
                self.assertNotIn(f"({self.question}", out)


class BacklogStatusCase(BlockersCase):
    def setUp(self):
        super().setUp()
        self.write_workspace(("api", self.repo.path))

    def write_workspace(self, *rows):
        write_workspace(self.repo.path, rows)

    def add(self, kind, title, *extra):
        return add_backlog_item(self.repo.path, kind, title, *extra)

    def followup(self, title="Send exportId back", *extra):
        return self.add("followup", title, "--origin", "web abc1234", *extra)

    def idea(self, title="Phone digits", *extra):
        return self.add("idea", title, *extra)

    def written_followup(self, number, at, title="Send exportId back"):
        return write_backlog_item(self.repo.path, number, at=at, kind="followup", status="owed", scope="feat", title=title, extra="origin: web abc1234\n")

    def backlog(self, *args):
        return run_ok("backlog", args[0], self.repo.path, *args[1:])

    def next_steps(self):
        return re.findall(r"^\d+\. (.*)$", self.repo.status_ok().split("**Next:**", 1)[1], re.M)

    def marking_status(self):
        return run_ok("status", self.repo.path)

    def seen_path(self, name=None):
        if name is None:
            return paths.seen_backlog(self.repo.path)
        return os.path.join(paths.ledger(self.repo.path), name)

    def seen(self, name=None):
        with open(self.seen_path(name)) as f:
            return f.read()

    def write_seen(self, text, name=None):
        write_file(self.seen_path(name), text)

    def detach(self, repo=None):
        (repo or self.repo).git("checkout", "-q", "--detach")

    def land_and_remove(self, filename):
        """Lands feat on main, then removes the file there and pushes."""
        self.repo.git("merge", "-q", "feat")
        self.repo.git("rm", "-q", filename)
        self.repo.git("commit", "-qm", f"remove {filename}")
        self.repo.git("push", "-q", "origin", "main")

    def add_flag_cleanup_without_origin(self, *extra):
        self.repo.git("remote", "remove", "origin")
        self.repo.commit("EXPORT_V2_FLAG = true", "flags.txt")
        return self.add("cleanup", "Remove the flag", *extra, "--removes", "EXPORT_V2_FLAG")


class WhenTheLedgerDirectoryIsMissingTests(BacklogStatusCase):
    def test_writing_the_seen_mark_does_not_create_it(self):
        shutil.rmtree(paths.ledger(self.repo.path))
        status.write_seen(self.repo.path, "api", created(0))
        self.assertFalse(os.path.exists(paths.ledger(self.repo.path)))


class FollowUpsOwedHereTests(BacklogStatusCase):
    def test_an_owed_follow_up_shows_its_id_title_and_origin(self):
        item = self.followup()
        self.assertIn(f"- {self.short(item)}: Send exportId back (web abc1234)", self.repo.status_ok())

    def test_an_id_outside_the_feature_prints_whole(self):
        self.followup("Answer web:feat/y:BUILD-9bz3e1w")
        self.assertIn(": Answer web:feat/y:BUILD-9bz3e1w (web abc1234)", self.repo.status_ok())

    def test_a_done_follow_up_is_counted_not_listed(self):
        item = self.followup()
        self.backlog("set", item, "done", "--ref", "1a2b3c4")
        self.assertIn("**Follow-ups owed here:** none open (1 done).", self.repo.status_ok())

    def test_a_follow_up_for_new_work_is_not_owed_here(self):
        self.followup("Later", "--scope", "new")
        self.assertIn("**Follow-ups owed here:** none.", self.repo.status_ok())

    def test_an_idea_is_not_a_follow_up(self):
        self.idea()
        self.assertIn("**Follow-ups owed here:** none.", self.repo.status_ok())

    def test_its_step_lists_its_id(self):
        item = self.followup()
        self.assertIn(f'Work the open follow-up (1): "go through the follow-ups".\n   - {self.short(item)}: Send exportId back', self.repo.status_ok())

    def test_a_follow_up_with_no_title_line_is_still_counted(self):
        item = self.followup()
        drop_backlog_title(self.repo.path, item)
        self.assertIn(f"**Follow-ups owed here:** 1 open.\n- {self.short(item)} (follow-up (owed): ):  (web abc1234)", self.repo.status_ok())


MARK = rf"api {ids.CREATED.pattern}\n"


class StatusSeenTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.followup()

    def test_a_status_writes_this_stores_mark_as_a_time(self):
        self.marking_status()
        self.assertRegex(self.seen(), rf"\A{MARK}\Z")

    def test_a_follow_up_filed_before_the_status_is_not_new_afterwards(self):
        self.marking_status()
        self.assertNotIn("(new)", self.repo.status_ok())

    def test_no_mark_leaves_it_untouched(self):
        self.repo.status_ok()
        self.assertFalse(os.path.exists(self.seen_path()))

    def test_the_old_status_seen_file_is_left_as_it_was(self):
        self.write_seen("5\n", "status-seen")
        self.marking_status()
        self.assertEqual(self.seen("status-seen"), "5\n")

    def test_the_old_status_seen_file_tags_nothing_new(self):
        self.write_seen("1\n", "status-seen")
        self.assertNotIn("(new)", self.repo.status_ok())

    def test_the_lines_of_other_backlogs_are_kept(self):
        self.write_seen(f"web {created(0)}\nworker 9\n")
        self.marking_status()
        self.assertRegex(self.seen(), rf"\Aweb {created(0)}\nworker 9\n{MARK}\Z")

    def test_this_stores_line_is_replaced(self):
        self.write_seen("api 2\n")
        self.marking_status()
        self.assertRegex(self.seen(), rf"\A{MARK}\Z")


class StoreReadInOrder:
    own = "api"

    def __init__(self, events):
        self.events = events

    def items(self, store):
        self.events.append("read")
        return []


class SeenMarkAndItemsTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.reader = StoreReadInOrder(self.events)

    def test_takes_the_mark_before_reading_the_store(self):
        with mock.patch.object(ids, "created", lambda: self.events.append("mark")):
            status.seen_mark_and_items(self.reader, True)
        self.assertEqual(self.events, ["mark", "read"])

    def test_takes_no_mark_when_not_marking(self):
        self.assertIsNone(status.seen_mark_and_items(self.reader, False)[0])


class WhenTheStoreHoldsOnlyAnIdeaTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.idea()

    def test_a_status_still_writes_its_mark(self):
        self.marking_status()
        self.assertRegex(self.seen(), rf"\A{MARK}\Z")


class TwoFollowUpsCase(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.first = self.written_followup("k3f9xa2", at=0, title="First")
        self.second = self.written_followup("7qm2c0d", at=2, title="Second")


class WhenTheMarkFallsBetweenThemTests(TwoFollowUpsCase):
    def setUp(self):
        super().setUp()
        self.write_seen(f"api {created(1)}\n")

    def test_the_later_one_is_tagged_new(self):
        self.assertIn(f"- {self.short(self.second)}: Second (web abc1234) (new)", self.repo.status_ok())

    def test_the_earlier_one_is_not(self):
        self.assertIn(f"- {self.short(self.first)}: First (web abc1234)\n", self.repo.status_ok())

    def test_the_count_says_how_many_are_new(self):
        self.assertIn("**Follow-ups owed here:** 2 open, 1 new since the last status.", self.repo.status_ok())


class WhenTheMarkIsTheLaterOnesCreatedTimeTests(TwoFollowUpsCase):
    def setUp(self):
        super().setUp()
        self.write_seen(f"api {created(2)}\n")

    def test_nothing_is_new(self):
        self.assertNotIn("(new)", self.repo.status_ok())


class WhenOnlyAnotherStoreHasAMarkTests(TwoFollowUpsCase):
    def setUp(self):
        super().setUp()
        self.write_seen(f"web {created(1)}\n")

    def test_nothing_is_new(self):
        self.assertNotIn("(new)", self.repo.status_ok())


class WhenSeenLinesAreMalformedTests(TwoFollowUpsCase):
    def test_a_line_with_one_token_is_no_mark_and_is_kept(self):
        self.write_seen("web\n")
        self.assertNotIn("(new)", self.repo.status_ok())
        self.marking_status()
        self.assertRegex(self.seen(), rf"\Aweb\n{MARK}\Z")

    def test_a_line_with_extra_tokens_is_no_mark_and_is_kept(self):
        self.write_seen(f"web {created(0)} extra\n")
        self.marking_status()
        self.assertRegex(self.seen(), rf"\Aweb {created(0)} extra\n{MARK}\Z")

    def test_this_stores_line_with_extra_tokens_tags_nothing_new_and_is_replaced(self):
        self.write_seen(f"api {created(0)} extra\n")
        self.assertNotIn("(new)", self.repo.status_ok())
        self.marking_status()
        self.assertRegex(self.seen(), rf"\A{MARK}\Z")

    def test_this_stores_line_with_one_token_is_replaced(self):
        self.write_seen("api\n")
        self.marking_status()
        self.assertRegex(self.seen(), rf"\A{MARK}\Z")

    def test_blank_lines_are_dropped_when_the_mark_is_written(self):
        self.write_seen(f"\n  \nweb {created(0)}\n\n")
        self.marking_status()
        self.assertRegex(self.seen(), rf"\Aweb {created(0)}\n{MARK}\Z")


class WhenThisStoresLineHoldsNoTimeTests(TwoFollowUpsCase):
    def setUp(self):
        super().setUp()
        self.write_seen("api 1\n")

    def test_nothing_is_new(self):
        self.assertNotIn("(new)", self.repo.status_ok())


class WhenBothStoresHoldTheSameNumberTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web", with_origin=False)
        self.write_workspace(("api", self.repo.path), ("web", self.web.path))
        self.own = self.written_followup("k3f9xa2", at=0)
        write_backlog_item(self.web.path, "k3f9xa2", repo="web", title="Web's own")

    def test_the_follow_up_owed_here_prints_whole(self):
        self.assertIn(f"- {self.own}: Send exportId back (web abc1234)", self.repo.status_ok())


class WhenHeadIsDetachedTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.followup()
        self.write_seen(f"api {created(0)}\n")
        self.detach()

    def test_says_the_follow_ups_owed_here_are_not_shown(self):
        self.assertIn("\nHEAD is detached; follow-ups owed here not shown.\n", self.repo.status_ok())

    def test_does_not_say_none_are_owed(self):
        self.assertNotIn("**Follow-ups owed here:**", self.repo.status_ok())

    def test_a_status_leaves_the_seen_marks_as_they_were(self):
        self.marking_status()
        self.assertEqual(self.seen(), f"api {created(0)}\n")

    def test_blockers_say_the_follow_ups_are_not_shown(self):
        self.assertIn("HEAD is detached; follow-ups owed here not shown.", self.blockers())

    def test_blockers_do_not_say_nothing_is_blocking(self):
        self.assertNotIn("Nothing blocking.", self.blockers())


class RelatedWorktreeCase(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web", with_origin=False)
        self.web.git("checkout", "-q", "-b", "feat/web")
        self.write_workspace(("api", self.repo.path), ("web", self.web.path))
        add_backlog_item(self.web.path, "followup", "Accept exportId", "--origin", "api abc1234")
        add_backlog_item(self.web.path, "followup", "Accept the new header", "--origin", "worker 7c1e2ab")


class RelatedWorktreeTests(RelatedWorktreeCase):
    def test_counts_their_open_follow_ups_and_those_this_repository_asked_for(self):
        self.assertIn("**Follow-ups owed by related worktrees:** web 2 open (1 from api).", self.repo.status_ok())

    def test_lists_their_open_passes_one_per_line(self):
        write_file(paths.passes(self.web.path), ledger_entry(pass_id(1), "edge-cases", 1, Status="open"))
        self.assertIn(f"- passes in progress elsewhere:\n  - web {self.short(pass_id(1))} edge-cases (open)", self.repo.status_ok())


class ReroutedTests(BacklogStatusCase):
    def test_lists_a_rerouted_record_by_its_id(self):
        decision = write_record(self.repo.path, 7, "decision", "Moved", body="## Decision\n\nrerouted: to web.")
        self.assertIn(f"**Rerouted:** 1:\n- {self.short(decision)}", self.repo.status_ok())

    def test_lists_a_rerouted_branch_rule_by_its_id(self):
        rule = run_ok("records", "new", self.repo.path, "guidance", "Moved", "--scope", "branch").split()[0]
        run_ok("records", "discard", self.repo.path, rule, "--note", "rerouted: to web.")
        self.assertIn(f"**Rerouted:** 1:\n- {self.short(rule)}", self.repo.status_ok())

    def test_leaves_a_rerouted_line_in_the_branch_notes_uncounted(self):
        write_file(paths.notes(self.repo.path), "# Branch notes\n\n## Purpose\nBuilds X.\n\n- rerouted: to web.\n")
        self.assertNotIn("**Rerouted:**", self.repo.status_ok())


class WorkspaceRowNameTests(BacklogStatusCase):
    def test_a_row_named_as_in_the_config_is_no_gap(self):
        self.assertNotIn("workspace row", self.setup_gaps())

    def test_a_row_whose_repo_cell_differs_from_the_config_names_both(self):
        self.write_workspace(("app", self.repo.path))
        manifest = os.path.relpath(paths.workspace(self.repo.path), self.repo.path)
        self.assertIn(
            f"- workspace row app: {self.repo.path} is api in {self.config_file}; change the Repo cell to api in the workspace manifest ({manifest})",
            self.setup_gaps(),
        )

    def test_a_row_whose_worktree_has_no_config_row_gives_the_setup_line(self):
        web = init_repo(self.path("web"), with_origin=False)
        self.write_workspace(("api", self.repo.path), ("web", web.path))
        manifest = os.path.relpath(paths.workspace(self.repo.path), self.repo.path)
        problem = config.UNLISTED.format(worktree=web.path, config=self.config_file)
        self.assertIn(f"- workspace row web: {problem}; fix the row in the workspace manifest ({manifest}) or the config", self.setup_gaps())

    def test_a_row_whose_directory_is_not_a_git_repository_names_the_row(self):
        plain = self.path("plain")
        os.makedirs(plain)
        self.write_workspace(("api", self.repo.path), ("web", plain))
        self.assertIn(f"- workspace row web: {config.NOT_A_REPOSITORY.format(plain)};", self.setup_gaps())

    def test_a_row_whose_worktree_is_missing_gets_only_the_missing_gap(self):
        gone = self.path("gone")
        self.write_workspace(("api", self.repo.path), ("web", gone))
        self.assertEqual(
            [line for line in self.setup_gaps().splitlines() if gone in line],
            [
                f"- workspace row web: {gone} does not exist; fix the row in the workspace manifest ({os.path.relpath(paths.workspace(self.repo.path), self.repo.path)}) or create the worktree"
            ],
        )


class WhenTheRelatedWorktreeIsDetachedTests(RelatedWorktreeCase):
    def setUp(self):
        super().setUp()
        self.detach(self.web)

    def test_says_its_follow_ups_are_not_shown(self):
        self.assertIn("**Follow-ups owed by related worktrees:** web not shown (HEAD is detached).", self.repo.status_ok())


class SetupTests(BlockersCase):
    def test_a_follow_ups_origin_asks_for_a_workspace_row(self):
        add_backlog_item(self.repo.path, "followup", "Send exportId back", "--origin", "web abc1234")
        code, out = self.repo.status("--setup")
        self.assertIn("name web but there is no review workspace", out)

    def test_a_follow_up_whose_origin_names_no_commit_asks_for_no_workspace(self):
        add_backlog_item(self.repo.path, "followup", "Fix the status ordering", "--origin", "web feat/x status run")
        self.assertNotIn("review workspace", self.setup_gaps())

    def test_names_a_file_of_the_store_that_is_not_an_item(self):
        store = os.path.join(paths.repo_dir(self.repo.path), "backlog")
        write_file(os.path.join(store, "004.md"), "---\nid: BL-4\n---\n")
        self.assertIn(f"- 004.md in {store} is not named BL-<number>.md, so it is not an item; it is left out of the backlog", self.setup_gaps())


class WorkspaceRowCase(BlockersCase):
    def setUp(self):
        super().setUp()
        add_backlog_item(self.repo.path, "followup", "Send exportId back", "--origin", "web abc1234")
        write_workspace(self.repo.path, [("api", self.repo.path)])


class WorkspaceRowTests(WorkspaceRowCase):
    def test_names_the_repository_the_workspace_has_no_row_for(self):
        self.assertIn("name web but the review workspace has no row for it", self.setup_gaps())


class WhenTheBranchNotesHaveABaseLineTests(WorkspaceRowCase):
    def setUp(self):
        super().setUp()
        write_file(paths.notes(self.repo.path), branch_notes(role="author", purpose=None, base="feat/under"))

    def test_the_missing_row_is_a_gap_when_the_hub_is_this_worktree(self):
        self.assertIn("has no row", self.setup_gaps())

    def test_the_missing_row_is_no_gap_when_the_hub_is_another_worktree(self):
        hub = os.path.join(os.path.dirname(self.repo.path), "hub")
        os.makedirs(hub)
        write_workspace(self.repo.path, [("api", self.repo.path)], hub=hub)
        self.assertNotIn("has no row", self.setup_gaps())


class WhenTheWorktreeHasNoConfigRowTests(BlockersCase):
    def setUp(self):
        super().setUp()
        add_backlog_item(self.repo.path, "followup", "Send exportId back", "--origin", "web abc1234")
        self.unconfigure()
        self.configure()
        self.problem = config.UNLISTED.format(worktree=self.repo.path, config=self.config_file)

    def test_setup_lists_the_setup_line_as_a_gap(self):
        self.assertIn(f"- {self.problem}", self.setup_gaps())

    def test_setup_still_lists_the_gaps_that_need_no_name(self):
        self.assertIn("- Purpose: no .clerk-dev/branch-notes.md", self.setup_gaps())

    def test_setup_skips_the_checks_that_need_the_name(self):
        self.assertNotIn("name web", self.setup_gaps())

    def test_setup_lists_the_setup_line_once_when_a_workspace_row_names_this_worktree(self):
        write_workspace(self.repo.path, [("api", self.repo.path)])
        self.assertEqual(self.setup_gaps().count(self.problem), 1)

    def test_every_other_focus_exits_with_the_setup_line(self):
        for focus in ("all", "design", "implementation", "review", "blockers"):
            with self.subTest(focus=focus):
                self.assertEqual(self.repo.status("--focus", focus), (1, self.problem))

    def test_setup_prints_its_ids_whole(self):
        plan = write_record(self.repo.path, 4, "plan", "Plan", body="1. Step one.")
        self.assertIn(f"- plan {plan} has no done line on step 1", self.setup_gaps())

    def test_the_map_exits_with_the_setup_line(self):
        self.assertEqual(self.repo.status("--map"), (1, self.problem))


class WhenTheHubHasNoConfigRowTests(BlockersCase):
    def setUp(self):
        super().setUp()
        self.hub = init_repo(self.path("hub"), with_origin=False)
        write_feature_md(self.hub.path)
        write_file(paths.workspace(self.repo.path), f"Hub: {self.hub.path}\n")
        self.problem = config.UNLISTED.format(worktree=self.hub.path, config=self.config_file)

    def test_setup_lists_the_hubs_setup_line_as_a_gap(self):
        self.assertIn(f"- {self.problem}", self.setup_gaps())

    def test_setup_lists_it_once_when_a_workspace_row_names_the_hub(self):
        write_workspace(self.repo.path, [("api", self.repo.path), ("hub", self.hub.path)], hub=self.hub.path)
        self.assertEqual(self.setup_gaps().count(self.problem), 1)

    def test_every_other_focus_exits_with_the_hubs_setup_line(self):
        for focus in ("all", "design", "implementation", "review", "blockers"):
            with self.subTest(focus=focus):
                self.assertEqual(self.repo.status("--focus", focus), (1, self.problem))

    def test_the_map_exits_with_the_hubs_setup_line(self):
        self.assertEqual(self.repo.status("--map"), (1, self.problem))


class WhenThereIsNoConfigTests(BlockersCase):
    def setUp(self):
        super().setUp()
        self.unconfigure()
        self.problem = config.MISSING.format(self.config_file)

    def test_setup_lists_the_missing_config_line_as_a_gap(self):
        self.assertIn(f"- {self.problem}", self.setup_gaps())

    def test_status_exits_with_it(self):
        self.assertEqual(self.repo.status(), (1, self.problem))


class WhenThereIsNoConfigWithWorkspaceRowsTests(BacklogStatusCase):
    def test_setup_lists_the_missing_config_once(self):
        web = init_repo(self.path("web"), with_origin=False)
        self.write_workspace(("api", self.repo.path), ("web", web.path))
        self.unconfigure()
        self.assertEqual(self.setup_gaps().count("No clerk-dev config"), 1)


class PreflightCase(BlockersCase):
    def setUp(self):
        super().setUp()
        self.gh_replies = {}
        patcher = mock.patch.object(gh_api, "gh", side_effect=self.reply_gh)
        self.gh = patcher.start()
        self.addCleanup(patcher.stop)

    def reply_gh(self, args, cwd, stdin=None):
        if args[0] not in self.gh_replies:
            raise gh_api.GhError("gh is not installed")
        return json.dumps(self.gh_replies[args[0]])

    def role_line(self):
        return next(line for line in run_ok("preflight", self.repo.path).splitlines() if line.startswith("- Role: "))


class PreflightTests(PreflightCase):
    def test_counts_the_follow_ups_owed_on_this_branch(self):
        add_backlog_item(self.repo.path, "followup", "Send exportId back", "--origin", "web abc1234")
        add_backlog_item(self.repo.path, "followup", "Later", "--origin", "web abc1234", "--scope", "new")
        self.assertIn("- Open follow-ups: 1", run_ok("preflight", self.repo.path))

    def test_heads_the_block_with_the_config_name_and_the_branch(self):
        self.assertIn("## api (feat)", run_ok("preflight", self.repo.path).splitlines())

    def test_a_worktree_without_a_config_row_fails_its_block_with_the_setup_line(self):
        self.unconfigure()
        self.configure()
        self.assertIn(f"preflight failed: {config.UNLISTED.format(worktree=self.repo.path, config=self.config_file)}", run_ok("preflight", self.repo.path))

    def test_a_worktree_whose_merge_base_fails_fails_its_block_with_gits_message(self):
        self.repo.commit("tip")
        tip = self.repo.git("rev-parse", "HEAD")
        os.remove(os.path.join(self.repo.path, ".git", "objects", tip[:2], tip[2:]))
        self.assertIn("preflight failed: git merge-base HEAD origin/main failed", run_ok("preflight", self.repo.path))


class PreflightBaseTests(PreflightCase):
    def setUp(self):
        super().setUp()
        self.repo.git("checkout", "-q", "-b", "under")
        self.repo.commit("under one")
        self.repo.git("checkout", "-q", "feat")

    def base_lines(self):
        return [line for line in run_ok("preflight", self.repo.path).splitlines() if line.startswith("- Base:")]

    def write_base(self, branch):
        write_file(paths.notes(self.repo.path), branch_notes(role="author", purpose=None, base=branch))

    def test_names_the_base_branch_of_a_stacked_worktree(self):
        self.write_base("under")
        self.assertEqual(self.base_lines(), ["- Base: under"])

    def test_says_why_a_base_line_no_longer_holds(self):
        self.write_base("gone")
        self.assertEqual(self.base_lines(), ["- Base: none (the Base line names gone, which no longer exists here or on origin)"])

    def test_prints_no_base_line_without_one(self):
        self.assertEqual(self.base_lines(), [])

    def test_says_a_squash_merged_base_lapsed_once_it_is_rebased_away(self):
        self.write_base("under")
        self.repo.squash_merge("under")
        self.repo.git("checkout", "-q", "feat")
        self.repo.git("rebase", "-q", "--onto", "origin/main", "under")
        self.assertEqual(self.base_lines(), ["- Base: none (the Base line names under, which meets this branch behind its merge base with origin/main)"])


class PreflightRoleTests(PreflightCase):
    def test_prints_the_role_the_notes_name(self):
        write_file(paths.notes(self.repo.path), branch_notes(role="reviewer", purpose=None))
        self.assertEqual(self.role_line(), "- Role: reviewer")

    def test_names_a_line_naming_another_role(self):
        write_file(paths.notes(self.repo.path), branch_notes(role="maintainer", purpose=None))
        self.assertEqual(self.role_line(), "- Role: the branch notes' line `Role: maintainer` names neither author nor reviewer")

    def test_names_lines_that_disagree(self):
        write_file(paths.notes(self.repo.path), "# Branch notes\n\nRole: author\nRole: reviewer\n")
        self.assertEqual(self.role_line(), "- Role: the branch notes' Role lines disagree: `Role: author` and `Role: reviewer`")


class WhenTheBranchHasAPullRequestTests(PreflightCase):
    def setUp(self):
        super().setUp()
        self.gh_replies = {"pr": {"number": 7, "author": {"login": "alice"}}, "api": {"login": "bob"}}

    def test_names_who_opened_it_against_the_viewer(self):
        self.assertEqual(self.role_line(), "- Role: unset; evidence: pull request #7 opened by alice, not you (bob); no commits since the merge base")

    def test_says_you_when_the_viewer_opened_it(self):
        self.gh_replies["api"] = {"login": "alice"}
        self.assertEqual(self.role_line(), "- Role: unset; evidence: pull request #7 opened by you; no commits since the merge base")

    def test_names_no_opener_when_the_viewer_is_unknown(self):
        del self.gh_replies["api"]
        self.assertEqual(self.role_line(), "- Role: unset; evidence: no commits since the merge base")

    def test_lists_commits_by_others_beside_a_pull_request_you_opened(self):
        self.gh_replies["api"] = {"login": "alice"}
        self.repo.git("config", "user.email", "t@t")
        self.repo.git("commit", "--allow-empty", "-qm", "theirs", "--author=Other <other@example.com>")
        self.assertEqual(self.role_line(), "- Role: unset; evidence: pull request #7 opened by you; 0 of 1 commit since the merge base by you (t@t)")

    def test_asks_gh_nothing_once_the_notes_name_a_role(self):
        write_file(paths.notes(self.repo.path), branch_notes(role="author", purpose=None))
        self.role_line()
        self.gh.assert_not_called()


class WhenThePluginPostedThePullRequestTests(PreflightCase):
    def test_names_the_posted_pull_request(self):
        run_ok("pr-posted", "record", self.repo.path, "--number", "7", "--url", "https://example.com/pull/7")
        self.assertEqual(self.role_line(), "- Role: unset; evidence: the plugin posted pull request #7; no commits since the merge base")


class WhenTheBranchHasNoCommitsTests(PreflightCase):
    def test_says_there_are_none_since_the_merge_base(self):
        self.assertEqual(self.role_line(), "- Role: unset; evidence: no commits since the merge base")


class WhenTheCommitsCannotBeListedTests(PreflightCase):
    def test_says_so_instead_of_that_there_are_none(self):
        run = gitutil.git_run

        def fail_the_log(worktree, *args, **kwargs):
            return subprocess.CompletedProcess(args, 128, "", "fatal") if args[0] == "log" else run(worktree, *args, **kwargs)

        with mock.patch.object(gitutil, "git_run", fail_the_log):
            self.assertEqual(self.role_line(), "- Role: unset; evidence: could not list the commits since the merge base")


class WhenThereIsNoMergeBaseTests(PreflightCase):
    def test_says_no_commits_were_counted(self):
        self.repo.git("remote", "remove", "origin")
        self.assertEqual(self.role_line(), "- Role: unset; evidence: no merge base with the remote main, so no commits counted")


class WhenTheBranchHasCommitsTests(PreflightCase):
    def setUp(self):
        super().setUp()
        self.repo.git("config", "user.email", "t@t")
        self.repo.commit("one")

    def test_counts_those_by_the_configured_email(self):
        self.assertEqual(self.role_line(), "- Role: unset; evidence: 1 of 1 commit since the merge base by you (t@t)")

    def test_counts_only_yours_among_several_authors(self):
        self.repo.git("commit", "--allow-empty", "-qm", "two", "--author=Other <other@example.com>")
        self.assertEqual(self.role_line(), "- Role: unset; evidence: 1 of 2 commits since the merge base by you (t@t)")

    def test_says_so_without_a_configured_email(self):
        self.repo.git("config", "user.email", "")
        self.assertEqual(self.role_line(), "- Role: unset; evidence: 1 commit since the merge base, and no git user.email to match them to")

    def test_counts_none_by_another_email(self):
        self.repo.git("config", "user.email", "me@example.com")
        self.assertEqual(self.role_line(), "- Role: unset; evidence: 0 of 1 commit since the merge base by you (me@example.com)")


class ParkedIdeasTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.decision = write_record(self.repo.path, 6, "decision", "Delivery", extra="area: delivery\n", body="## Decision\n\nPoll.")
        self.phone_digits = self.idea("Phone digits", "--area", "delivery", "--when", "after launch")
        self.idea("Fuzzy names")
        self.idea("New work", "--scope", "new")

    def view(self, *args):
        code, out = self.repo.status(*args)
        self.assertEqual(code, 0, out)
        return out

    def test_the_feature_view_counts_them_by_area(self):
        self.assertIn("**Parked ideas:** 2 (delivery: 1; feature-wide: 1)", self.view("--focus", "design"))

    def test_the_area_view_lists_the_areas_ideas_with_their_when(self):
        out = self.view("--area", "delivery")
        self.assertIn(f"**Parked ideas:** 1\n- {self.short(self.phone_digits)}: Phone digits When: after launch.", out)

    def test_the_area_view_lists_an_idea_with_no_title_line_by_its_id(self):
        drop_backlog_title(self.repo.path, self.phone_digits)
        self.assertIn(f"**Parked ideas:** 1\n- {self.short(self.phone_digits)} (idea (open): ):  When: after launch.", self.view("--area", "delivery"))

    def test_an_adopted_idea_is_no_longer_parked(self):
        self.backlog("set", self.phone_digits, "adopted", "--ref", self.decision)
        self.assertIn("**Parked ideas:** 1 (feature-wide: 1)", self.view("--focus", "design"))


class GuidanceCountTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        write_record(self.repo.path, 8, "guidance", "Small", body="## Rule\n\nKeep it small.")
        for scope in ("branch", "repo"):
            run_ok("records", "new", self.repo.path, "guidance", "Small", "--scope", scope)

    def test_the_feature_view_counts_the_active_rules_of_every_scope(self):
        self.assertIn("**Guidance:** 3 active rules;", self.repo.status_ok("--focus", "design"))


class WhenAreaTextIsBlankTests(BacklogStatusCase):
    def test_empty_area_text_exits_with_one_clear_line(self):
        code, out = self.repo.status("--area", "")
        self.assertEqual((code, out.splitlines()), (1, [AREA_NEEDS_TEXT]))

    def test_whitespace_only_area_text_exits_with_one_clear_line(self):
        code, out = self.repo.status("--area", "   ")
        self.assertEqual((code, out.splitlines()), (1, [AREA_NEEDS_TEXT]))


class WhenAnAreasNameAlsoResolvesAsAnIdTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.plan = write_record(self.repo.path, "test9x2", "plan", "Order", at=1)
        self.decision = write_record(self.repo.path, 6, "decision", "Plan test", extra="area: plan-test\n", body="## Decision\n\nPoll.")

    def test_the_area_is_shown_not_the_record(self):
        code, out = self.repo.status("--area", "plan-test")
        self.assertEqual(code, 0, out)
        self.assertIn("## Where plan-test stands", out)

    def test_the_same_text_alone_would_read_as_the_plan(self):
        self.assertTrue(ids.resolve("plan-test", [self.plan], "PLAN"))


class BacklogBlockTests(BacklogStatusCase):
    def test_absent_when_the_backlog_is_empty(self):
        self.assertNotIn("**Backlog:**", self.repo.status_ok())

    def test_counts_the_open_items_by_kind(self):
        self.idea()
        self.add("cleanup", "Drop v1", "--trigger", "all clients on v2")
        self.followup()
        self.assertIn("**Backlog:** 3 open (1 idea, 1 cleanup, 1 follow-up).", self.repo.status_ok())


class WhenTheItemsNumbersAndDatesRunAgainstTheirOrderTests(BacklogStatusCase):
    MADE = (("First", "z000001", "2026-12-04"), ("Second", "y000001", "2026-12-03"), ("Third", "x000001", "2026-12-02"), ("Fourth", "a000001", "2026-12-01"))

    def setUp(self):
        super().setUp()
        self.items = [
            (write_backlog_item(self.repo.path, number, at=at, title=title, extra=f"date: {date}\n"), title, date)
            for at, (title, number, date) in enumerate(self.MADE)
        ]

    def test_the_oldest_are_the_first_three_in_order(self):
        oldest = [line for line in self.repo.status_ok().splitlines() if line.startswith("- oldest: ")]
        self.assertEqual(oldest, [f"- oldest: {self.short(item)}: {title} (idea, since {date})" for item, title, date in self.items[:3]])


class WithAnOrphanTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.orphan = orphan_idea(self.repo)

    def test_names_it_with_its_gone_branch(self):
        self.assertIn(f"- orphaned: {self.short(self.orphan)}: Will be orphaned (idea, from spike/gone, branch gone)", self.repo.status_ok())

    def test_offers_to_rescope_or_drop_it(self):
        self.assertIn(
            f"Rescope the orphaned item to new work, or drop it with a reason.\n   - {self.short(self.orphan)}: Will be orphaned", self.repo.status_ok()
        )

    def test_offers_it_last_as_optional_before_the_work_has_started(self):
        self.assertTrue(self.next_steps()[-1].startswith("Optional: Rescope the orphaned item"))


class CleanupWhoseCodeIsGoneCase(BacklogStatusCase):
    SCOPE = ("--scope", "new")

    def setUp(self):
        super().setUp()
        self.repo.commit("EXPORT_V2_FLAG = true", "flags.txt")
        self.cleanup_item = self.add("cleanup", "Remove the flag", *self.SCOPE, "--removes", "EXPORT_V2_FLAG")
        self.repo.git("checkout", "-q", "main")
        self.land_and_remove("flags.txt")
        self.repo.git("checkout", "-q", "feat")


class WithACleanupWhoseCodeIsGoneTests(CleanupWhoseCodeIsGoneCase):
    def test_names_it_as_gone_from_origin_main(self):
        self.assertIn(f"- gone: {self.short(self.cleanup_item)}: Remove the flag (cleanup, EXPORT_V2_FLAG is gone from origin/main)", self.repo.status_ok())

    def test_shows_the_last_fetch(self):
        self.assertRegex(self.repo.status_ok(), r"\n- last fetch: \d{4}-\d{2}-\d{2} ")

    def test_offers_to_mark_it_done(self):
        self.assertIn(
            f"Mark the cleanup done: its code is gone from origin/main.\n   - {self.short(self.cleanup_item)}: Remove the flag", self.repo.status_ok()
        )

    def test_one_whose_code_is_still_on_origin_main_is_not_listed(self):
        self.repo.main_moves("EXPORT_V2_FLAG = true", rebase=False)
        self.assertNotIn("- gone:", self.repo.status_ok())


class WhenTheGoneCleanupIsOwedHereTests(CleanupWhoseCodeIsGoneCase):
    SCOPE = ()

    def test_is_not_listed_as_owed_here(self):
        self.assertNotIn("**Cleanups owed here:**", self.repo.status_ok())

    def test_is_offered_only_as_the_optional_mark_done(self):
        self.assertEqual([step for step in self.next_steps() if "cleanup" in step], ["Optional: Mark the cleanup done: its code is gone from origin/main."])


class CleanupsOwedHereTests(BacklogStatusCase):
    def test_none_prints_no_block(self):
        self.assertNotIn("**Cleanups owed here:**", self.repo.status_ok())

    def test_a_cleanup_for_new_work_is_not_owed_here(self):
        self.add("cleanup", "Drop v1", "--scope", "new", "--trigger", "all clients on v2")
        self.assertNotIn("**Cleanups owed here:**", self.repo.status_ok())


class CleanupWithoutATriggerOwedHereTests(BacklogStatusCase):
    def test_says_its_trigger_is_none(self):
        self.repo.commit("EXPORT_V2_FLAG = true", "flags.txt")
        item = self.add("cleanup", "Drop v1", "--removes", "EXPORT_V2_FLAG")
        self.assertIn(f"- {self.short(item)}: Drop v1 (cleanup, trigger: none)", self.repo.status_ok())


class WithTwoCleanupsOwedHereTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.add("cleanup", "Drop v1", "--trigger", "all clients on v2")
        self.add("cleanup", "Drop v0", "--trigger", "all clients on v1")

    def test_the_step_counts_them(self):
        self.assertIn("Work the open cleanups owed here (2)", self.repo.status_ok())

    def test_the_step_asks_for_each_by_id(self):
        self.assertIn("ask for each by id, and it goes through building.", self.repo.status_ok())


class WithACleanupOwedHereTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.cleanup_item = self.add("cleanup", "Drop v1", "--trigger", "all clients on v2")

    def test_lists_it_with_its_trigger_after_the_follow_ups(self):
        self.assertIn(
            f"**Follow-ups owed here:** none.\n**Cleanups owed here:** 1 open.\n- {self.short(self.cleanup_item)}: Drop v1 (cleanup, trigger: all clients on v2)",
            self.repo.status_ok(),
        )

    def test_offers_it_by_id(self):
        self.assertIn(
            f"Work the open cleanup owed here (1): ask for it by id, and it goes through building.\n   - {self.short(self.cleanup_item)}: Drop v1",
            self.repo.status_ok(),
        )

    def test_the_review_view_offers_it(self):
        code, out = self.repo.status("--focus", "review")
        self.assertEqual(code, 0, out)
        self.assertIn("1. Work the open cleanup owed here (1)", out)


START_ORDER = (
    "Pick up the brainstorm",
    "Settle the design questions marked settle-first",
    "Start building",
    "Work the open follow-up",
    "Work the open cleanup owed here",
)


class WhenNotStartedWithEveryKindOfOwnWorkTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        write_record(self.repo.path, 7, "brainstorm", "Typed fragments", status="")
        self.write_check()
        self.add("cleanup", "Drop v1", "--trigger", "all clients on v2")
        self.followup()
        orphan_idea(self.repo)

    def test_the_start_steps_come_first_in_order(self):
        steps = self.next_steps()
        self.assertEqual([next(i for i, step in enumerate(steps) if step.startswith(opening)) for opening in START_ORDER], [0, 1, 2, 3, 4])

    def test_the_chore_comes_last_as_optional(self):
        self.assertTrue(self.next_steps()[-1].startswith("Optional: Rescope"))


class WhenAHandoffIsLoggedTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.repo.build_ok("add", "First piece", "--brief", self.brief, "--reqs", "1")
        self.followup()
        orphan_idea(self.repo)

    def test_the_follow_ups_step_comes_first(self):
        self.assertTrue(self.next_steps()[0].startswith("Work the open follow-up (1)"))

    def test_the_chore_is_not_marked_optional(self):
        self.assertEqual([step for step in self.next_steps() if "Rescope" in step], ["Rescope the orphaned item to new work, or drop it with a reason."])


class WithAFollowUpForNewWorkTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.followup_item = self.followup("Send exportId back", "--scope", "new")

    def test_lists_it_as_one_this_branch_could_take_up(self):
        self.assertIn(f"- could take up here: {self.short(self.followup_item)}: Send exportId back (follow-up, new work, web abc1234)", self.repo.status_ok())

    def test_offers_to_rescope_it_here(self):
        self.assertIn(
            f"Take up the follow-up on this branch by rescoping it to feat, or leave it for later.\n   - {self.short(self.followup_item)}: Send exportId back",
            self.repo.status_ok(),
        )


class PurposeGapTests(BacklogStatusCase):
    def test_a_feature_branch_without_branch_notes_asks_for_a_purpose(self):
        self.assertIn("- Purpose: no .clerk-dev/branch-notes.md", self.setup_gaps())


class RoleGapTests(BacklogStatusCase):
    def test_notes_without_a_role_line_ask_for_one(self):
        write_file(paths.notes(self.repo.path), branch_notes())
        self.assertIn("- Role: the branch notes have no Role line; infer it", self.setup_gaps())

    def test_notes_with_a_role_say_nothing(self):
        write_file(paths.notes(self.repo.path), branch_notes(role="reviewer"))
        self.assertNotIn("Role", self.setup_gaps())

    def test_a_role_line_naming_another_role_is_named(self):
        write_file(paths.notes(self.repo.path), branch_notes(role="maintainer"))
        self.assertIn("- Role: the branch notes' line `Role: maintainer` names neither author nor reviewer;", self.setup_gaps())

    def test_missing_notes_leave_it_to_the_purpose_gap(self):
        self.assertNotIn("- Role:", self.setup_gaps())


class LeftoverGuidanceSectionTests(BacklogStatusCase):
    NOTES = "# Branch notes\n\n## Purpose\nBuilds X.\n\n## Guidance\n\n### Keep it small\n\nText.\n\n### Name things\n\nText.\n"

    def test_setup_says_once_that_agents_no_longer_read_the_rules(self):
        write_file(paths.notes(self.repo.path), self.NOTES)
        self.assertEqual(self.setup_gaps().count(".clerk-dev/branch-notes.md has a Guidance section with 2 rules. Agents no longer read it;"), 1)

    def test_setup_prints_a_rule_command_that_gives_the_title(self):
        write_file(paths.notes(self.repo.path), self.NOTES)
        self.assertIn('records.py new <worktree> guidance "<rule>" --scope branch', self.setup_gaps())

    def test_notes_with_no_guidance_section_say_nothing(self):
        write_file(paths.notes(self.repo.path), branch_notes())
        self.assertNotIn("Guidance section", self.setup_gaps())


class OnMainCase(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        shutil.rmtree(paths.feature_dir(self.repo.path))
        self.repo.git("checkout", "-q", "main")

    def table_for(self, label):
        block = self.repo.status_ok().split(f"\n{label}:\n", 1)[1]
        return markdown_text.table_rows(block.split("\n\n", 1)[0])


class OnMainTests(OnMainCase):
    def test_setup_asks_for_no_purpose(self):
        self.assertNotIn("Purpose", self.setup_gaps())

    def test_setup_asks_for_no_role(self):
        write_file(paths.notes(self.repo.path), branch_notes())
        self.assertNotIn("Role", self.setup_gaps())

    def test_prints_no_purpose_line(self):
        write_file(paths.notes(self.repo.path), branch_notes(purpose="What this branch builds: the widget."))
        self.assertNotIn("**Purpose:**", self.repo.status_ok())

    def test_next_says_to_spin_up_a_worktree_for_new_work(self):
        self.assertEqual(self.next_steps(), ["The backlog is empty; spin up a worktree for new work with the spin-up skill."])


class OnMainWithABacklogTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.items = [self.idea(f"Idea {number}") for number in range(1, 5)]
        self.followup_item = self.followup("Send exportId back", "--scope", "new")

    def test_lists_every_open_item_in_the_table_of_its_kind(self):
        self.assertEqual([row["Item"] for row in self.table_for("Ideas")], [self.short(item) for item in self.items])

    def test_lists_a_follow_up_with_its_scope_and_age(self):
        (row,) = self.table_for("Follow-ups")
        self.assertEqual((row["Item"], row["What it is"], row["Scope"]), (self.short(self.followup_item), "Send exportId back", "new work"))
        self.assertTrue(row["Age"].endswith(" old"))

    def test_has_the_walks_columns(self):
        self.assertEqual(list(self.table_for("Ideas")[0]), ["Item", "What it is", "Scope", "Age"])

    def test_leaves_out_a_kind_with_no_items(self):
        self.assertNotIn("Cleanups:", self.repo.status_ok())

    def test_lists_the_kinds_ideas_then_follow_ups(self):
        output = self.repo.status_ok()
        self.assertLess(output.index("Ideas:"), output.index("Follow-ups:"))

    def test_prints_no_bullet_per_item(self):
        self.assertNotIn(f"- {self.short(self.items[0])}:", self.repo.status_ok())

    def test_does_not_offer_to_take_up_a_follow_up_here(self):
        self.assertNotIn("could take up here", self.repo.status_ok())

    def test_next_opens_with_spinning_up_a_worktree_for_an_item(self):
        self.assertEqual(
            self.next_steps()[0], f'Pick a backlog item and spin up a worktree for it with the spin-up skill: "spin up {self.short(self.items[0])}".'
        )


class OnMainWithAnOrphanTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.orphan = orphan_idea(self.repo)

    def test_lists_the_orphan_with_its_branch_gone(self):
        (row,) = markdown_text.table_rows(self.repo.status_ok())
        self.assertEqual((row["Item"], row["Scope"]), (self.short(self.orphan), "from spike/gone, branch gone"))

    def test_does_not_list_the_orphan_again(self):
        self.assertNotIn("- orphaned: ", self.repo.status_ok())

    def test_offers_the_rescope_last_as_optional(self):
        self.assertTrue(self.next_steps()[-1].startswith("Optional: Rescope the orphaned item"))


class OnMainWithALongTitleContainingAPipeTests(OnMainCase):
    TITLE = "Show every long title in full, never cut short, even when it holds a | pipe and runs well past ninety characters of text"

    def test_keeps_the_whole_title_in_its_cell(self):
        self.idea(self.TITLE)
        self.assertIn("| " + self.TITLE.replace("|", "\\|") + " |", self.repo.status_ok())


class OnMainWithCleanupsTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.repo.commit("EXPORT_V2_FLAG = true", "flags.txt")
        self.repo.commit("OLD_FLAG = true", "old.txt")
        self.waiting = self.add("cleanup", "Drop v1", "--scope", "new", "--trigger", "all clients on v2")
        self.untriggered = write_backlog_item(self.repo.path, 9, kind="cleanup", status="owed", title="Tidy up")
        self.gone = self.add("cleanup", "Remove the flag", "--scope", "new", "--removes", "EXPORT_V2_FLAG")
        self.present = self.add("cleanup", "Remove the old flag", "--scope", "new", "--removes", "OLD_FLAG")
        self.land_and_remove("flags.txt")

    def statuses(self):
        return {row["Item"]: row["Status"] for row in self.table_for("Cleanups")}

    def test_adds_a_status_per_cleanup(self):
        self.assertEqual(
            self.statuses(),
            {
                self.short(self.gone): "likely done",
                self.short(self.present): "still on main",
                self.short(self.waiting): "waiting on all clients on v2",
                self.short(self.untriggered): "not checkable",
            },
        )

    def test_lists_a_likely_done_cleanup_first(self):
        self.assertEqual(next(iter(self.statuses())), self.short(self.gone))

    def test_does_not_list_the_gone_cleanup_again_as_a_bullet(self):
        self.assertNotIn("- gone:", self.repo.status_ok())

    def test_keeps_the_last_fetch(self):
        self.assertRegex(self.repo.status_ok(), r"\n- last fetch: \d{4}-\d{2}-\d{2} ")

    def test_keeps_the_mark_done_step(self):
        self.assertIn("Optional: Mark the cleanup done", self.next_steps()[-1])


class OnMainWithACleanupWhoseCodeHasNotLandedTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.repo.git("checkout", "-q", "-b", "unmerged")
        self.repo.commit("EXPORT_V2_FLAG = true", "flags.txt")
        self.cleanup_item = self.add("cleanup", "Remove the flag", "--scope", "new", "--removes", "EXPORT_V2_FLAG")
        self.repo.git("checkout", "-q", "main")

    def test_says_not_landed_yet_in_the_status_column(self):
        (row,) = self.table_for("Cleanups")
        self.assertEqual((row["Item"], row["Status"]), (self.short(self.cleanup_item), "not landed yet"))


class OnMainWithACleanupWhoseTriggerHoldsAPipeTests(OnMainCase):
    TRIGGER = "v1 | v2 both retired"

    def test_keeps_the_whole_trigger_in_the_status_cell(self):
        self.add("cleanup", "Drop v1", "--scope", "new", "--trigger", self.TRIGGER)
        (row,) = self.table_for("Cleanups")
        self.assertEqual(row["Status"], f"waiting on {self.TRIGGER}")


class OnMainWithAnItemWithNoScopeOrDateTests(OnMainCase):
    def setUp(self):
        super().setUp()
        write_backlog_item(self.repo.path, 7, scope="")

    def test_says_none_in_the_scope_cell(self):
        (row,) = self.table_for("Ideas")
        self.assertEqual(row["Scope"], "none")

    def test_says_unknown_in_the_age_cell(self):
        (row,) = self.table_for("Ideas")
        self.assertEqual(row["Age"], "unknown")


class OnMainWhenTheCleanupCheckFailsTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.add_flag_cleanup_without_origin("--scope", "new")

    def test_says_not_checked_in_the_status_column(self):
        (row,) = self.table_for("Cleanups")
        self.assertEqual(row["Status"], "not checked")

    def test_keeps_the_cleanups_not_checked_line(self):
        self.assertIn("- cleanups not checked: ", self.repo.status_ok())


class OnMainWhenTheOldestItemIsOwnedByALiveBranchTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.idea("Owed by feat", "--scope", "feat")
        self.free = self.idea("New work", "--scope", "new")

    def test_next_quotes_an_item_free_to_take(self):
        self.assertEqual(self.next_steps()[0], f'Pick a backlog item and spin up a worktree for it with the spin-up skill: "spin up {self.short(self.free)}".')


class OnMainWhenEveryItemIsOwnedByALiveBranchTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.idea("Owed by feat", "--scope", "feat")

    def test_next_quotes_no_item(self):
        self.assertEqual(self.next_steps()[0], "Pick a backlog item and spin up a worktree for it with the spin-up skill.")


class OnMainKnownOnlyFromOriginTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.configure(repos=[("api", self.repo.path)], main="")
        self.repo.git("branch", "-q", "-m", "main", "master")
        self.repo.git("push", "-q", "origin", "master")
        self.repo.git("remote", "set-head", "origin", "master")

    def test_setup_asks_for_no_purpose(self):
        self.assertNotIn("Purpose", self.setup_gaps())


class OnADetachedHeadTests(OnMainCase):
    def setUp(self):
        super().setUp()
        self.detach()

    def test_setup_asks_for_a_purpose(self):
        self.assertIn("- Purpose: no .clerk-dev/branch-notes.md", self.setup_gaps())


class WithACleanupAndNoRemoteMainTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.add_flag_cleanup_without_origin("--scope", "new")

    def test_status_still_succeeds(self):
        self.assertEqual(self.repo.status()[0], 0)

    def test_says_once_that_cleanups_were_not_checked(self):
        unchecked = [l for l in self.repo.status_ok().splitlines() if l.startswith("- cleanups not checked: ")]
        self.assertEqual(len(unchecked), 1)


class WithACleanupOwedHereAndNoRemoteMainTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.cleanup_item = self.add_flag_cleanup_without_origin()

    def test_says_cleanups_were_not_checked(self):
        self.assertIn("- cleanups not checked: ", self.repo.status_ok())

    def test_keeps_the_cleanup_as_owed_here(self):
        self.assertIn(f"**Cleanups owed here:** 1 open.\n- {self.short(self.cleanup_item)}: Remove the flag", self.repo.status_ok())


class AreaArgumentTests(BlockersCase):
    def setUp(self):
        super().setUp()
        write_record(self.repo.path, "s000001", "plan", "The plan", extra="area: plans\n", body="1. Step. Done: when it is.", at=10)

    def area(self, text):
        return self.repo.status("--area", text)

    def test_an_areas_name_that_reads_as_an_id_is_the_area(self):
        self.assertIn("## Where plans stands", self.area("plans")[1])

    def test_text_that_is_no_area_is_a_record_typed_as_any_id(self):
        self.assertIn(f"## Where {self.short(self.brief)} Spec five (area feature-wide) stands", self.area(typed_id(self.brief))[1])

    def test_text_naming_several_records_exits_listing_them(self):
        first = write_record(self.repo.path, "4tn8v2c", "brief", "Spec four", at=11)
        second = write_record(self.repo.path, "4tn8x0a", "brief", "Spec other", at=12)
        self.assertEqual(self.area("brief-4tn8"), (1, f"brief-4tn8 names more than one id; give one of them: {first} or {second}"))

    def test_text_that_is_neither_exits_naming_the_areas(self):
        self.assertEqual(self.area("nowhere"), (1, "no area nowhere; the areas are: plans"))


class WhenADisagreementCitesARecordByItsShortFormTests(BlockersCase):
    def setUp(self):
        super().setUp()
        self.printed = self.short(self.brief)
        write_file(
            paths.overview(self.repo.path),
            f"# Overview\n\n## Open\n\n### Disagreements\n\n- {self.printed} and the plan disagree on the store.\n\n### Gaps\n\nNone.\n",
        )

    def test_the_area_view_lists_it_as_touching_the_record(self):
        out = self.repo.status("--area", self.brief)[1]
        self.assertIn(f"**Disagreements touching it:** 1\n- {self.printed} and the plan disagree on the store.", out)


class ShortIdRoundTripTests(BacklogStatusCase):
    def setUp(self):
        super().setUp()
        self.handoff = self.repo.logged("add", "Five piece", "--brief", self.brief, "--reqs", "1")
        self.item = self.followup()
        self.out = self.repo.status_ok()

    def printed(self, kind, after):
        return re.search(rf"({kind}-[{ids.ALPHABET}]+){re.escape(after)}", self.out).group(1)

    def test_build_done_finds_the_handoff(self):
        printed = self.printed(ids.BUILD, " (Five piece): handed off")
        self.assertEqual(self.repo.logged("done", printed, "--commit", "HEAD"), self.handoff)

    def test_backlog_show_finds_the_item(self):
        printed = self.printed(ids.BL, ": Send exportId back")
        self.assertIn(f"id: {self.item}\n", self.backlog("show", printed))

    def test_status_area_finds_the_brief(self):
        printed = self.printed(ids.BRIEF, " Spec five: 0 of 1")
        code, out = self.repo.status("--area", printed)
        self.assertIn(f"## Where {printed} Spec five (area feature-wide) stands", out)


POSTED_HEADER = "merged_id\tstate\tnote\tdate\tthread_id\tcomment_id\turl\tpath\tline\tend_line\tside\tkind\treview_id\n"


class PostQueueCase(BlockersCase):
    def setUp(self):
        super().setUp()
        self.write_run({1: "look", 2: "look", 3: "look", 4: "look"}, instructions=[(n, "post") for n in (1, 2, 3, 4)])

    def write_posted(self, rows, notes=None):
        self.write(
            "posted.tsv", POSTED_HEADER + "".join(f"{n}\t{state}\t{(notes or {}).get(n, '')}\t\t\t\t\ta.py\t1\t1\tRIGHT\t{kind}\t\n" for n, state, kind in rows)
        )


class PostQueueTests(PostQueueCase):
    def test_without_posted_tsv_every_post_finding_is_queued(self):
        out = self.repo.status_ok()
        self.assertIn(f"marked to post, not yet posted or changed since posting: 4\n{self.id_list(1, 2, 3, 4)}", out)
        self.assertIn('"post the review"', out)

    def test_only_drafted_and_edited_findings_are_queued(self):
        self.write_posted([(1, "drafted", ""), (2, "posted", "inline"), (3, "edited", "inline")])
        out = self.repo.status_ok()
        self.assertIn(f"marked to post, not yet posted or changed since posting: 3\n{self.id_list(1, 3, 4)}", out)

    def test_a_posted_finding_whose_note_changed_is_queued(self):
        self.write_posted([(n, "posted", "inline") for n in (1, 2, 3, 4)], notes={2: "an earlier note"})
        out = self.repo.status_ok()
        self.assertIn(f"marked to post, not yet posted or changed since posting: 1\n{self.id_list(2)}", out)

    def test_all_posted_and_unchanged_lists_nothing(self):
        self.write_posted([(n, "posted", "inline") for n in (1, 2, 3, 4)])
        out = self.repo.status_ok()
        self.assertNotIn("marked to post", out)
        self.assertNotIn("post the review", out)

    def test_a_run_with_no_post_marks_is_unchanged(self):
        self.write_run({1: "look"}, instructions=[(1, "fix")])
        out = self.repo.status_ok()
        self.assertNotIn("marked to post", out)
        self.assertNotIn("post the review", out)


class WhenAFindingIsCoveredByAnotherTest(PostQueueCase):
    def setUp(self):
        super().setUp()
        self.write("posted/groups.tsv", "merged_id\tlead\tdate\n2\t1\t2026-11-10\n")

    def test_the_lead_stands_for_the_group_in_the_post_queue(self):
        self.assertIn(f"marked to post, not yet posted or changed since posting: 3\n{self.id_list(1, 3, 4)}", self.repo.status_ok())


class WhenAFindingIgnoredEarlierIsMarkedPostTest(PostQueueCase):
    def setUp(self):
        super().setUp()
        self.write_status({4: ("wont-fix", "")})

    def test_it_is_still_queued(self):
        self.assertIn(f"marked to post, not yet posted or changed since posting: 4\n{self.id_list(1, 2, 3, 4)}", self.repo.status_ok())


class CloseCase(PostQueueCase):
    def setUp(self):
        super().setUp()
        self.write("posted.tsv", POSTED_HEADER + "".join(f"{n}\tposted\tinline\t\tT{n}\t{n}\t\ta.py\t1\t1\tRIGHT\tline\t\n" for n in (1, 2, 3, 4)))
        self.write_status({1: ("fixed", "abc"), 2: ("fixed", "abc")})
        self.write(
            "pr/threads.tsv",
            "merged_id\tcomment_id\tthread_id\tstate\toutdated\tcan_resolve\tline\treplies\tdate\tby_viewer\n"
            "1\t1\tT1\topen\t0\t1\t1\t\td\t1\n2\t2\tT2\tresolved\t0\t1\t1\t\td\t1\n",
        )


class CloseStepTests(CloseCase):
    def test_names_the_fixed_findings_with_an_open_thread(self):
        self.assertIn(
            f"Close the posted thread of 1 fixed finding; see Closing posted threads in the `review` skill.\n   - {self.finding_of(1)}", self.repo.status_ok()
        )

    def test_names_nothing_when_no_thread_is_open(self):
        self.write("pr/threads.tsv", "merged_id\tcomment_id\tthread_id\tstate\toutdated\tcan_resolve\tline\treplies\tdate\n")
        self.assertNotIn("Close the posted thread", self.repo.status_ok())


class WhenAGroupHoldsAnOpenMemberTest(CloseCase):
    def setUp(self):
        super().setUp()
        self.write("posted/groups.tsv", "merged_id\tlead\tdate\n3\t1\t2026-11-10\n")

    def test_names_no_lead_while_a_member_is_open(self):
        self.assertNotIn("Close the posted thread", self.repo.status_ok())

    def test_names_the_lead_once_every_member_is_fixed(self):
        self.write_status({1: ("fixed", "abc"), 2: ("fixed", "abc"), 3: ("fixed", "abc")})
        self.assertIn(
            f"Close the posted thread of 1 fixed finding; see Closing posted threads in the `review` skill.\n   - {self.finding_of(1)}", self.repo.status_ok()
        )


class CreditsInStatusTests(PostQueueCase):
    CREDIT = "- id: 5\n  lens: credit\n  file: a.py\n  line: 1\n  title: Credit 5\n  claim: Guards it.\n"

    def setUp(self):
        super().setUp()
        self.write_merged(*(FINDING.format(n=n) for n in (1, 2, 3, 4)), self.CREDIT)
        self.write_numbers({1: "look", 2: "look", 3: "look", 4: "look", 5: "credit"})
        self.write_instructions({n: ("post", "") for n in (1, 2, 3, 4, 5)})

    def test_a_post_marked_credit_is_queued_to_post(self):
        self.assertIn(f"marked to post, not yet posted or changed since posting: 5\n{self.id_list(1, 2, 3, 4, 5)}", self.repo.status_ok())

    def test_a_credit_is_not_counted_as_a_finding(self):
        self.assertIn("**Findings:** 4 in the report", self.repo.status_ok())

    def test_a_credit_only_post_mark_prompts_to_post(self):
        self.write_instructions({5: ("post", "")})
        self.assertIn('"post the review"', self.repo.status_ok())

    def test_a_posted_credit_is_not_queued(self):
        self.write_posted([(n, "posted", "inline") for n in (1, 2, 3, 4, 5)])
        self.assertNotIn("marked to post", self.repo.status_ok())


class RunNamingCase(BlockersCase):
    LABEL = "20261110-0900-branch"

    def setUp(self):
        super().setUp()
        self.run_dir = paths.run(self.repo.path, self.LABEL)
        self.write_run({1: "look"})
        self.write("report.md", "# Review\n")
        link.link_latest(self.repo.path, self.run_dir)

    def link_reported_run(self, label):
        run = paths.run(self.repo.path, label)
        write_file(os.path.join(run, "report.md"), "# Review\n")
        link.link_latest(self.repo.path, run)


class CurrentRunNamingTests(RunNamingCase):
    def test_the_review_line_names_review_md(self):
        self.assertIn("**Review:** `.clerk-dev/review.md` of branch", self.repo.status_ok())

    def test_the_marking_step_names_review_md(self):
        self.assertIn("Mark the unmarked finding (1) in `.clerk-dev/review.md`.", self.repo.status_ok())

    def test_preflight_names_review_md(self):
        self.assertIn("- Latest run: `.clerk-dev/review.md` of branch", run_ok("preflight", self.repo.path))


class WhenTheLatestRunIsInTheRunsDirectoryTests(RunNamingCase):
    """Merged id 2 is shown first, and merged id 1, shown second, has the id that sorts first."""

    def setUp(self):
        super().setUp()
        self.write_run({1: "fix", 2: "fix"})
        self.write_number_rows([("k3f9xa2", 2, "fix"), ("9bz3e1w", 1, "fix")])

    def test_lists_the_unmarked_findings_by_their_short_ids_and_titles_in_report_order(self):
        self.assertIn("- unmarked in Fix before merging: 2\n  - F-k3f9: Finding 2\n  - F-9bz3: Finding 1\n", self.repo.status_ok())

    def test_blockers_list_the_findings_to_fix_by_their_short_ids_and_titles_in_report_order(self):
        self.assertIn("**Findings to fix before merging:** 2\n- F-k3f9: Finding 2\n- F-9bz3: Finding 1\n", self.blockers())

    def test_lists_the_fixes_in_progress_by_their_short_ids_and_titles_in_report_order(self):
        self.write_status({1: ("in-progress", "a.py"), 2: ("in-progress", "a.py")})
        self.assertIn("- fix in progress (partly fixed or tests failed): 2\n  - F-k3f9: Finding 2\n  - F-9bz3: Finding 1\n", self.repo.status_ok())

    def test_names_the_thread_to_close_by_its_short_id_and_title(self):
        self.write("posted.tsv", POSTED_HEADER + "2\tposted\t\t\tT2\t2\t\ta.py\t1\t1\tRIGHT\tline\t\n")
        self.write_status({2: ("fixed", "abc")})
        self.write(
            "pr/threads.tsv",
            "merged_id\tcomment_id\tthread_id\tstate\toutdated\tcan_resolve\tline\treplies\tdate\tby_viewer\n2\t2\tT2\topen\t0\t1\t1\t\td\t1\n",
        )
        self.assertIn(
            "Close the posted thread of 1 fixed finding; see Closing posted threads in the `review` skill.\n   - F-k3f9: Finding 2", self.repo.status_ok()
        )


class WhenMoreThanTwelveFindingsAreListedTests(RunNamingCase):
    def setUp(self):
        super().setUp()
        self.write_run({mid: "fix" for mid in range(1, 15)})

    def test_the_list_is_cut_after_twelve_with_a_count_of_the_rest(self):
        listed = "".join(f"  - {self.short(self.finding_of(mid))}: Finding {mid}\n" for mid in range(1, 13))
        self.assertIn(f"- unmarked in Fix before merging: 14\n{listed}  - and 2 more\n", self.repo.status_ok())


class WhenALaterRunIsCurrentTests(RunNamingCase):
    def setUp(self):
        super().setUp()
        self.link_reported_run("20261110-1000-branch")

    def test_a_run_given_by_label_is_named_by_its_report(self):
        self.assertIn(f"**Review:** `.clerk-dev/.ledger/runs/{self.LABEL}/report.md` of branch", self.repo.status_ok("--run", self.LABEL))


class WhenAFeatureRunIsLinkedTests(RunNamingCase):
    def setUp(self):
        super().setUp()
        self.link_reported_run(self.LABEL + "-feature")

    def test_the_feature_review_names_review_feature_md(self):
        self.assertIn("**Feature review:** `.clerk-dev/review-feature.md` (the cross-repository check).", self.repo.status_ok())


class NextLinesTests(unittest.TestCase):
    def test_nests_a_steps_ids_under_a_one_digit_number(self):
        self.assertEqual(status.next_lines([status.with_ids("First.", ["F-k3f9"])])[-1], "1. First.\n   - F-k3f9")

    def test_nests_a_steps_ids_under_a_two_digit_number(self):
        steps = ["Earlier."] * 9 + [status.with_ids("Tenth.", ["F-k3f9"])]
        self.assertEqual(status.next_lines(steps)[-1], "10. Tenth.\n    - F-k3f9")


if __name__ == "__main__":
    unittest.main()
