import os
import re
import unittest

from helpers import (
    TempCase,
    build_id,
    deferred_id,
    ledger_entry,
    log_field,
    milestone_id,
    pass_id,
    printed_id,
    record_id,
    ref_id,
    run_ok,
    run_script,
    typed_id,
    write_backlog_item,
    write_feature_md,
    write_file,
    write_log,
    write_record,
)
import build
import config
import deferred_ledger
import ids
import items
import pass_ledger
import paths

BRIEF_BODY = "## Requirements\n\n1. One thing.\n2. Two things.\n3. Three things.\n4. Four things.\n5. Five things.\n"
NO_ID = "names no id of this feature"


class LedgerCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("api", with_origin=False)
        self.repo.git("checkout", "-q", "-b", "feat/x")
        self.root = self.repo.path
        write_feature_md(self.root)
        self.brief = write_record(self.root, "4tn8v2c", "brief", "The brief", body=BRIEF_BODY, at=1)
        self.decision = write_record(self.root, "x7qa4tn", "decision", "Poll", at=2)
        self.plan = write_record(
            self.root,
            "k3f9xa2",
            "plan",
            "The plan",
            body=f"1. Piece one, brief {self.brief}. Done: when built.\n2. Piece two, the second thing. Done: when it is.",
            at=3,
        )

    def handoff(self, entry_id, title, at, requirements="1"):
        return ledger_entry(entry_id, title, at, Brief=self.brief, Requirements=requirements, Model="sonnet medium", Status="handed-off")

    def ledger_ids(self, path):
        with open(path) as f:
            return re.findall(r"(?m)^- \[.\] (\S+)\. ", f.read())

    def detach(self):
        self.repo.git("checkout", "-q", "--detach")

    def lose_the_hub(self):
        write_file(paths.workspace(self.root), f"Hub: gone\n\n| Repo | Worktree |\n| --- | --- |\n| gone | {self.path('removed-hub')} |\n")

    def unlist(self):
        self.unconfigure()
        self.configure()


class NewHandoffTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.entry = self.repo.logged("add", "Wire it", "--brief", self.brief, "--reqs", "1")

    def test_its_id_is_the_repository_the_branch_the_kind_and_a_number(self):
        self.assertRegex(self.entry, rf"^api:feat/x:BUILD-{ids.NUMBER}$")

    def test_it_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.repo.field(self.entry, "Created")))

    def test_its_brief_is_the_briefs_id(self):
        self.assertEqual(self.repo.field(self.entry, "Brief"), self.brief)

    def test_the_next_handoff_takes_another_number(self):
        self.assertNotEqual(self.repo.logged("add", "Render it", "--brief", self.brief, "--reqs", "2"), self.entry)


class EveryCommandThatMakesAnEntryTests(LedgerCase):
    def kind_made(self, *args):
        return ids.parse(self.repo.logged(*args)).kind

    def test_built_makes_a_handoff(self):
        self.assertEqual(self.kind_made("built", self.decision, "--commit", "HEAD"), ids.BUILD)

    def test_drop_makes_a_handoff(self):
        self.assertEqual(self.kind_made("drop", "--brief", self.brief, "--reqs", "5", "--why", "moved"), ids.BUILD)

    def test_milestone_makes_a_milestone(self):
        self.assertEqual(self.kind_made("milestone", "--step", ref_id(self.plan, 1), "--passes", "prep"), ids.MILE)

    def created_of(self, *args):
        return self.repo.field(self.repo.logged(*args), "Created")

    def test_built_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.created_of("built", self.decision, "--commit", "HEAD")))

    def test_drop_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.created_of("drop", "--brief", self.brief, "--reqs", "5", "--why", "moved")))

    def test_milestone_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.created_of("milestone", "--step", ref_id(self.plan, 1), "--passes", "prep")))


class NewMilestoneTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.milestone = self.repo.logged("milestone", "--step", "plan-k3f9.1", "--passes", "prep")

    def test_its_plan_is_the_plans_id_and_the_step(self):
        self.assertEqual(self.repo.field(self.milestone, "Plan"), f"{self.plan}.1")

    def test_its_brief_is_the_id_the_step_names(self):
        self.assertEqual(self.repo.field(self.milestone, "Brief"), self.brief)

    def test_it_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.repo.field(self.milestone, "Created")))


class WhenTheMilestonesStepCitesARequirementOfTheBriefTests(LedgerCase):
    def setUp(self):
        super().setUp()
        write_record(self.root, "m8n2p4q", "plan", "Second plan", body="1. Core harness, brief BRIEF-4tn8.3 to .5. Done: tests pass.", at=4)
        self.milestone = self.repo.logged("milestone", "--step", "plan-m8n2.1", "--passes", "prep")

    def test_its_brief_is_the_brief_of_the_requirement(self):
        self.assertEqual(self.repo.field(self.milestone, "Brief"), self.brief)


class InAnotherWorktreeOfTheFeatureTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.other = self.path("other")
        self.repo.git("worktree", "add", "-q", "-b", "feat/y", self.other)
        write_file(paths.workspace(self.other), f"Hub: {self.root}\n")
        self.entry = printed_id(run_ok("build", "add", self.other, "Render it", "--brief", "brief-4tn8", "--reqs", "1"))

    def test_the_entry_is_written_under_the_worktrees_own_branch(self):
        self.assertTrue(self.entry.startswith("api:feat/y:BUILD-"), self.entry)

    def test_its_brief_keeps_the_hubs_branch(self):
        self.assertEqual(log_field(self.other, self.entry, "Brief"), self.brief)


class BuildCommandsWithNoBranchCase(LedgerCase):
    def setUp(self):
        super().setUp()
        self.entry = self.repo.logged("add", "Wire it", "--brief", self.brief, "--reqs", "1")
        self.before = self.repo.log_text()

    def assertRefused(self, refusal, *args):
        self.assertEqual(self.repo.build(*args), (1, refusal))
        self.assertEqual(self.repo.log_text(), self.before)

    def assertMakingAnEntryIsRefused(self, refusal_of):
        commands = {
            ids.BUILD: (
                ("add", "More", "--brief", self.brief, "--reqs", "2"),
                ("built", self.decision, "--commit", "HEAD"),
                ("drop", "--brief", self.brief, "--reqs", "5", "--why", "moved"),
            ),
            ids.MILE: (("milestone", "--step", ref_id(self.plan, 1), "--passes", "prep"),),
        }
        for kind, made_by in commands.items():
            for args in made_by:
                with self.subTest(command=args[0]):
                    self.assertRefused(refusal_of(kind), *args)

    def assertStillLands(self):
        self.repo.build_ok("done", self.entry, "--commit", "HEAD")
        self.assertEqual(self.repo.field(self.entry, "Status"), "done")


class BuildOnADetachedHeadTests(BuildCommandsWithNoBranchCase):
    def setUp(self):
        super().setUp()
        self.detach()

    def test_every_command_that_makes_an_entry_is_refused_and_writes_nothing(self):
        self.assertMakingAnEntryIsRefused(lambda kind: ids.DETACHED_REFUSAL.format(kind=kind))

    def test_done_still_lands_the_handoff(self):
        self.assertStillLands()

    def test_list_still_reads_the_log(self):
        self.assertTrue(self.repo.build_ok("list").startswith(self.entry))


class BuildWithNoConfigRowTests(BuildCommandsWithNoBranchCase):
    def setUp(self):
        super().setUp()
        self.unlist()

    def test_every_command_that_makes_an_entry_is_refused_and_writes_nothing(self):
        self.assertMakingAnEntryIsRefused(lambda kind: config.UNLISTED.format(worktree=self.root, config=self.config_file))

    def test_done_still_lands_the_handoff(self):
        self.assertStillLands()


class TypedEntryCase(LedgerCase):
    def setUp(self):
        super().setUp()
        self.wire, self.milestone = build_id("9bz3e1w"), milestone_id("3hd8w2k")
        write_log(self.root, self.handoff(self.wire, "Wire it", 1) + ledger_entry(self.milestone, "Piece one", 3, Brief=self.brief, Passes="prep, tests"))


class FindingAnEntryTests(TypedEntryCase):
    def test_any_typed_form_of_its_id_finds_it(self):
        for text in ("9bz3", "build-9bz3", "BUILD9bz3e1w", self.wire):
            with self.subTest(text=text):
                self.assertEqual(self.repo.build_ok("note", text, "next"), f"{self.wire} note set")

    def test_a_number_alone_is_read_as_the_start_of_an_entrys_number(self):
        self.assertEqual(self.repo.build_ok("skip", "3hd8", "tests", "--why", "covered"), f"{self.milestone}: tests skipped")

    def test_a_milestone_is_found_by_its_kind(self):
        self.assertEqual(self.repo.build_ok("skip", "mile-3hd8", "tests", "--why", "covered"), f"{self.milestone}: tests skipped")

    def test_every_command_that_takes_an_entry_reads_typed_text(self):
        for command, *rest in (("stop", "--question", "Which store?"), ("resend",), ("note", "next"), ("abandon",)):
            with self.subTest(command=command):
                self.assertTrue(self.repo.build_ok(command, "build-9bz3", *rest).startswith(f"{self.wire} "))

    def test_done_and_relink_read_typed_text(self):
        commit = self.repo.commit("feat: wire it")
        self.repo.build_ok("done", "9bz3", "--commit", commit)
        self.assertEqual(self.repo.build_ok("relink", "build9bz3", "--commit", commit), f"{self.wire} re-linked to {commit}")


