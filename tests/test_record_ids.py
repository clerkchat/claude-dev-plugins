import os
import re
import unittest

from helpers import (
    StartsFromTemplate,
    TempCase,
    build_id,
    check_id,
    check_path,
    created,
    deferred_id,
    exit_message,
    feature_md_link,
    finding_id,
    ledger_entry,
    merged_md,
    milestone_id,
    pass_id,
    question_id,
    read_feature_md,
    record_id,
    ref_id,
    run_ok,
    run_script,
    typed_id,
    write_backlog_item,
    write_check,
    write_file,
    write_finding_rows,
    write_log,
    write_record,
    write_survey,
    write_workspace,
)
import build
import guidance
import ids
import items
import loading
import markdown_text
import pass_ledger
import paths
import record_files, records
from markdown_text import table_rows

BRIEF_BODY = "## Requirements\n\n1. One thing.\n2. Two things.\n"
CHECK = "# Design check\n\nChecked 2026-12-01: {record}.\n\n- [ ] Q-1. Which store holds it?\n  - Weight: settle-first\n"
SURVEY = "# Survey: src/export\n\nSurveyed 2026-12-01: src/export. For: none. Lenses: naming.\n"
NO_ID = "names no id of this feature"


class HubCase(StartsFromTemplate, TempCase):
    def build_template(self):
        self.repo = self.registered_repo("api", with_origin=False)
        self.repo.git("checkout", "-q", "-b", "feat/x")
        self.root = self.repo.path
        run_ok("records", "start", self.root, "Export")

    def records(self, cmd, *args):
        return run_ok("records", cmd, self.root, *args)

    def refused(self, cmd, *args):
        code, out = run_script("records", cmd, self.root, *args)
        self.assertNotEqual(code, 0, out)
        return out

    def listed(self):
        return [record["id"] for record in record_files.records(self.root)]

    def field(self, record, name):
        return record_files.find(self.root, record).get(name)


class NewRecordTests(HubCase):
    def setUp(self):
        super().setUp()
        self.new_id, self.file = self.records("new", "decision", "Poll export status").split()[:2]
        self.meta, self.body = markdown_text.parse(self.file)

    def test_its_id_is_the_hubs_branch_the_kind_and_a_number(self):
        self.assertRegex(self.new_id, rf"^:feat/x:DEC-{ids.NUMBER}$")

    def test_the_header_holds_the_id(self):
        self.assertEqual(self.meta["id"], self.new_id)

    def test_the_header_holds_the_time_it_was_made(self):
        self.assertTrue(ids.is_created(self.meta["created"]), self.meta)

    def test_the_file_is_named_after_the_ids_local_name(self):
        self.assertEqual(os.path.basename(self.file), f"{ids.local(self.new_id)}-decision-poll-export-status.md")

    def test_the_heading_cites_the_id(self):
        self.assertTrue(self.body.startswith(f"\n# {self.new_id}. Poll export status\n"), self.body)

    def test_feature_md_lists_it_by_its_id(self):
        self.assertIn(f"- {self.new_id}: Poll export status", read_feature_md(self.root))

    def test_the_next_record_takes_another_number(self):
        self.assertNotEqual(self.records("new", "decision", "Push").split()[0], self.new_id)


class RecordTypeTests(HubCase):
    def test_an_older_type_name_is_refused(self):
        for older in ("spec", "capabilities"):
            with self.subTest(older=older):
                code, out = run_script("records", "new", self.root, older, "Older")
                self.assertEqual((code, "invalid choice" in out), (2, True), out)

    def test_listing_by_an_older_type_name_is_refused(self):
        code, out = run_script("records", "list", self.root, "--type", "spec")
        self.assertEqual((code, "invalid choice" in out), (2, True), out)


class LaterRewritesTests(HubCase):
    def setUp(self):
        super().setUp()
        self.record = write_record(self.root, "x7qa4tn", "decision", "Poll", extra="area: delivery\n", at=1)

    def created_after(self, cmd, *args):
        self.records(cmd, *args)
        return self.field(self.record, "created")

    def test_discarding_keeps_the_created_time(self):
        self.assertEqual(self.created_after("discard", self.record), created(1))

    def test_reactivating_keeps_the_created_time(self):
        self.records("discard", self.record)
        self.assertEqual(self.created_after("reactivate", self.record), created(1))

    def test_tagging_keeps_the_created_time(self):
        self.assertEqual(self.created_after("tag", self.record, "--area", "export"), created(1))

    def test_renaming_its_area_keeps_the_created_time(self):
        self.assertEqual(self.created_after("rename-area", "delivery", "export"), created(1))

    def test_being_superseded_keeps_the_created_time(self):
        self.assertEqual(self.created_after("new", "decision", "Push", "--supersedes", self.record), created(1))


class SupersedingTests(HubCase):
    def setUp(self):
        super().setUp()
        self.old = write_record(self.root, "x7qa4tn", "decision", "Poll", at=1)
        self.new = self.records("new", "decision", "Push", "--supersedes", "dec-x7qa").split()[0]

    def test_the_new_record_cites_the_old_one_by_its_id(self):
        self.assertEqual(self.field(self.new, "supersedes"), self.old)

    def test_the_old_record_cites_the_new_one_by_its_id(self):
        self.assertEqual(self.field(self.old, "superseded_by"), self.new)

    def test_the_digest_names_the_active_end_of_a_supersedes_chain(self):
        newest = self.records("new", "decision", "Stream", "--supersedes", self.new).split()[0]
        digest = self.records("digest")
        self.assertIn(f"{self.old} superseded (now {newest})", digest)
        self.assertIn(f"{self.new} superseded (now {newest})", digest)

    def test_the_digest_says_when_a_supersedes_chain_ends_at_a_discarded_record(self):
        self.records("discard", self.new, "--note", "wrong")
        self.assertIn(f"{self.old} superseded (chain ends at {self.new}, discarded)", self.records("digest"))


class FromAnotherWorktreeOfTheFeatureTests(HubCase):
    def setUp(self):
        super().setUp()
        other = self.path("other")
        self.repo.git("worktree", "add", "-q", "-b", "feat/y", other)
        write_file(paths.workspace(other), f"Hub: {self.root}\n")
        self.new_id, self.file = run_ok("records", "new", other, "decision", "Poll").split()[:2]

    def test_the_id_holds_the_hubs_branch(self):
        self.assertTrue(self.new_id.startswith(":feat/x:DEC-"), self.new_id)

    def test_the_record_is_written_in_the_hub(self):
        self.assertEqual(os.path.dirname(self.file), paths.records_dir(self.root))


