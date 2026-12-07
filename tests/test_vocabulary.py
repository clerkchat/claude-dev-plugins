import unittest

from helpers import (
    TempCase,
    build_id,
    created,
    ref_id,
    printed_id,
    run_ok,
    short_id,
    write_feature_md,
    write_log,
    write_record,
)
import paths

BRIEF_BODY = "## Requirements\n\n1. {a}.\n2. {b}.\n\n## Baseline\n\nClean.\n\n## Open items\n\n- [ ] {a} needs a name."


class BriefOpenItemsTests(TempCase):
    def setUp(self):
        super().setUp()
        self.root = self.registered_repo("hub", with_origin=False).path
        write_feature_md(self.root)
        self.brief = write_record(self.root, 2, "brief", "The brief", body=BRIEF_BODY.format(a="Two one", b="Two two"))

    def test_the_digest_lists_the_open_items_of_active_briefs(self):
        digest = run_ok("records", "digest", self.root)
        self.assertIn(f"# Open items in active briefs\n\n- {self.brief}: Two one needs a name.", digest)


class BuildWordsCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        self.old_brief = write_record(self.repo.path, 2, "brief", "Old brief", body=BRIEF_BODY.format(a="Two one", b="Two two"))
        self.new_brief = write_record(self.repo.path, 3, "brief", "New brief", body=BRIEF_BODY.format(a="Three one", b="Three two"))
        self.plan = write_record(self.repo.path, 4, "plan", "The plan", body=f"1. Piece one, brief {self.new_brief}. Done: when three is built.")
        self.open_entry = build_id(1)
        write_log(
            self.repo.path,
            f"- [ ] {self.open_entry}. Old open entry\n  - Spec: {self.old_brief}\n  - Requirements: 1\n  - Model: sonnet medium\n"
            f"  - Status: briefed\n  - Attempts: 1\n  - Created: {created(1)}\n  - Started: 2026-10-01\n",
        )

    def implementation(self):
        code, out = self.repo.status("--focus", "implementation")
        self.assertEqual(code, 0, out)
        return out

    def short(self, canonical):
        return short_id(self.repo.path, canonical)


class OldLogTests(BuildWordsCase):
    def test_a_briefed_entry_reads_as_handed_off(self):
        self.assertIn(f"{self.open_entry} Old open entry  [{self.old_brief}: 1; handed-off; sonnet medium]", self.repo.build_ok("list", "--open"))
        progress = self.repo.build_ok("progress", "--brief", self.old_brief)
        self.assertIn(f"in progress: {ref_id(self.old_brief, 1)}", progress)
        self.assertIn(f"{self.open_entry} Old open entry: handed-off", progress)

    def test_a_briefed_entry_takes_a_note_and_is_written_in_the_new_words(self):
        self.assertEqual(self.repo.build_ok("note", self.open_entry, "finish the parser"), f"{self.open_entry} note set")
        self.assertEqual(self.repo.field(self.open_entry, "Status"), "handed-off")
        self.assertEqual(self.repo.field(self.open_entry, "Brief"), self.old_brief)
        self.assertNotIn("Spec:", self.repo.log_text())

    def test_status_asks_to_land_an_old_briefed_entry(self):
        self.assertIn(f"Land {self.short(self.open_entry)} (Old open entry): handed off and not committed", self.implementation())

    def test_the_old_flag_still_names_the_brief(self):
        out = self.repo.build_ok("add", "Two two", "--spec", self.old_brief, "--reqs", "2")
        entry = printed_id(out)
        self.assertEqual(out, f"{entry} handed off: {self.old_brief} requirements 2")
        self.assertEqual(self.repo.field(entry, "Brief"), self.old_brief)
        self.assertIn(f"{self.old_brief} Old brief", self.repo.build_ok("checklist", "--spec", self.old_brief))


class NewWordsTests(BuildWordsCase):
    def test_a_new_entry_is_handed_off_against_its_brief(self):
        out = self.repo.build_ok("add", "Three one", "--brief", self.new_brief, "--reqs", "1")
        entry = printed_id(out)
        self.assertEqual(out, f"{entry} handed off: {self.new_brief} requirements 1")
        self.assertEqual(self.repo.field(entry, "Status"), "handed-off")
        out = self.repo.build_ok("resend", entry, "--note", "narrower")
        self.assertEqual(out, f"{entry} handed off again (attempt 2, sonnet medium)")

    def test_a_plan_step_naming_its_brief_gives_the_milestone_its_brief(self):
        step = ref_id(self.plan, 1)
        out = self.repo.build_ok("milestone", "--step", step, "--passes", "edge-cases")
        milestone = printed_id(out)
        self.assertEqual(out, f"{milestone} planned from {step}: edge-cases")
        self.assertEqual(self.repo.field(milestone, "Brief"), self.new_brief)

    def test_status_shows_next_step_notes(self):
        self.repo.build_ok("note", self.open_entry, "finish the parser")
        out = self.implementation()
        self.assertIn(f"**Next-step notes:**\n- {self.short(self.open_entry)} Old open entry: finish the parser", out)
        self.assertNotIn("Handoff notes", out)

    def test_the_overview_plan_reads_a_brief_column(self):
        with open(paths.overview(self.repo.path), "w") as f:
            f.write(
                f"# Overview\n\n## Plan\n\n| Piece | Brief | Built |\n|---|---|---|\n| 1 Piece one | {self.new_brief} | not started |\n| 2 Piece two | none | not started |\n"
            )
        code, out = self.repo.status("--focus", "design")
        self.assertEqual(code, 0, out)
        self.assertIn(f"- 1 Piece one ({self.short(self.new_brief)}): not ready: no design check", out)
        self.assertIn("- 2 Piece two: no brief", out)


class WhenAShortIdStatusPrintedIsWrittenBackTests(BuildWordsCase):
    def setUp(self):
        super().setUp()
        self.printed = self.short(self.new_brief)
        write_record(self.repo.path, 4, "plan", "The plan", body=f"1. Piece one, brief {self.printed}. Done: when three is built.")

    def test_a_milestone_from_a_plan_step_naming_it_takes_its_brief(self):
        milestone = printed_id(self.repo.build_ok("milestone", "--step", f"{self.short(self.plan)}.1", "--passes", "edge-cases"))
        self.assertEqual(self.repo.field(milestone, "Brief"), self.new_brief)

    def test_the_overview_plans_brief_cell_reads_it(self):
        with open(paths.overview(self.repo.path), "w") as f:
            f.write(f"# Overview\n\n## Plan\n\n| Piece | Brief | Built |\n|---|---|---|\n| 1 Piece one | {self.printed} | not started |\n")
        code, out = self.repo.status("--focus", "design")
        self.assertEqual(code, 0, out)
        self.assertIn(f"- 1 Piece one ({self.printed}): not ready: no design check", out)


if __name__ == "__main__":
    unittest.main()