class RefusingAnEntryTests(TypedEntryCase):
    def setUp(self):
        super().setUp()
        self.twin = build_id("9bz3000")
        write_log(self.root, self.repo.log_text() + self.handoff(self.twin, "Wire it again", 4))

    def refused(self, text):
        before = self.repo.log_text()
        code, out = self.repo.build("note", text, "next")
        self.assertEqual((code, self.repo.log_text()), (1, before))
        return out

    def test_text_that_names_several_entries_lists_their_ids(self):
        self.assertIn(f"9bz3 names more than one id; give one of them: {self.twin} or {self.wire}", self.refused("9bz3"))

    def test_text_that_names_an_id_of_another_kind_names_no_entry(self):
        self.assertIn(f"pass-9bz3 {NO_ID}", self.refused("pass-9bz3"))

    def test_a_whole_id_the_log_does_not_hold_is_not_found(self):
        missing = build_id("zzzzzzz")
        self.assertEqual(self.refused(missing), f"{missing} not found")


class TypedRecordArgumentTests(LedgerCase):
    def test_brief_takes_a_brief_typed_in_any_form(self):
        for text in ("4tn8", "brief4tn8", "Brief-4TN8V2C", self.brief):
            with self.subTest(text=text):
                self.assertIn(f"handed off: {self.brief} requirements 1", self.repo.build_ok("add", "Wire it", "--brief", text, "--reqs", "1"))

    def test_brief_refuses_a_record_of_another_kind(self):
        code, out = self.repo.build("add", "Wire it", "--brief", "dec-x7qa", "--reqs", "1")
        self.assertIn(f"dec-x7qa {NO_ID}", out)
        self.assertFalse(os.path.exists(paths.build_log(self.root)))

    def test_built_takes_a_decision(self):
        self.assertIn(f"built: {self.decision} in", self.repo.build_ok("built", "dec-x7qa", "--commit", "HEAD"))

    def test_built_takes_a_plan_step(self):
        self.assertIn(f"built: {self.plan}.2 in", self.repo.build_ok("built", "PLAN-k3f9.2", "--commit", "HEAD"))

    def test_built_takes_a_brief(self):
        self.assertIn(f"built: {self.brief} in", self.repo.build_ok("built", "4tn8", "--commit", "HEAD"))

    def test_milestone_takes_a_plan_step(self):
        self.assertIn(f"planned from {self.plan}.1: prep", self.repo.build_ok("milestone", "--step", "k3f9.1", "--passes", "prep"))

    def test_built_refuses_a_record_of_a_kind_it_does_not_name(self):
        guidance = write_record(self.root, "g7h2k9m", "guidance", "Small", at=4)
        code, out = self.repo.build("built", guidance, "--commit", "HEAD")
        self.assertEqual((code, NO_ID in out, os.path.exists(paths.build_log(self.root))), (1, True, False), out)

    def test_milestone_refuses_a_plan_without_a_step(self):
        self.assertIn(f"{self.plan} is not a plan step", self.repo.build("milestone", "--step", "plan-k3f9", "--passes", "prep")[1])

    def test_milestone_refuses_a_part_of_a_record_that_is_not_a_plan(self):
        self.assertIn(f"brief-4tn8.1 {NO_ID}", self.repo.build("milestone", "--step", "brief-4tn8.1", "--passes", "prep")[1])


class RequirementNumbersTests(LedgerCase):
    def handed_off(self, reqs):
        return self.repo.field(self.repo.logged("add", "Wire it", "--brief", self.brief, "--reqs", reqs), "Requirements")

    def refused(self, reqs):
        code, out = self.repo.build("add", "Wire it", "--brief", self.brief, "--reqs", reqs)
        self.assertEqual((code, os.path.exists(paths.build_log(self.root))), (1, False), out)
        return out

    def test_reads_numbers(self):
        self.assertEqual(self.handed_off("5,4"), "4, 5")

    def test_reads_typed_text_that_names_a_requirement_of_the_brief(self):
        self.assertEqual(self.handed_off(f"4, BRIEF-4tn8.5, {self.brief}.2"), "2, 4, 5")

    def test_never_reads_a_digit_inside_an_ids_number(self):
        self.assertIn("'brief-4tn8' is not a requirement", self.refused("brief-4tn8"))

    def test_refuses_a_part_of_another_record(self):
        self.assertIn("'dec-x7qa.1' is not a requirement", self.refused("dec-x7qa.1"))

    def test_refuses_a_requirement_of_another_brief(self):
        other = write_record(self.root, "4tn9000", "brief", "Another brief", body=BRIEF_BODY, at=4)
        self.assertIn(f"'{other}.1' is not a requirement", self.refused(f"{other}.1"))

    def test_refuses_any_other_text(self):
        self.assertIn("'four' is not a requirement", self.refused("four"))

    def test_refuses_a_digit_that_is_not_a_decimal_number(self):
        self.assertIn("'\u00b2' is not a requirement", self.refused("\u00b2"))


class CoveredRequirementsTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.entry = self.repo.logged("add", "Wire it", "--brief", self.brief, "--reqs", "4,5")
        self.commit = self.repo.commit("feat: wire it")

    def covered(self, text):
        self.repo.build_ok("done", self.entry, "--commit", self.commit, "--covered", text)
        return self.repo.field(self.entry, "Requirements")

    def test_reads_a_requirement_typed_as_its_id(self):
        self.assertEqual(self.covered(f"{self.brief}.4:done,brief-4tn8.5:partial: no retry yet"), "4 done, 5 partial (no retry yet)")

    def test_keeps_a_note_that_holds_a_comma_and_a_colon(self):
        self.assertEqual(self.covered("4:partial: no retry, yet: later"), "4 partial (no retry, yet: later), 5 done")

    def test_keeps_a_note_that_holds_a_comma_and_a_word_marked_done(self):
        self.assertEqual(self.covered("4:partial: retry missing, backoff: done"), "4 partial (retry missing, backoff: done), 5 done")

    def test_refuses_text_that_names_no_requirement_and_leaves_the_handoff_open(self):
        code, out = self.repo.build("done", self.entry, "--commit", self.commit, "--covered", "dec-x7qa.4:done")
        self.assertIn("'dec-x7qa.4' is not a requirement", out)
        self.assertEqual(self.repo.field(self.entry, "Status"), "handed-off")


class EntryOrderTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.made_first, self.made_second = build_id("zzzzzzz"), build_id("0000000")
        write_log(self.root, self.handoff(self.made_second, "Made second", 2) + self.handoff(self.made_first, "Made first", 1))

    def test_entries_read_in_the_order_they_were_made_whatever_their_place_in_the_file(self):
        self.assertEqual([line.split()[0] for line in self.repo.build_ok("list").splitlines()], [self.made_first, self.made_second])

    def test_a_write_keeps_that_order(self):
        self.repo.build_ok("note", self.made_second, "next")
        self.assertEqual(self.ledger_ids(paths.build_log(self.root)), [self.made_first, self.made_second])

    def test_entries_made_in_the_same_millisecond_read_by_id(self):
        later_id, earlier_id = build_id("bbbbbbb"), build_id("aaaaaaa")
        write_log(self.root, self.handoff(later_id, "Later id", 1) + self.handoff(earlier_id, "Earlier id", 1))
        self.assertEqual([entry["id"] for entry in build.read(paths.build_log(self.root))], [earlier_id, later_id])


class WhenAnEntryHasNoOrderTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.entry = build_id(1)

    def refusal(self, *field_lines):
        self.text = f"- [ ] {self.entry}. Wire it\n" + "".join(f"  - {line}\n" for line in field_lines)
        write_log(self.root, self.text)
        code, out = self.repo.build("note", self.entry, "next")
        self.assertEqual((code, self.repo.log_text()), (1, self.text))
        return out

    def test_an_entry_with_no_created_time_stops_the_read_naming_the_file_and_the_entry(self):
        self.assertIn(f"{paths.build_log(self.root)}: {self.entry} has no Created time", self.refusal("Status: handed-off"))

    def test_a_pass_with_no_created_time_stops_the_read_naming_the_file_and_the_pass(self):
        entry = pass_id(1)
        write_file(paths.passes(self.root), f"- [ ] {entry}. edge-cases\n  - Status: open\n")
        code, out = run_script("passes", "list", self.root)
        self.assertEqual((code, out.startswith(f"{paths.passes(self.root)}: {entry} has no Created time")), (1, True), out)

    def test_a_created_time_in_another_form_stops_the_read(self):
        for written in ("2026-12-01", "2026-12-01T00:00:03Z"):
            with self.subTest(written=written):
                self.assertIn(f"{self.entry} has no Created time", self.refusal("Status: handed-off", f"Created: {written}"))


class WhenTwoEntriesShareAnIdTests(LedgerCase):
    def assertStopsOnTheRepeatedId(self, path, entry_id, *command):
        code, out = command[0](*command[1:])
        self.assertEqual((code, out.startswith(f"{path}: {entry_id} is the id of more than one entry")), (1, True), out)

    def test_the_build_log_stops_the_read_and_writes_nothing(self):
        entry = build_id(1)
        text = ledger_entry(entry, "One", 1, Status="handed-off") + ledger_entry(entry, "Two", 2, Status="handed-off")
        write_log(self.root, text)
        self.assertStopsOnTheRepeatedId(paths.build_log(self.root), entry, self.repo.build, "note", entry, "next")
        self.assertEqual(self.repo.log_text(), text)

    def test_the_deferred_list_stops_the_read(self):
        item = deferred_id(1)
        write_file(paths.deferred(self.root), ledger_entry(item, "One.", 1, Status="open") + ledger_entry(item, "Two.", 2, Status="open"))
        self.assertStopsOnTheRepeatedId(paths.deferred(self.root), item, run_script, "deferred", "list", self.root)