class WhenAnotherWorktreeOfTheFeatureIsDetachedTests(HubCase):
    def test_a_record_is_still_made_because_only_the_hubs_head_counts(self):
        other = self.path("other")
        self.repo.git("worktree", "add", "-q", "--detach", other)
        write_file(paths.workspace(other), f"Hub: {self.root}\n")
        new_id = run_ok("records", "new", other, "decision", "Poll").split()[0]
        self.assertTrue(new_id.startswith(":feat/x:DEC-"), new_id)


class WhenTheHubsHeadIsDetachedTests(HubCase):
    def setUp(self):
        super().setUp()
        self.old = write_record(self.root, "x7qa4tn", "decision", "Poll", at=1)
        self.repo.git("checkout", "-q", "--detach")
        self.refusal = self.refused("new", "decision", "Push", "--supersedes", self.old)

    def test_a_new_record_is_refused_saying_head_is_detached(self):
        self.assertEqual(self.refusal, ids.DETACHED_REFUSAL.format(kind=ids.DEC))

    def test_no_record_is_written(self):
        self.assertEqual(self.listed(), [self.old])

    def test_the_record_it_would_supersede_stays_active(self):
        self.assertEqual(self.field(self.old, "status"), "active")

    def test_a_record_is_still_found(self):
        self.assertEqual(self.records("path", "dec-x7qa"), self.field(self.old, "path"))


class TypedIdCase(HubCase):
    def setUp(self):
        super().setUp()
        self.poll = write_record(self.root, "x7qa4tn", "decision", "Poll", at=1)
        self.push = write_record(self.root, "x7qb111", "decision", "Push", at=2)
        self.brief = write_record(self.root, "4tn8v2c", "brief", "The brief", extra="area: delivery\n", body=BRIEF_BODY, at=3)

    def write_polls_twin(self):
        return write_record(self.root, "x7qa9zz", "decision", "Poll twice", at=9)


class FindingARecordTests(TypedIdCase):
    def test_any_typed_form_of_its_id_finds_it(self):
        for text in ("x7qa", "dec-x7qa", "DECx7qa4tn", "Dec-X7QA4TN", self.poll):
            with self.subTest(text=text):
                self.assertEqual(self.records("path", text), self.field(self.poll, "path"))

    def test_another_kind_with_its_number_does_not_find_it(self):
        self.assertIn(f"BRIEF-x7qa {NO_ID}", self.refused("path", "BRIEF-x7qa"))

    def test_text_that_names_several_records_lists_their_ids(self):
        twin = self.write_polls_twin()
        self.assertIn(f"dec-x7qa names more than one id; give one of them: {self.poll} or {twin}", self.refused("path", "dec-x7qa"))

    def test_a_whole_id_the_hub_does_not_hold_is_not_found(self):
        missing = record_id("decision", "zzzzzzz")
        self.assertEqual(self.refused("path", missing), f"{missing} not found")


class TypedIdsInCommandsTests(TypedIdCase):
    def test_discard_takes_typed_text(self):
        self.assertEqual(self.records("discard", "dec-x7qa"), f"{self.poll} discarded")

    def test_reactivate_takes_typed_text(self):
        self.records("discard", self.poll)
        self.assertEqual(self.records("reactivate", "x7qa"), f"{self.poll} active")

    def test_tag_takes_typed_text(self):
        self.assertEqual(self.records("tag", "DECx7qa", "--area", "export"), f"{self.poll} area export")

    def test_supersedes_takes_typed_text(self):
        self.assertIn(f"(supersedes {self.poll})", self.records("new", "decision", "Pull", "--supersedes", "x7qa"))

    def test_text_that_names_several_records_changes_none(self):
        twin = self.write_polls_twin()
        self.refused("discard", "dec-x7qa")
        self.assertEqual([self.field(record, "status") for record in (self.poll, twin)], ["active", "active"])


class GuidanceForTests(TypedIdCase):
    def setUp(self):
        super().setUp()
        write_record(self.root, 11, "guidance", "Small", extra="area: delivery\n", body="## Rule\n\nKeep it small.")
        write_record(self.root, 12, "guidance", "Big", extra="area: billing\n", body="## Rule\n\nKeep it big.")
        write_check(self.root, check_id(self.brief, 1), CHECK.format(record=self.brief))

    def rules_for(self, text):
        feature_rules = run_ok("guidance", self.root, "--for", text).split("## Feature guidance")[1]
        return re.findall(r"^### \S+ (\w+)", feature_rules, re.M)

    def test_takes_the_area_of_a_record(self):
        self.assertEqual(self.rules_for("brief-4tn8"), ["Small"])

    def test_takes_the_area_of_a_requirements_brief(self):
        self.assertEqual(self.rules_for("BRIEF-4tn8.2"), ["Small"])

    def test_takes_the_area_of_a_design_questions_brief(self):
        self.assertEqual(self.rules_for("brief-4tn8.check1.q1"), ["Small"])

    def test_refuses_a_requirement_the_brief_does_not_list(self):
        code, out = run_script("guidance", self.root, "--for", "BRIEF-4tn8.9")
        self.assertEqual(code, 1, out)
        self.assertIn("BRIEF-4tn8.9 is not a record, requirement, or design question", out)

    def test_refuses_both_a_record_and_an_area(self):
        code, out = run_script("guidance", self.root, "--for", "BRIEF-4tn8", "--area", "billing")
        self.assertEqual(code, 1, out)
        self.assertIn("both choose the area", out)