class WhenTwoRecordFilesShareAnIdTests(LedgerCase):
    def test_a_command_that_finds_the_record_refuses_and_names_the_id(self):
        write_record(self.root, "x7qa4tn", "decision", "Poll again", at=9)
        code, out = run_script("records", "path", self.root, "dec-x7qa")
        self.assertEqual((code, f"{self.decision} is the id of more than one entry" in out), (1, True), out)


class WhenAnEntrysIdIsNotCanonicalTests(LedgerCase):
    def test_the_build_log_stops_the_read_with_its_line(self):
        write_log(self.root, "- [ ] BUILD-3. Wire it\n  - Status: handed-off\n")
        self.assertIn("unrecognized line before the first entry: '- [ ] BUILD-3. Wire it'", self.repo.build("list")[1])

    def test_the_pass_log_stops_the_read_with_its_line(self):
        write_file(paths.passes(self.root), "- [ ] PASS-3. edge-cases\n  - Status: open\n")
        self.assertIn("unrecognized line before the first pass: '- [ ] PASS-3. edge-cases'", run_script("passes", "list", self.root)[1])


class ProgressOrderTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.made_earlier = write_record(self.root, "zzzzzzz", "brief", "Made earlier", body=BRIEF_BODY, at=0)
        self.not_held = record_id("brief", "0000000")
        briefs = (self.not_held, self.brief, self.made_earlier)
        write_log(
            self.root,
            "".join(ledger_entry(build_id(at), "Piece", at, Brief=brief, Requirements="1", Status="handed-off") for at, brief in enumerate(briefs, 1)),
        )

    def test_briefs_come_in_order_and_one_the_hub_does_not_hold_comes_last(self):
        rows = build.progress(self.root, build.read(paths.build_log(self.root)))
        self.assertEqual([row.spec for row in rows], [self.made_earlier, self.brief, self.not_held])


class LatestPassOfAFocusTests(LedgerCase):
    def setUp(self):
        super().setUp()
        self.made_last = pass_id("0000000")
        title = f"tests on {self.brief}"
        write_file(
            paths.passes(self.root),
            ledger_entry(self.made_last, title, 2, Piece=self.brief, Status="open")
            + ledger_entry(pass_id("zzzzzzz"), title, 1, Piece=self.brief, Status="abandoned"),
        )

    def test_it_is_the_one_made_last_whatever_its_place_in_the_file(self):
        self.assertEqual(build.pass_states(self.root, self.brief)["tests"]["id"], self.made_last)


class PassCase(LedgerCase):
    def passes(self, cmd, *args):
        return run_ok("passes", cmd, self.root, *args)

    def refused(self, cmd, *args):
        code, out = run_script("passes", cmd, self.root, *args)
        self.assertNotEqual(code, 0, out)
        return out

    def log_text(self):
        with open(paths.passes(self.root)) as f:
            return f.read()

    def only_pass(self):
        [entry] = pass_ledger.read(paths.passes(self.root))
        return entry


class StartingAPassTests(PassCase):
    def setUp(self):
        super().setUp()
        self.pass_id = printed_id(self.passes("start", "edge-cases", "--lenses", "edge-cases", "--piece", "brief-4tn8"))

    def test_its_id_is_the_repository_the_branch_the_kind_and_a_number(self):
        self.assertRegex(self.pass_id, rf"^api:feat/x:PASS-{ids.NUMBER}$")

    def test_it_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.only_pass()["f"]["Created"]))

    def test_a_piece_that_names_a_record_is_stored_as_its_id(self):
        self.assertEqual(self.only_pass()["f"]["Piece"], self.brief)

    def test_its_title_cites_the_piece_by_its_id(self):
        self.assertEqual(self.only_pass()["title"], f"edge-cases on {self.brief}")


class PieceTextTests(PassCase):
    def test_text_that_names_a_backlog_item_is_stored_as_its_id(self):
        item = write_backlog_item(self.root, "m4bq7rt")
        self.passes("start", "edge-cases", "--lenses", "edge-cases", "--piece", typed_id(item))
        self.assertEqual(self.only_pass()["f"]["Piece"], item)

    def test_text_that_names_no_id_is_stored_as_typed(self):
        self.passes("start", "edge-cases", "--lenses", "edge-cases", "--piece", "the export job")
        self.assertEqual(self.only_pass()["f"]["Piece"], "the export job")

    def test_text_that_names_several_ids_is_refused_and_no_pass_is_written(self):
        other = write_record(self.root, "4tn8000", "brief", "Another brief", at=4)
        self.assertIn(f"{other} or {self.brief}", self.refused("start", "edge-cases", "--lenses", "edge-cases", "--piece", "brief-4tn8"))
        self.assertFalse(os.path.exists(paths.passes(self.root)))


class PieceTextWhenTheHubIsGoneTests(PassCase):
    def setUp(self):
        super().setUp()
        self.lose_the_hub()

    def test_text_that_names_no_id_is_stored_as_typed(self):
        self.passes("start", "edge-cases", "--lenses", "edge-cases", "--piece", "the export job")
        self.assertEqual(self.only_pass()["f"]["Piece"], "the export job")


class TypedPassTests(PassCase):
    def setUp(self):
        super().setUp()
        self.edge_cases, self.tests = pass_id("7qm2c0d"), pass_id("7qm3000")
        write_file(
            paths.passes(self.root),
            ledger_entry(self.edge_cases, "edge-cases", 1, Status="open", Start="1a2b3c4") + ledger_entry(self.tests, "tests", 2, Status="abandoned"),
        )

    def test_any_typed_form_of_its_id_finds_a_pass(self):
        for text in ("7qm2", "pass-7qm2", "PASS7qm2c0d", self.edge_cases):
            with self.subTest(text=text):
                self.assertEqual(self.passes("note", text, "next"), f"{self.edge_cases} note set")

    def test_every_command_that_takes_a_pass_reads_typed_text(self):
        for command, *rest in (("item", "do it"), ("done", "1"), ("note", "next"), ("abandon",)):
            with self.subTest(command=command):
                self.assertTrue(self.passes(command, "pass-7qm2", *rest).startswith(f"{self.edge_cases} "))

    def test_show_prints_the_pass_typed_text_names(self):
        self.assertTrue(self.passes("show", "7qm3").startswith("tests\n"))

    def test_text_that_names_several_passes_lists_their_ids_and_writes_nothing(self):
        twin = pass_id("7qm2000")
        write_file(paths.passes(self.root), self.log_text() + ledger_entry(twin, "edge-cases again", 3, Status="abandoned"))
        before = self.log_text()
        self.assertIn(f"{twin} or {self.edge_cases}", self.refused("note", "pass-7qm2", "next"))
        self.assertEqual(self.log_text(), before)


class WhenABranchHoldsPatternCharactersTests(PassCase):
    def test_show_prints_the_pass_named_and_no_other(self):
        named = ids.worktree_id("api", "feat/a.b+c", ids.PASS, "7qm2c0d")
        other = ids.worktree_id("api", "feat/aXbbc", ids.PASS, "7qm2c0d")
        write_file(paths.passes(self.root), ledger_entry(other, "the other", 1, Status="open") + ledger_entry(named, "the one named", 2, Status="open"))
        self.assertTrue(self.passes("show", named).startswith("the one named\n"))


class PassesOnADetachedHeadTests(PassCase):
    def setUp(self):
        super().setUp()
        self.open = printed_id(self.passes("start", "edge-cases", "--lenses", "edge-cases"))
        self.before = self.log_text()
        self.detach()

    def test_start_is_refused_and_writes_nothing(self):
        self.assertEqual(run_script("passes", "start", self.root, "tests", "--lenses", "tests"), (1, ids.DETACHED_REFUSAL.format(kind=ids.PASS)))
        self.assertEqual(self.log_text(), self.before)

    def test_end_still_ends_the_pass(self):
        self.assertTrue(self.passes("end", self.open).startswith(f"{self.open} ended"))

    def test_list_still_reads_the_log(self):
        self.assertTrue(self.passes("list").startswith(self.open))


class PassesWithNoConfigRowTests(PassCase):
    def setUp(self):
        super().setUp()
        self.open = printed_id(self.passes("start", "edge-cases", "--lenses", "edge-cases"))
        self.before = self.log_text()
        self.unlist()

    def test_start_is_refused_and_writes_nothing(self):
        self.assertEqual(
            run_script("passes", "start", self.root, "tests", "--lenses", "tests"), (1, config.UNLISTED.format(worktree=self.root, config=self.config_file))
        )
        self.assertEqual(self.log_text(), self.before)

    def test_end_still_ends_the_pass(self):
        self.assertTrue(self.passes("end", self.open).startswith(f"{self.open} ended"))


class DeferredCase(LedgerCase):
    def deferred(self, cmd, *args):
        return run_ok("deferred", cmd, self.root, *args)

    def add_args(self, source):
        return ("add", self.root, "The retry has no backoff", "--from", source, "--path", "retries at once", "--open", "a backoff")

    def add(self, source):
        return printed_id(run_ok("deferred", *self.add_args(source)))

    def deferred_text(self):
        with open(paths.deferred(self.root)) as f:
            return f.read()

    def only_item(self):
        [item] = deferred_ledger.read(paths.deferred(self.root))
        return item

    def write_passes(self, *numbers):
        write_file(paths.passes(self.root), "".join(ledger_entry(pass_id(number), "edge-cases", at, Status="abandoned") for at, number in enumerate(numbers)))