class FromTests(TypedIdCase):
    def setUp(self):
        super().setUp()
        self.plan = write_record(self.root, "k3f9xa2", "plan", "The plan", body="1. One. Done: when built.\n2. Two. Done: when built.", at=4)

    def stored_from(self, text):
        return markdown_text.parse(self.records("new", "design", "Shape", "--from", text).split()[1])[0]["from"]

    def test_text_that_names_one_id_is_stored_as_that_id(self):
        self.assertEqual(self.stored_from("dec-x7qa"), self.poll)

    def test_a_part_is_stored_as_its_parents_id_and_the_part(self):
        self.assertEqual(self.stored_from("PLAN-k3f9.2"), ref_id(self.plan, 2))

    def test_text_that_names_no_id_is_stored_as_typed(self):
        self.assertEqual(self.stored_from("this session, run-12 finding 3"), "this session, run-12 finding 3")

    def test_each_part_is_stored_on_its_own(self):
        self.assertEqual(self.stored_from("brief-4tn8,this session"), f"{self.brief}, this session")

    def test_an_entry_of_this_worktrees_build_log_is_stored_as_its_id(self):
        handoff = build_id("9bz3e1w")
        write_log(self.root, ledger_entry(handoff, "Wire it", 1, Brief=self.brief, Requirements="1", Status="handed-off"))
        self.assertEqual(self.stored_from("BUILD-9bz3"), handoff)

    def test_text_that_names_a_backlog_item_is_stored_as_its_id(self):
        item = write_backlog_item(self.root, "m4bq7rt")
        self.assertEqual(self.stored_from(typed_id(item)), item)

    def test_an_id_typed_too_short_is_refused_before_the_record_is_written(self):
        before = self.listed()
        self.assertEqual(self.refused("new", "design", "Shape", "--from", "dec-x7q"), ids.short_prefix_refusal("dec-x7q", ids.DEC))
        self.assertEqual(self.listed(), before)

    def test_text_that_names_several_ids_is_refused_before_the_record_is_written(self):
        twin = self.write_polls_twin()
        before = self.listed()
        self.assertIn(f"{self.poll} or {twin}", self.refused("new", "design", "Shape", "--from", "dec-x7qa"))
        self.assertEqual(self.listed(), before)


class WithNoFeatureTests(StartsFromTemplate, TempCase):
    def build_template(self):
        self.root = self.registered_repo("api", with_origin=False).path

    def test_hub_is_the_worktree_itself(self):
        self.assertEqual(run_ok("records", "hub", self.root), os.path.abspath(self.root))

    def test_guidance_is_written(self):
        self.assertIn("Branch scope", run_ok("guidance", self.root))

    def test_names_a_backlog_item(self):
        write_backlog_item(self.root, "k3f9xa2", title="Streaming export")
        self.assertEqual(run_ok("records", "names", self.root, "BL-k3f9"), "BL-k3f9: idea (open): Streaming export")


class FeatureIdsCase(HubCase):
    def build_template(self):
        super().build_template()
        self.decision = write_record(self.root, "x7qa4tn", "decision", "Poll", at=1)
        self.web = self.registered_repo("web", with_origin=False)
        self.web.git("checkout", "-q", "-b", "feat/x")
        for worktree in (self.root, self.web.path):
            write_workspace(worktree, [("api", self.root), ("web", self.web.path)], hub="api")


class FeatureIdsTests(FeatureIdsCase):
    def web_build_id(self, number):
        return ids.worktree_id("web", "feat/x", ids.BUILD, number)

    def test_holds_the_hubs_records(self):
        self.assertIn(self.decision, records.feature_ids(self.web.path))

    def test_holds_this_worktrees_ledger_ids(self):
        handoff = build_id("9bz3e1w")
        write_log(self.root, ledger_entry(handoff, "Wire it", 1))
        self.assertIn(handoff, records.feature_ids(self.root))

    def test_holds_the_hubs_ledger_ids(self):
        handoff = build_id("9bz3e1w")
        write_log(self.root, ledger_entry(handoff, "Wire it", 1))
        self.assertIn(handoff, records.feature_ids(self.web.path))

    def test_holds_a_workspace_rows_ledger_ids(self):
        handoff = self.web_build_id("m3f9xa2")
        write_log(self.web.path, ledger_entry(handoff, "Wire it", 1))
        self.assertIn(handoff, records.feature_ids(self.root))

    def test_holds_the_backlog_ids_of_every_store_of_the_feature(self):
        own, other = write_backlog_item(self.root, "k3f9xa2"), write_backlog_item(self.web.path, "k3f9xa2", repo="web")
        self.assertLessEqual({own, other}, set(records.feature_ids(self.root)))

    def write_finding_rows(self, worktree, finding):
        write_finding_rows(os.path.join(paths.runs_dir(worktree), "20261201-1432"), [(finding, 7, "fix")])

    def test_holds_the_finding_ids_of_this_worktrees_runs(self):
        self.write_finding_rows(self.root, finding_id("k3f9xa2"))
        self.assertIn(finding_id("k3f9xa2"), records.feature_ids(self.root))

    def test_holds_the_finding_ids_of_the_hubs_runs(self):
        self.write_finding_rows(self.root, finding_id("k3f9xa2"))
        self.assertIn(finding_id("k3f9xa2"), records.feature_ids(self.web.path))

    def test_holds_the_finding_ids_of_a_workspace_rows_runs(self):
        finding = ids.worktree_id("web", "feat/x", ids.F, "9bz3e1w")
        self.write_finding_rows(self.web.path, finding)
        self.assertIn(finding, records.feature_ids(self.root))

    def test_this_worktrees_unreadable_numbers_tsv_adds_nothing_and_stops_nothing(self):
        self.write_finding_rows(self.root, "12")
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_a_run_without_a_numbers_tsv_adds_nothing_and_stops_nothing(self):
        os.makedirs(os.path.join(paths.runs_dir(self.root), "20261201-1432"))
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_another_worktrees_old_form_numbers_tsv_adds_nothing_and_stops_nothing(self):
        self.write_finding_rows(self.web.path, "12")
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_a_numbers_tsv_that_is_a_directory_adds_nothing_and_stops_nothing(self):
        os.makedirs(os.path.join(paths.runs_dir(self.root), "20261201-1432", "numbers.tsv"))
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_a_numbers_tsv_that_is_not_text_adds_nothing_and_stops_nothing(self):
        path = os.path.join(paths.runs_dir(self.root), "20261201-1432", "numbers.tsv")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(b"finding\tmerged_id\tsection\n\xff\xfe\t7\tfix\n")
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_a_readable_run_still_adds_its_ids_beside_an_unreadable_one(self):
        self.write_finding_rows(self.root, finding_id("k3f9xa2"))
        write_file(os.path.join(paths.runs_dir(self.root), "20261202-0900", "numbers.tsv"), "number\tmerged_id\tsection\n12\t7\tfix\n")
        self.assertEqual(records.feature_ids(self.root), [self.decision, finding_id("k3f9xa2")])

    def test_another_worktrees_unreadable_ledger_adds_nothing_and_stops_nothing(self):
        undated = self.web_build_id("m3f9xa2")
        write_log(self.web.path, ledger_entry(undated, "Wire it", 1).replace("  - Created:", "  - Made:"))
        self.assertEqual(records.feature_ids(self.root), [self.decision])


class AnotherWorktreesLedgerCase(FeatureIdsCase):
    def setUp(self):
        super().setUp()
        self.handoff = ids.worktree_id("web", "feat/x", ids.BUILD, "2c8v5kd")
        write_log(self.web.path, ledger_entry(self.handoff, "Export dialog", 1, Status="handed-off"))


class AnotherWorktreesLedgerTests(AnotherWorktreesLedgerCase):
    def test_names_its_handoff_from_that_worktrees_ledger(self):
        self.assertEqual(self.records("names", self.handoff), "BUILD-2c8v: handoff: Export dialog")

    def test_names_its_pass_from_that_worktrees_ledger(self):
        edge_cases = ids.worktree_id("web", "feat/x", ids.PASS, "7qm2c0d")
        write_file(paths.passes(self.web.path), ledger_entry(edge_cases, "edge-cases", 2, Status="open"))
        self.assertEqual(self.records("names", edge_cases), "PASS-7qm2: pass: edge-cases")


class WhenAnotherWorktreesLedgerCannotBeReadTests(AnotherWorktreesLedgerCase):
    def setUp(self):
        super().setUp()
        self.known = records.feature_ids(self.root)
        write_log(self.web.path, ledger_entry(self.handoff, "Export dialog", 1).replace("  - Created:", "  - Made:"))

    def test_the_handoff_has_no_name(self):
        self.assertEqual(records.names(self.root, [self.handoff], self.known)[0].name, None)


class StoredCitationTests(AnotherWorktreesLedgerCase):
    def test_a_record_stores_another_worktrees_id_with_its_title(self):
        path = self.records("new", "design", "Shape", "--from", "BUILD-2c8v").split()[1]
        self.assertEqual(markdown_text.parse(path)[0]["from"], f"{self.handoff} (Export dialog)")

    def test_a_record_stores_this_worktrees_id_alone(self):
        handoff = build_id("9bz3e1w")
        write_log(self.root, ledger_entry(handoff, "Wire it", 2))
        path = self.records("new", "design", "Shape", "--from", "BUILD-9bz3").split()[1]
        self.assertEqual(markdown_text.parse(path)[0]["from"], handoff)

    def test_a_deferred_item_stores_another_worktrees_id_with_its_title(self):
        run_ok("deferred", "add", self.root, "No backoff.", "--from", "BUILD-2c8v", "--path", "none", "--open", "all")
        self.assertEqual(items.read(paths.deferred(self.root))[0]["fields"]["From"], f"{self.handoff} (Export dialog)")

    def test_a_backlog_item_stores_another_worktrees_id_with_its_title(self):
        item = run_ok("backlog", "add", self.root, "Streaming", "--kind", "idea", "--from", "BUILD-2c8v").split()[0]
        self.assertEqual(markdown_text.parse(run_ok("backlog", "path", self.root, item))[0]["from"], f"{self.handoff} (Export dialog)")

    def backlog_item_after(self, kind, status):
        extra = ("--origin", "web 7c1e2ab") if kind == "followup" else ()
        item = run_ok("backlog", "add", self.root, "Streaming", "--kind", kind, *extra).split()[0]
        run_ok("backlog", "set", self.root, item, status, "--ref", "BUILD-2c8v")
        return markdown_text.parse(run_ok("backlog", "path", self.root, item))[0]

    def test_an_adopted_backlog_item_stores_another_worktrees_id_with_its_title(self):
        self.assertEqual(self.backlog_item_after("idea", "adopted")["outcome"], f"adopted as {self.handoff} (Export dialog)")

    def test_an_in_progress_backlog_item_stores_another_worktrees_id_with_its_title(self):
        self.assertEqual(self.backlog_item_after("followup", "in-progress")["ref"], f"{self.handoff} (Export dialog)")

    def test_a_pass_stores_another_worktrees_id_as_its_piece_with_its_title(self):
        run_ok("passes", "start", self.root, "edge-cases", "--lenses", "tests", "--piece", "BUILD-2c8v")
        self.assertEqual(pass_ledger.read(paths.passes(self.root))[0]["f"]["Piece"], f"{self.handoff} (Export dialog)")


class ElsewhereTests(unittest.TestCase):
    HERE = ("api", "feat/x")

    def test_an_entry_of_another_repositorys_worktree_is_elsewhere(self):
        self.assertTrue(records.elsewhere(self.HERE, ids.worktree_id("web", "feat/x", ids.BUILD, "2c8v5kd")))

    def test_an_entry_of_another_branchs_worktree_of_the_citing_repository_is_elsewhere(self):
        self.assertTrue(records.elsewhere(self.HERE, ids.worktree_id("api", "feat/y", ids.BUILD, "2c8v5kd")))

    def test_an_entry_of_the_citing_worktree_is_not(self):
        self.assertFalse(records.elsewhere(self.HERE, ids.worktree_id("api", "feat/x", ids.BUILD, "2c8v5kd")))

    def test_a_record_or_a_backlog_item_is_not(self):
        for canonical in (record_id("decision", "x7qa4tn"), ids.repository_id("web", ids.BL, "k3f9xa2")):
            with self.subTest(canonical=canonical):
                self.assertFalse(records.elsewhere(self.HERE, canonical))


class WithNameTests(unittest.TestCase):
    def test_writes_the_title_in_brackets_after_the_id(self):
        handoff = ids.worktree_id("web", "feat/x", ids.BUILD, "2c8v5kd")
        self.assertEqual(records.with_name(handoff, "Export dialog"), f"{handoff} (Export dialog)")


class WhenTheCitedWorktreeIsGoneTests(AnotherWorktreesLedgerCase):
    def setUp(self):
        super().setUp()
        self.stored = f"{self.handoff} (Export dialog)"
        write_workspace(self.root, [("api", self.root)], hub="api")

    def test_the_stored_title_still_names_it(self):
        self.assertEqual(records.displayed(self.root, f"From {self.stored}."), f"From {self.stored}.")

    def test_names_falls_back_to_the_stored_title(self):
        self.assertEqual(self.records("names", self.stored), f"{self.handoff}: Export dialog")

    def test_names_leaves_an_id_of_this_repository_unnamed(self):
        own = f"{build_id('9bz3e1w')} (Wire it)"
        self.assertEqual(self.records("names", own), f"{own}: unknown")


class AnotherWorktreeOfTheHubsRepositoryCase(HubCase):
    def setUp(self):
        super().setUp()
        self.part2 = self.path("api-part2")
        self.repo.git("worktree", "add", "-q", "-b", "feat/x-part2", self.part2)
        write_workspace(self.part2, [("api", self.root)], hub="api")
        self.handoff = build_id("9bz3e1w")
        write_log(self.root, ledger_entry(self.handoff, "Wire it", 1, Status="handed-off"))