class AddingADeferredItemTests(DeferredCase):
    def setUp(self):
        super().setUp()
        self.write_passes("7qm2c0d")
        self.item_id = self.add("PASS-7qm2.1")

    def test_its_id_is_the_repository_the_branch_the_kind_and_a_number(self):
        self.assertRegex(self.item_id, rf"^api:feat/x:DEFER-{ids.NUMBER}$")

    def test_it_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.only_item()["fields"]["Created"]))

    def test_a_source_that_names_a_part_is_stored_as_its_parents_id_and_the_part(self):
        self.assertEqual(self.only_item()["fields"]["From"], f"{pass_id('7qm2c0d')}.1")


class AddingADeferredItemWithAnInstructionTests(DeferredCase):
    def test_the_note_is_kept_with_the_instruction(self):
        run_ok("deferred", *self.add_args("this session"), "--instruction", "Discuss", "--note", "left as its siblings are")
        self.assertEqual(self.only_item()["fields"]["Instruction"], "Discuss: left as its siblings are")


class DeferredSourceTests(DeferredCase):
    def test_text_that_names_no_id_is_stored_as_typed(self):
        self.add("this session")
        self.assertEqual(self.only_item()["fields"]["From"], "this session")

    def test_text_that_names_several_ids_is_refused_and_no_item_is_written(self):
        self.write_passes("7qm2c0d", "7qm2000")
        code, out = run_script("deferred", *self.add_args("pass-7qm2"))
        self.assertIn(f"{pass_id('7qm2000')} or {pass_id('7qm2c0d')}", out)
        self.assertFalse(os.path.exists(paths.deferred(self.root)))


class DeferredSourceWhenTheHubIsGoneTests(DeferredCase):
    def setUp(self):
        super().setUp()
        self.lose_the_hub()

    def test_text_that_names_no_id_is_stored_as_typed(self):
        self.add("this session")
        self.assertEqual(self.only_item()["fields"]["From"], "this session")


class TypedDeferredItemCase(DeferredCase):
    def setUp(self):
        super().setUp()
        self.made_second, self.made_first = deferred_id("5s2pd9y"), deferred_id("zzzzzzz")
        write_file(
            paths.deferred(self.root),
            "".join(
                ledger_entry(item_id, "The retry has no backoff.", at, From="this session", Path="none", Open="all", Status="open")
                for item_id, at in ((self.made_second, 2), (self.made_first, 1))
            ),
        )


class TypedDeferredItemTests(TypedDeferredItemCase):
    def test_close_takes_typed_text_and_prints_the_id(self):
        self.assertEqual(self.deferred("close", "defer-5s2p"), f"{self.made_second} closed (fixed)")

    def test_reopen_takes_typed_text_and_prints_the_id(self):
        self.deferred("close", self.made_second)
        self.assertEqual(self.deferred("reopen", "5s2p"), f"{self.made_second} reopened")

    def test_set_takes_typed_text_and_prints_the_id(self):
        self.assertEqual(self.deferred("set", "DEFER5s2pd9y", "Refine"), f"{self.made_second}: Refine")

    def test_items_py_finds_a_deferred_item_the_same_way(self):
        self.assertEqual(run_ok("items", "set", paths.deferred(self.root), "defer-5s2p", "Defer"), f"{self.made_second}: Defer; open")

    def test_the_items_read_in_the_order_they_were_made(self):
        self.assertEqual([item["id"] for item in deferred_ledger.read(paths.deferred(self.root))], [self.made_first, self.made_second])

    def test_a_write_keeps_that_order(self):
        self.deferred("close", self.made_second)
        self.assertEqual(self.ledger_ids(paths.deferred(self.root)), [self.made_first, self.made_second])


class SeveralDeferredItemsTests(DeferredCase):
    def test_text_that_names_several_items_lists_their_ids_and_changes_none(self):
        first, second = deferred_id("5s2pd9y"), deferred_id("5s2p000")
        text = "".join(
            ledger_entry(item_id, "A gap.", at, From="this session", Path="none", Open="all", Status="open") for item_id, at in ((first, 1), (second, 2))
        )
        write_file(paths.deferred(self.root), text)
        code, out = run_script("deferred", "close", self.root, "defer-5s2p")
        self.assertEqual((code, f"{second} or {first}" in out), (1, True), out)
        self.assertEqual(self.deferred_text(), text)


class WhenADeferredItemHasNoCreatedTimeTests(DeferredCase):
    def test_the_read_stops_naming_the_file_and_the_item(self):
        item_id = deferred_id(1)
        write_file(paths.deferred(self.root), f"- [ ] {item_id}. A gap.\n  - From: this session\n  - Status: open\n")
        code, out = run_script("deferred", "list", self.root)
        self.assertEqual((code, out.startswith(f"{paths.deferred(self.root)}: {item_id} has no Created time")), (1, True), out)