class AnotherWorktreeOfTheHubsRepositoryTests(AnotherWorktreeOfTheHubsRepositoryCase):
    def test_names_the_hubs_handoff_from_the_hubs_ledger(self):
        self.assertEqual(run_ok("records", "names", self.part2, "BUILD-9bz3"), "BUILD-9bz3: handoff: Wire it")

    def test_a_deferred_item_stores_the_hubs_id_with_its_title(self):
        run_ok("deferred", "add", self.part2, "No backoff.", "--from", "BUILD-9bz3", "--path", "none", "--open", "all")
        self.assertEqual(items.read(paths.deferred(self.part2))[0]["fields"]["From"], f"{self.handoff} (Wire it)")


class FindingNameCase(FeatureIdsCase):
    def setUp(self):
        super().setUp()
        self.finding = finding_id("k3f9xa2")

    def write_run(self, worktree, label, title, finding=None):
        run = os.path.join(paths.runs_dir(worktree), label)
        write_finding_rows(run, [(finding or self.finding, 7, "fix")])
        write_file(os.path.join(run, "merged.md"), merged_md(f"- id: 7\n  lens: tests\n  severity: minor\n  file: a.py\n  line: 1\n  title: {title}\n"))
        return run


class FindingNameTests(FindingNameCase):
    def test_a_finding_reads_as_its_title(self):
        self.write_run(self.root, "20261201-1432", "Unbounded export query")
        self.assertEqual(self.records("names", self.finding), "F-k3f9: finding: Unbounded export query")

    def test_the_newest_run_that_holds_it_gives_the_title(self):
        self.write_run(self.root, "20261201-1432", "Older title")
        self.write_run(self.root, "20261202-0900", "Newer title")
        self.assertEqual(self.records("names", self.finding), "F-k3f9: finding: Newer title")

    def test_the_newest_run_of_any_worktree_of_the_feature_gives_the_title(self):
        self.write_run(self.root, "20261201-1432", "Older title")
        self.write_run(self.web.path, "20261202-0900", "Newer title")
        self.assertEqual(self.records("names", self.finding), "F-k3f9: finding: Newer title")

    def test_a_title_the_run_fixed_up_reads_as_the_report_shows_it(self):
        run = self.write_run(self.root, "20261201-1432", "Poor title")
        write_file(os.path.join(run, "titles.tsv"), "7\tUnbounded export query\n")
        self.assertEqual(self.records("names", self.finding), "F-k3f9: finding: Unbounded export query")

    def test_a_newer_run_that_does_not_hold_it_is_passed_over(self):
        self.write_run(self.root, "20261201-1432", "Its title")
        self.write_run(self.root, "20261202-0900", "Another title", finding_id("9bz3e1w"))
        self.assertEqual(self.records("names", self.finding), "F-k3f9: finding: Its title")


class WhenTheRunsFindingsCannotBeReadTests(FindingNameCase):
    def setUp(self):
        super().setUp()
        run = self.write_run(self.root, "20261201-1432", "Unbounded export query")
        os.remove(os.path.join(run, "merged.md"))
        os.makedirs(os.path.join(run, "merged.md"))

    def test_the_finding_is_unknown(self):
        self.assertEqual(self.records("names", self.finding), f"{self.finding}: unknown")


class WhenAWorkspaceRowCannotBeReadTests(FeatureIdsCase):
    def write_rows(self, worktree):
        write_workspace(self.root, [("api", self.root), ("web", worktree)], hub="api")

    def test_a_worktree_that_is_gone_adds_no_ids(self):
        self.write_rows(self.path("removed"))
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_a_row_that_is_not_a_checkout_adds_no_ids(self):
        os.makedirs(self.path("plain"))
        self.write_rows(self.path("plain"))
        self.assertEqual(records.feature_ids(self.root), [self.decision])

    def test_a_hub_with_no_backlog_directory_adds_no_backlog_ids(self):
        self.assertFalse(os.path.isdir(os.path.join(paths.repo_dir(self.root), "backlog")))
        self.assertEqual(records.feature_ids(self.root), [self.decision])


class WhenTheHubIsNamedThroughASymlinkTests(HubCase):
    def setUp(self):
        super().setUp()
        self.decision = write_record(self.root, "x7qa4tn", "decision", "Poll", at=1)
        self.link = self.path("api-link")
        os.symlink(self.root, self.link)
        write_workspace(self.root, [("api", self.root)], hub="api")
        write_log(self.root, ledger_entry(build_id("9bz3e1w"), "Poll", 2, Record=self.decision, Status="done", Commit="abc1234"))

    def test_the_build_log_counts_the_hubs_commits_once(self):
        _, built = records.build_log(self.link)
        self.assertEqual(built.records, {self.decision: ["abc1234"]})


class WhenTheWorktreeHasNoConfigRowTests(HubCase):
    def setUp(self):
        super().setUp()
        self.decision = write_record(self.root, "x7qa4tn", "decision", "Poll", at=1)
        self.unconfigure()
        self.configure()

    def test_discard_is_refused_and_the_record_stays_active(self):
        self.refused("discard", "dec-x7qa")
        self.assertEqual(self.field(self.decision, "status"), "active")

    def test_new_with_a_repository_writes_no_record(self):
        before = self.listed()
        self.refused("new", "decision", "Push", "--repo", "api")
        self.assertEqual(self.listed(), before)


class RecordOrderTests(TempCase):
    def titles(self, record_list):
        return [record["title"] for record in record_list]

    def test_records_come_in_the_order_they_were_made_whatever_their_numbers(self):
        write_record(self.tmp, "zzzzzzz", "decision", "Made first", at=1)
        write_record(self.tmp, "0000000", "decision", "Made second", at=2)
        self.assertEqual(self.titles(record_files.records(self.tmp)), ["Made first", "Made second"])

    def test_records_made_in_the_same_millisecond_come_by_id(self):
        write_record(self.tmp, "bbbbbbb", "decision", "Later id", at=1)
        write_record(self.tmp, "aaaaaaa", "decision", "Earlier id", at=1)
        self.assertEqual(self.titles(record_files.records(self.tmp)), ["Earlier id", "Later id"])

    def test_ordered_puts_the_type_first_then_the_order(self):
        write_record(self.tmp, "zzzzzzz", "decision", "First decision", at=1)
        write_record(self.tmp, "0000000", "decision", "Second decision", at=2)
        write_record(self.tmp, "1111111", "design", "Design", at=3)
        self.assertEqual(self.titles(records.ordered(record_files.records(self.tmp))), ["Design", "First decision", "Second decision"])

    def test_rules_put_the_feature_wide_ones_first_then_the_area_then_the_order(self):
        write_record(self.tmp, "0000000", "guidance", "Billing", extra="area: billing\n", at=1)
        write_record(self.tmp, "1111111", "guidance", "Wide second", at=3)
        write_record(self.tmp, "zzzzzzz", "guidance", "Wide first", at=2)
        write_record(self.tmp, "2222222", "guidance", "Auth", extra="area: auth\n", at=4)
        self.assertEqual(self.titles(guidance.active(record_files.feature_rules(self.tmp))), ["Wide first", "Wide second", "Auth", "Billing"])


class DigestOrderTests(HubCase):
    def setUp(self):
        super().setUp()
        self.billing = write_record(self.root, "0000000", "decision", "Billing", extra="area: billing\n", at=1)
        self.second = write_record(self.root, "1111111", "decision", "Auth second", extra="area: auth\n", at=3)
        self.first = write_record(self.root, "zzzzzzz", "decision", "Auth first", extra="area: auth\n", at=2)
        self.design = write_record(self.root, "2222222", "design", "Auth design", extra="area: auth\n", at=4)

    def test_the_digest_puts_the_area_first_then_the_type_then_the_order(self):
        cited = re.findall(r"^===== (\S+) ", self.records("digest"), re.M)
        self.assertEqual(cited, [self.design, self.first, self.second, self.billing])


class ChecksCase(HubCase):
    def setUp(self):
        super().setUp()
        self.made_later = write_record(self.root, "0000001", "brief", "Made later", at=2)
        self.made_earlier = write_record(self.root, "zzzzzzz", "brief", "Made earlier", at=1)

    def check(self, record, number):
        check = check_id(record, number)
        write_check(self.root, check, CHECK.format(record=record))
        return check

    def names(self):
        return [check["name"] for check in records.checks(self.root)]


class CheckOrderTests(ChecksCase):
    def test_checks_come_by_their_records_order_then_their_number(self):
        second, tenth, of_earlier = self.check(self.made_later, 2), self.check(self.made_later, 10), self.check(self.made_earlier, 1)
        self.assertEqual(self.names(), [of_earlier, second, tenth])

    def test_surveys_come_after_the_checks_in_the_order_they_were_made(self):
        made_second = write_survey(self.root, "0000002", SURVEY, at=9)
        made_first = write_survey(self.root, "zzzzzz2", SURVEY, at=8)
        check = self.check(self.made_later, 1)
        self.assertEqual(self.names(), [check, made_first, made_second])


class CheckFileTests(ChecksCase):
    def setUp(self):
        super().setUp()
        self.check_id = self.check(self.made_earlier, 1)

    def test_a_check_is_named_by_its_records_id_and_its_number(self):
        self.assertEqual(self.names(), [f"{self.made_earlier}.CHECK-1"])

    def test_the_index_links_the_check_to_its_file(self):
        self.records("index")
        link = feature_md_link(self.root, check_path(self.root, self.check_id))
        rows = table_rows(read_feature_md(self.root))
        self.assertIn({"Check": f"[{self.check_id}]({link})", "Records": self.made_earlier, "Open": "1", "Closed": "0"}, rows)

    def test_the_digest_cites_an_open_question_by_the_checks_id(self):
        self.assertIn(f"- {question_id(self.check_id, 1)} (settle-first): Which store holds it?", self.records("digest"))

    def test_names_glosses_the_check(self):
        self.assertEqual(self.records("names", self.check_id), "BRIEF-zzzz.CHECK-1: design check of BRIEF-zzzz")

    def test_names_glosses_a_question_typed_in_any_form(self):
        for text in (question_id(self.check_id, 1), "brief-zzzz.check1.q1"):
            with self.subTest(text=text):
                self.assertEqual(self.records("names", text), "BRIEF-zzzz.CHECK-1.Q-1: design question: Which store holds it?")


class WhenTheChecksDirectoryHoldsOtherFilesTests(ChecksCase):
    def setUp(self):
        super().setUp()
        self.check_id = self.check(self.made_earlier, 1)
        named_for_another = ids.feature_id("feat/x", ids.SURVEY, "h6w0r3m")
        self.others = {
            "notes.md": "my notes\n",
            "DEC-9999999.CHECK-1.md": CHECK.format(record="a record the hub does not hold"),
            "SURVEY-0000001.md": SURVEY,
            "SURVEY-0000002.md": f"---\nid: {ids.feature_id('feat/x', ids.SURVEY, '0000002')}\n---\n{SURVEY}",
            "SURVEY-0000003.md": f"---\nid: {named_for_another}\ncreated: {created(1)}\n---\n{SURVEY}",
        }
        for name, text in self.others.items():
            write_file(os.path.join(paths.checks_dir(self.root), name), text)
        self.out = self.records("index")

    def test_indexing_warns_once_for_each_file(self):
        self.assertEqual(
            {name: self.out.count(f"warning: {name} in the checks directory is neither a check") for name in self.others}, dict.fromkeys(self.others, 1)
        )

    def test_they_are_left_out_of_the_checks(self):
        self.assertEqual(self.names(), [self.check_id])


class WhenTheChecksDirectoryHoldsOnlyChecksAndSurveysTests(ChecksCase):
    def test_indexing_warns_of_nothing(self):
        self.check(self.made_earlier, 1)
        write_survey(self.root, "0000002", SURVEY, at=9)
        self.assertNotIn("warning", self.records("index"))


class OverviewStampCase(HubCase):
    def setUp(self):
        super().setUp()
        self.before = write_record(self.root, 1, "decision", "Before")

    def write_overview(self, stamp_line=""):
        write_file(paths.overview(self.root), f"# Overview\n\n{stamp_line}\n\nBody.\n")

    def stamp(self, at):
        self.write_overview(f"Generated {created(at)} (basis {records.basis_of(record_files.records(self.root))}). Do not edit.")

    def line(self):
        return records.overview_line(self.root)