class WhenADeferredItemHasAnOlderIdTests(DeferredCase):
    def setUp(self):
        super().setUp()
        self.text = "- [ ] DEFER-3. A gap.\n  - Status: open\n"
        write_file(paths.deferred(self.root), self.text)

    def test_the_read_stops_with_the_line_instead_of_dropping_the_item(self):
        code, out = run_script("deferred", "list", self.root)
        self.assertEqual((code, out.startswith(f"{paths.deferred(self.root)}:1: '- [ ] DEFER-3. A gap.' has no item id")), (1, True), out)

    def test_a_command_that_writes_leaves_the_file_as_it_was(self):
        self.assertEqual(run_script("deferred", "close", self.root, "3")[0], 1)
        self.assertEqual(self.deferred_text(), self.text)


class WhenItemsPyEditsADeferredListTests(DeferredCase):
    def setUp(self):
        super().setUp()
        self.path = paths.deferred(self.root)
        self.first = deferred_id("5s2pd9y")

    def test_a_line_it_cannot_read_stops_the_edit_and_the_file_stays(self):
        text = f"- [ ] {self.first}. One.\n  - Created: {ids.created()}\n\n- [ ] DEFER-3. Old gap.\n"
        write_file(self.path, text)
        code, out = run_script("items", "status", self.path, self.first, "fixed", "--ref", "abc")
        self.assertEqual((code, "has no item id" in out), (1, True), out)
        with open(self.path) as f:
            self.assertEqual(f.read(), text)

    def test_a_repeated_id_is_refused_without_naming_record_files(self):
        write_file(self.path, ledger_entry(self.first, "One.", 1, Status="open") + ledger_entry(self.first, "Two.", 2, Status="open"))
        code, out = run_script("items", "status", self.path, "5s2p", "fixed")
        self.assertEqual((code, "more than one entry" in out, "records.py" in out), (1, True, False), out)


class WhenADeferredItemsTitleWrappedToTheNextLineTests(DeferredCase):
    def test_the_item_reads_with_its_title(self):
        item_id = deferred_id("7abcdef")
        write_file(paths.deferred(self.root), f"- [ ] {item_id}.\n  Gap.\n  - Created: {ids.created()}\n  - Status: open\n")
        self.assertIn(f" {item_id}. Gap.", self.deferred("list"))


class DeferredOnADetachedHeadTests(TypedDeferredItemCase):
    def setUp(self):
        super().setUp()
        self.detach()

    def test_add_is_refused_and_writes_nothing(self):
        before = self.deferred_text()
        self.assertEqual(run_script("deferred", *self.add_args("this session")), (1, ids.DETACHED_REFUSAL.format(kind=ids.DEFER)))
        self.assertEqual(self.deferred_text(), before)

    def test_close_still_closes_the_item(self):
        self.assertEqual(self.deferred("close", self.made_first), f"{self.made_first} closed (fixed)")

    def test_list_still_reads_the_list(self):
        self.assertIn(f" {self.made_first}. ", self.deferred("list"))


class DeferredWithNoConfigRowTests(TypedDeferredItemCase):
    def setUp(self):
        super().setUp()
        self.unlist()

    def test_add_is_refused_and_writes_nothing(self):
        before = self.deferred_text()
        self.assertEqual(run_script("deferred", *self.add_args("this session")), (1, config.UNLISTED.format(worktree=self.root, config=self.config_file)))
        self.assertEqual(self.deferred_text(), before)

    def test_close_still_closes_the_item(self):
        self.assertEqual(self.deferred("close", self.made_first), f"{self.made_first} closed (fixed)")


class QuestionFileTests(TempCase):
    def setUp(self):
        super().setUp()
        self.check = self.path("checks/BRIEF-4tn8v2c.CHECK-1.md")
        write_file(self.check, "# Design check\n\nChecked 2026-12-01: the brief.\n\n- [ ] Q-1. Which store?\n- [ ] Q-3. Which name?\n")

    def test_a_question_is_found_by_any_typed_form_of_its_number(self):
        for text in ("Q-3", "q3", "3"):
            with self.subTest(text=text):
                self.assertEqual(run_ok("items", "set", self.check, text, "Discuss"), "Q-3: Discuss; open")

    def test_a_question_the_file_does_not_hold_is_not_found(self):
        self.assertEqual(run_script("items", "set", self.check, "q2", "Discuss"), (1, "q2 not found"))


class ItemLineTests(TempCase):
    def ids_read(self, *lines):
        path = self.path("items.md")
        write_file(path, "".join(f"- [ ] {line}\n" for line in lines))
        return [item["id"] for item in items.read(path)]

    def test_reads_a_line_whose_id_is_canonical_or_a_question(self):
        self.assertEqual(self.ids_read(f"{deferred_id(1)}. A gap.", "Q-2. Which name?"), [deferred_id(1), "Q-2"])

    def test_refuses_a_line_in_an_older_form(self):
        for line in ("Q3. Which name?", "DEFER-3. A gap.", "D3. An older gap."):
            with self.subTest(line=line), self.assertRaises(SystemExit):
                self.ids_read(line)


if __name__ == "__main__":
    unittest.main()