class StampingTheOverviewTests(OverviewStampCase):
    def setUp(self):
        super().setUp()
        self.write_overview()
        self.stamped = self.records("stamp-overview").removeprefix("overview stamped ")

    def test_it_prints_the_time_of_the_stamp(self):
        self.assertTrue(ids.is_created(self.stamped), self.stamped)

    def test_the_stamp_line_holds_the_time_and_the_basis(self):
        with open(paths.overview(self.root)) as f:
            self.assertRegex(f.read(), rf"(?m)^Generated {re.escape(self.stamped)} \(basis [0-9a-f]{{10}}\)\. Do not edit")

    def test_the_overview_reads_current(self):
        self.assertEqual(self.line(), f"Overview: [overview.md](overview.md), current (stamped {self.stamped}).")

    def test_stamping_again_leaves_one_stamp(self):
        self.records("stamp-overview")
        with open(paths.overview(self.root)) as f:
            self.assertEqual(len(re.findall(r"(?m)^Generated ", f.read())), 1)


class WhenARecordWasMadeAfterTheStampTests(OverviewStampCase):
    def test_the_overview_reads_stale_and_names_it(self):
        self.stamp(at=5)
        after = write_record(self.root, 9, "decision", "After")
        self.assertEqual(self.line(), f'Overview: [overview.md](overview.md), stale (stamped {created(5)}; {after} came after); say "refresh the overview".')


class WhenFiveRecordsHaveNoOverviewTests(OverviewStampCase):
    def setUp(self):
        super().setUp()
        for number in range(2, 6):
            write_record(self.root, number, "decision", f"Record {number}")

    def test_the_overview_is_stale(self):
        self.assertTrue(records.overview_stale(self.root))

    def test_suggestions_do_not_carry_the_overview_line(self):
        self.assertEqual([suggestion for suggestion in records.suggestions(self.root) if "overview" in suggestion], [])

    def test_the_suggest_command_still_prints_it(self):
        self.assertIn("The overview is missing or stale; refresh it.", self.records("suggest"))

    def test_a_stamp_makes_it_fresh(self):
        self.stamp(at=5)
        self.assertFalse(records.overview_stale(self.root))


class WhenAStatusChangedSinceTheStampTests(OverviewStampCase):
    def test_the_overview_reads_stale_and_says_so(self):
        self.stamp(at=5)
        self.records("discard", self.before)
        self.assertEqual(
            self.line(), f'Overview: [overview.md](overview.md), stale (stamped {created(5)}; statuses or areas changed since); say "refresh the overview".'
        )


class WhenTheStampIsInAnotherFormTests(OverviewStampCase):
    def test_it_reads_as_no_stamp(self):
        for stamp_line in (
            f"Generated 2026-10-01 through {self.before} (basis 0123456789). Do not edit.",
            "Generated 2026-10-01 (basis 0123456789). Do not edit.",
        ):
            with self.subTest(stamp_line=stamp_line):
                self.write_overview(stamp_line)
                self.assertEqual(self.line(), 'The overview has no stamp; say "refresh the overview".')


class NamesTests(TypedIdCase):
    def setUp(self):
        super().setUp()
        self.handoff, self.milestone = build_id("9bz3e1w"), milestone_id("3hd8w2k")
        write_log(
            self.root,
            ledger_entry(self.handoff, "Wire it", 1, Brief=self.brief, Requirements="1", Status="handed-off")
            + ledger_entry(self.milestone, "Piece one", 2, Brief=self.brief, Passes="prep"),
        )
        self.edge_cases = pass_id("7qm2c0d")
        write_file(paths.passes(self.root), ledger_entry(self.edge_cases, "edge-cases", 3, Status="open"))
        self.gap = deferred_id("5s2pd9y")
        write_file(
            paths.deferred(self.root), ledger_entry(self.gap, "The retry has no backoff.", 4, From="this session", Path="none", Open="all", Status="open")
        )

    def name_of(self, token):
        return self.records("names", token).split(": ", 1)[1]

    def test_a_record_reads_as_its_type_and_title(self):
        self.assertEqual(self.name_of(self.poll), "decision: Poll")

    def test_a_canonical_id_prints_its_short_form_and_its_name(self):
        self.assertEqual(self.records("names", self.poll), "DEC-x7qa: decision: Poll")

    def test_every_form_of_an_id_prints_the_same_line(self):
        for text in (self.poll, "dec-x7qa", "DECx7qa4tn", "dec-x7qa,"):
            with self.subTest(text=text):
                self.assertEqual(self.records("names", text), "DEC-x7qa: decision: Poll")

    def test_each_token_prints_one_line_in_the_order_given(self):
        self.assertEqual(
            self.records("names", "brief-4tn8", "zzz", "dec-x7qa").split("\n"), ["BRIEF-4tn8: brief: The brief", "zzz: unknown", "DEC-x7qa: decision: Poll"]
        )

    def test_a_plan_step_reads_as_a_step_of_its_plan(self):
        write_record(self.root, "k3f9xa2", "plan", "The plan", body="1. One. Done: when built.\n2. Two. Done: when built.", at=4)
        self.assertEqual(self.name_of("plan-k3f9.2"), "step 2 of plan PLAN-k3f9: Two")

    def test_a_requirement_reads_as_a_requirement_of_its_brief(self):
        self.assertEqual(self.name_of("brief-4tn8.2"), "requirement of BRIEF-4tn8: Two things")

    def test_a_handoff_for_a_record_names_the_record_short(self):
        handoff = build_id("2c8v5kd")
        write_log(self.root, ledger_entry(handoff, "Executor", 5, Record=self.poll, Status="handed-off"))
        self.assertEqual(self.records("names", handoff), "BUILD-2c8v: handoff for DEC-x7qa: Executor")

    def test_a_handoff_reads_as_a_handoff(self):
        self.assertEqual(self.name_of("BUILD-9bz3"), "handoff: Wire it")

    def test_a_milestone_reads_as_a_milestone(self):
        self.assertEqual(self.name_of(self.milestone), "milestone: Piece one")

    def test_a_pass_reads_as_a_pass(self):
        self.assertEqual(self.name_of(self.edge_cases), "pass: edge-cases")

    def test_a_deferred_item_reads_as_a_deferred_item(self):
        self.assertEqual(self.name_of(self.gap), "deferred item: The retry has no backoff.")

    def test_text_that_names_several_ids_lists_them_sorted(self):
        twin = self.write_polls_twin()
        self.assertEqual(self.records("names", "dec-x7qa"), f"dec-x7qa: more than one id: {self.poll} or {twin}")

    def test_text_that_names_no_id_is_unknown(self):
        self.assertEqual(self.name_of("DEC-9999"), "unknown")

    def test_a_whole_id_this_feature_does_not_hold_is_unknown(self):
        self.assertEqual(self.name_of(record_id("decision", "9999999")), "unknown")

    def test_a_plan_pieces_code_reads_as_the_piece(self):
        write_file(paths.overview(self.root), "# Overview\n\n## Plan\n\n| Piece | Brief | Built |\n|---|---|---|\n| C core harness | none | not started |\n")
        self.assertEqual(self.name_of("C"), "plan piece: core harness")


class GlossTests(TypedIdCase):
    def gloss(self, text):
        return records.gloss(self.root, text, records.feature_ids(self.root))

    def test_names_an_id_short_on_its_first_mention(self):
        self.assertEqual(self.gloss(f"Take {self.poll}, then {self.poll} again."), "Take DEC-x7qa (decision: Poll), then DEC-x7qa again.")

    def test_names_a_short_form_like_its_canonical_id(self):
        self.assertEqual(self.gloss(f"Take DEC-x7qa, then {self.poll} again."), "Take DEC-x7qa (decision: Poll), then DEC-x7qa again.")

    def test_writes_a_longer_prefix_in_its_short_form(self):
        self.assertEqual(self.gloss("See BRIEF-4tn8v2."), "See BRIEF-4tn8 (brief: The brief).")

    def test_names_a_requirement_with_its_brief_short(self):
        self.assertEqual(self.gloss("See BRIEF-4tn8.2."), "See BRIEF-4tn8.2 (requirement of BRIEF-4tn8: Two things).")

    def test_shortens_an_id_in_backticks_without_naming_it(self):
        self.assertEqual(self.gloss(f"Type `{self.poll}`."), "Type `DEC-x7qa`.")

    def test_leaves_an_id_already_named_with_no_second_name(self):
        self.assertEqual(self.gloss(f"{self.poll} (the poll) and {self.poll}"), "DEC-x7qa (the poll) and DEC-x7qa")

    def test_leaves_an_id_outside_the_feature_whole_and_unnamed(self):
        outside = ids.feature_id("feat/y", ids.DEC, "x7qa4tn")
        self.assertEqual(self.gloss(f"See {outside}."), f"See {outside}.")

    def test_leaves_a_short_form_that_names_several_ids_as_written(self):
        write_record(self.root, "x7qa9mz", "decision", "Pull", at=5)
        self.assertEqual(self.gloss("See DEC-x7qa and DEC-x7qb."), "See DEC-x7qa and DEC-x7qb (decision: Push).")

    def test_leaves_a_short_form_that_names_nothing_as_text(self):
        self.assertEqual(self.gloss("Dates follow ISO-8601."), "Dates follow ISO-8601.")

    def test_leaves_a_local_name_in_a_file_name_alone(self):
        self.assertEqual(self.gloss("See checks/BRIEF-4tn8v2c.CHECK-1.md."), "See checks/BRIEF-4tn8v2c.CHECK-1.md.")

    def test_follows_an_id_alone_on_a_list_item_with_its_title_every_time(self):
        self.assertEqual(
            self.gloss(f"Take {self.poll}:\n- {self.poll}\n  - {self.poll}"), "Take DEC-x7qa (decision: Poll):\n- DEC-x7qa: Poll\n  - DEC-x7qa: Poll"
        )

    def test_leaves_an_id_that_is_a_whole_table_cell_bare(self):
        self.assertEqual(self.gloss(f"| Item | Name |\n| {self.poll} | Poll |"), "| Item | Name |\n| DEC-x7qa | Poll |")


class ShortFormsInProseTests(TypedIdCase):
    def test_a_checks_header_cites_a_record_by_its_short_form(self):
        self.assertEqual(record_files.check_header("Checked 2026-12-01: BRIEF-4tn8.", known=[self.poll, self.brief]), (record_files.DESIGN_CHECK, [self.brief]))

    def test_a_design_that_cites_decisions_by_their_short_forms_is_not_stale(self):
        design = write_record(self.root, "d3s1gn0", "design", "Shape", at=10, body="## Shape\n\nOne.")
        later = [write_record(self.root, number, "decision", f"Later {number}", at=11 + i) for i, number in enumerate(("9a0b1c2", "8d3e4f5", "7g6h7j8"))]
        write_record(
            self.root,
            "d3s1gn0",
            "design",
            "Shape",
            at=10,
            body="## Shape\n\nCites " + ", ".join(ids.short(decision, records.feature_ids(self.root)) for decision in later) + ".",
        )
        self.assertEqual([suggestion for suggestion in records.suggestions(self.root) if design in suggestion], [])

    def finds(self, typed):
        return (
            (record_files.find, self.root, typed(record_id("decision", 9))),
            (build.find, [], typed(build_id(9))),
            (pass_ledger.find, [], typed(pass_id(9))),
            (items.find, [], typed(deferred_id(9))),
        )

    def test_every_find_refuses_text_that_names_no_id_the_same_way(self):
        refusals = {exit_message(find, entries, text).replace(text, "<text>") for find, entries, text in self.finds(ids.local)}
        self.assertEqual(refusals, {"<text> names no id of this feature; type an id outside it whole, with its repository and branch"})

    def test_every_find_refuses_a_whole_id_it_does_not_hold_as_not_found(self):
        for find, entries, missing in self.finds(str):
            with self.subTest(missing=missing):
                self.assertEqual(exit_message(find, entries, missing), f"{missing} not found")


class ShortenTests(unittest.TestCase):
    def setUp(self):
        self.handoff, self.brief = build_id("9bz3e1w"), record_id("brief", "4tn8v2c")
        self.known = [self.handoff, self.brief]

    def test_an_id_of_the_feature_prints_short(self):
        self.assertEqual(records.shorten(f"Land {self.handoff}.", self.known), "Land BUILD-9bz3.")

    def test_a_part_keeps_its_parts_after_its_records_short_number(self):
        self.assertEqual(records.shorten(ids.part(ids.part(self.brief, 1, ids.CHECK), 6, ids.Q), self.known), "BRIEF-4tn8.CHECK-1.Q-6")

    def test_an_id_outside_the_feature_prints_whole(self):
        outside = ids.worktree_id("web", "feat/y", ids.BUILD, "k3f9xa2")
        self.assertEqual(records.shorten(outside, self.known), outside)


class BoundaryTests(unittest.TestCase):
    def test_status_still_loads(self):
        self.assertTrue(hasattr(loading.load_script("status.py"), "main"))


if __name__ == "__main__":
    unittest.main()
