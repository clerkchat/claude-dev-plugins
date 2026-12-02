import hashlib
import os
import re
import unittest

from helpers import (
    TempCase,
    feature_md_link,
    read_feature_md,
    run_ok,
    write_feature_md,
    write_file,
    write_log,
    write_legacy_record,
)
import build
import items
import passes
import paths
import records

SPEC_BODY = "## Requirements\n\n1. {a}.\n2. {b}.\n\n## Baseline\n\nClean."


def read_file(path):
    with open(path) as f:
        return f.read()


def frontmatter(path):
    head = read_file(path).split("---\n")[1]
    return dict(line.split(": ", 1) for line in head.splitlines())


class OldRecordsCase(TempCase):
    def setUp(self):
        super().setUp()
        self.root = self.registered_repo("hub", with_origin=False).path
        write_feature_md(self.root)
        write_legacy_record(self.root, "R1", "decision", "Decision one", body="## Decision\n\nOne.")
        write_legacy_record(self.root, "R2", "spec", "Spec two", body=SPEC_BODY.format(a="Two one", b="Two two"))

    def records(self, *args):
        return run_ok("records", args[0], self.root, *args[1:])

    def record_file(self, name):
        return os.path.join(paths.records_dir(self.root), name)


class RecordsTests(OldRecordsCase):
    def test_old_records_are_listed_by_their_types_prefix(self):
        lines = self.records("list").splitlines()
        self.assertTrue(lines[0].startswith("DEC-1 decision: Decision one"), lines)
        self.assertTrue(lines[1].startswith("BRIEF-2 brief: Spec two"), lines)

    def test_any_form_of_the_number_finds_the_record(self):
        want = self.record_file("R2.md")
        for text in ("R2", "r2", "BRIEF-2", "brief2", "DEC-2", "2"):
            with self.subTest(text=text):
                self.assertEqual(self.records("path", text), want)

    def test_a_new_record_is_written_in_the_new_form(self):
        out = self.records("new", "decision", "Decision three", "--from", "r1,brief2,p4,this session", "--supersedes", "R1")
        path = out.split()[1]
        self.assertTrue(out.startswith("DEC-3 "), out)
        self.assertTrue(path.endswith("003-decision-decision-three.md"))
        meta = frontmatter(path)
        self.assertEqual(meta["id"], "DEC-3")
        self.assertEqual(meta["from"], "DEC-1, BRIEF-2, PASS-4, this session")
        self.assertEqual(meta["supersedes"], "DEC-1")
        self.assertIn("# DEC-3. Decision three", read_file(path))

    def test_superseding_an_old_record_keeps_its_own_id(self):
        self.records("new", "decision", "Decision three", "--supersedes", "R1")
        meta = frontmatter(self.record_file("R1.md"))
        self.assertEqual(meta["id"], "R1")
        self.assertEqual(meta["superseded_by"], "DEC-3")

    def test_old_and_new_records_share_one_sequence(self):
        self.records("new", "spec", "Spec three")
        out = self.records("new", "plan", "The plan")
        self.assertTrue(out.startswith("PLAN-4 "), out)

    def test_old_citations_read_in_the_new_form(self):
        write_legacy_record(self.root, "R3", "decision", "Decision three", "superseded", "from: R1, P4\nsuperseded_by: R5\n")
        write_legacy_record(self.root, "R5", "decision", "Decision five", "active", "supersedes: R3\n")
        line = next(l for l in self.records("list").splitlines() if l.startswith("DEC-3 "))
        self.assertIn("from: DEC-1, PASS-4; superseded_by: DEC-5", line)

    def test_names_reads_old_and_new_forms(self):
        out = self.records("names", "R1", "dec-1", "BRIEF-2.1", "R2.2", "R9").splitlines()
        self.assertEqual(
            out,
            [
                "R1: decision: Decision one",
                "dec-1: decision: Decision one",
                "BRIEF-2.1: requirement of BRIEF-2: Two one",
                "R2.2: requirement of BRIEF-2: Two two",
                "R9: unknown",
            ],
        )


class NotFoundTests(OldRecordsCase):
    def refusal(self, find, *args):
        with self.assertRaises(SystemExit) as raised:
            find(*args)
        return raised.exception.code

    def test_every_find_refuses_a_missing_id_with_one_message(self):
        refusals = [
            self.refusal(records.find, records.hub(self.root), "dec9"),
            self.refusal(build.find, [], "build9"),
            self.refusal(passes.find, [], "pass9"),
            self.refusal(items.find, [], "defer9"),
        ]
        self.assertEqual(refusals, ["DEC-9 not found", "BUILD-9 not found", "PASS-9 not found", "DEFER-9 not found"])


class CheckTests(OldRecordsCase):
    def setUp(self):
        super().setUp()
        checks = paths.checks_dir(self.root)
        write_file(
            os.path.join(checks, "R2-1.md"),
            "# Check\n\nChecked against: R2, R1.\n\n- [ ] Q1. Old question\n  - Weight: settle-first\n",
        )
        write_file(
            os.path.join(checks, "BRIEF-2-2.md"),
            "# Check\n\nChecked against: BRIEF-2.\n\n- [ ] Q-1. New question\n  - Weight: minor\n",
        )

    def test_the_header_reader_returns_the_kind_and_the_records_a_design_check_names(self):
        import records

        self.assertEqual(records.check_header("# Check\n\nChecked against: R2, R1.\n\n- [ ] Q1. x\n"), (records.DESIGN_CHECK, ["R2", "R1"]))

    def test_the_header_reader_returns_no_records_without_a_header(self):
        import records

        self.assertEqual(records.check_header("# Check\n"), (records.DESIGN_CHECK, []))

    def check_link(self, name):
        return feature_md_link(self.root, os.path.join(paths.checks_dir(self.root), name))

    def test_the_index_names_checks_in_the_new_form_and_links_their_files(self):
        self.records("index")
        text = read_feature_md(self.root)
        self.assertIn(f"| [BRIEF-2-1]({self.check_link('R2-1.md')}) | BRIEF-2, DEC-1 | 1 | 0 |", text)
        self.assertIn(f"| [BRIEF-2-2]({self.check_link('BRIEF-2-2.md')}) | BRIEF-2 | 1 | 0 |", text)

    def test_questions_in_either_form_are_named(self):
        out = self.records("names", "BRIEF-2-1.Q-1", "R2-1.Q1", "R2-2.Q-1", "brief-2-2", "BRIEF-2-3").splitlines()
        self.assertEqual(
            out,
            [
                "BRIEF-2-1.Q-1: design question: Old question",
                "R2-1.Q1: design question: Old question",
                "R2-2.Q-1: design question: New question",
                "brief-2-2: design check of BRIEF-2",
                "BRIEF-2-3: unknown",
            ],
        )

    def test_the_digest_cites_open_questions_by_the_new_check_name(self):
        out = self.records("digest")
        self.assertIn("- BRIEF-2-1.Q1 (settle-first): Old question", out)
        self.assertIn("- BRIEF-2-2.Q-1 (minor): New question", out)


class OverviewTests(OldRecordsCase):
    def overview(self, stamp):
        write_file(paths.overview(self.root), f"# Overview\n\n{stamp}\n\nBody.\n")

    def old_basis(self):
        key = "R1:active::Decision one|R2:active::Spec two"
        return hashlib.sha1(key.encode()).hexdigest()[:10]

    def test_an_overview_stamped_before_the_new_forms_stays_current(self):
        self.overview(f"Generated 2026-10-01 through R2 (basis {self.old_basis()}). Do not edit.")
        self.assertIn("current (through BRIEF-2)", self.records("overview-status"))

    def test_a_stamp_cites_the_last_record_in_the_new_form(self):
        self.overview("")
        self.assertEqual(self.records("stamp-overview"), "overview stamped through BRIEF-2")
        self.assertIn("current (through BRIEF-2)", self.records("overview-status"))

    def test_with_no_records_the_stamp_reads_none_and_the_old_sentinel_still_reads(self):
        for name in os.listdir(paths.records_dir(self.root)):
            os.remove(os.path.join(paths.records_dir(self.root), name))
        empty = hashlib.sha1(b"").hexdigest()[:10]
        self.overview(f"Generated 2026-10-01 through R0 (basis {empty}). Do not edit.")
        self.assertIn("current (through R0)", self.records("overview-status"))
        self.assertEqual(self.records("stamp-overview"), "overview stamped through none")
        self.assertIn("current (through none)", self.records("overview-status"))


class BuildLogTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        write_legacy_record(self.repo.path, "R2", "spec", "Spec two", body=SPEC_BODY.format(a="Two one", b="Two two"))
        write_legacy_record(self.repo.path, "R3", "plan", "The plan", body="1. Piece one, spec R2. Done: when two is built.")
        self.c1 = self.repo.commit("feat: two one")
        write_log(
            self.repo.path,
            "- [x] B1. Two one\n  - Spec: R2\n  - Requirements: 1 done\n  - Status: done\n"
            f"  - Commit: {self.c1}\n  - Subject: feat: two one\n  - Started: 2026-10-01\n\n"
            "- [ ] M1. Piece one\n  - Spec: R2\n  - Plan: R3.1\n  - Passes: edge-cases\n  - Started: 2026-10-01\n",
        )

    def test_a_new_entry_follows_the_old_numbers_in_the_new_form(self):
        out = self.repo.build_ok("add", "Two two", "--brief", "brief2", "--reqs", "BRIEF-2.2")
        self.assertEqual(out, "BUILD-2 handed off: BRIEF-2 requirements 2")
        self.assertIn("- [ ] BUILD-2. Two two\n  - Brief: BRIEF-2\n", self.repo.log_text())
        self.assertIn("- [x] B1. Two one\n  - Brief: R2\n", self.repo.log_text())

    def test_old_and_new_entries_count_toward_one_spec(self):
        self.repo.build_ok("add", "Two two", "--spec", "R2", "--reqs", "R2.2")
        c2 = self.repo.commit("feat: two two")
        self.repo.build_ok("done", "B2", "--commit", c2)
        self.assertEqual(self.repo.build_ok("progress"), "BRIEF-2 Spec two: 2 of 2 requirements done")
        self.assertEqual(self.repo.build_ok("progress", "--spec", "r2"), "BRIEF-2 Spec two: 2 of 2 requirements done")

    def test_entries_are_found_by_any_form(self):
        for text in ("B1", "b1", "BUILD-1", "build1", "1"):
            with self.subTest(text=text):
                self.assertEqual(self.repo.build_ok("relink", text, "--commit", self.c1), f"B1 re-linked to {self.c1}")
        self.assertEqual(self.repo.build_ok("skip", "mile1", "edge-cases", "--why", "covered"), "M1: edge-cases skipped")

    def test_a_new_milestone_cites_the_plan_step_in_the_new_form(self):
        out = self.repo.build_ok("milestone", "--step", "r3.1", "--passes", "edge-cases")
        self.assertEqual(out, "MILE-2 planned from PLAN-3.1: edge-cases")
        self.assertIn("- [ ] MILE-2. Piece one, spec R2\n  - Brief: BRIEF-2\n  - Plan: PLAN-3.1\n", self.repo.log_text())

    def test_a_pass_on_the_spec_in_either_form_counts_for_the_milestone(self):
        write_file(
            paths.passes(self.repo.path),
            "- [ ] PASS-1. edge-cases on BRIEF-2\n  - Piece: BRIEF-2\n  - Status: open\n",
        )
        self.assertIn("edge-cases: PASS-1 open", self.repo.build_ok("milestones"))

    def test_records_built_cite_old_entries_in_the_new_form(self):
        self.repo.build_ok("built", "R3.1", "--commit", self.c1)
        write_log(
            self.repo.path,
            self.repo.log_text() + "\n- [x] B9. Old record entry\n  - Record: R3.1\n  - Status: done\n  - Started: 2026-10-01\n",
        )
        out = self.repo.build_ok("records").splitlines()
        self.assertEqual(out, [f"PLAN-3.1 built in {self.c1} (BUILD-2)", "PLAN-3.1 built in no commit logged (B9)"])


class ItemListTests(TempCase):
    def setUp(self):
        super().setUp()
        self.root = self.path("items")
        write_file(
            paths.deferred(self.root),
            "# Deferred\n\n- [ ] D3. An old gap.\n  - From: this session\n  - Path: none\n  - Open: all\n  - Status: open\n",
        )

    def test_a_new_deferred_item_follows_the_old_numbers_in_the_new_form(self):
        out = run_ok("deferred", "add", self.root, "A new gap", "--from", "this session", "--path", "p", "--open", "o")
        self.assertTrue(out.startswith("DEFER-4 added"), out)

    def test_an_old_item_is_closed_by_any_form(self):
        for text in ("defer3", "D3"):
            with self.subTest(text=text):
                run_ok("deferred", "reopen", self.root, text)
                run_ok("deferred", "close", self.root, text, "--ref", "done")
                self.assertIn("- [x] D3. An old gap.", read_file(paths.deferred(self.root)))


class PassStepTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        write_legacy_record(self.repo.path, "R5", "spec", "Spec five", body=SPEC_BODY.format(a="Five one", b="Five two"))
        write_legacy_record(self.repo.path, "R9", "spec", "Spec nine", body=SPEC_BODY.format(a="Nine one", b="Nine two"))
        head = self.repo.head()
        write_log(self.repo.path, "- [ ] M1. Piece five\n  - Spec: R5\n  - Passes: edge-cases\n  - Started: 2026-10-01\n")
        entries = [f"- [ ] P{n}. tests on R9\n  - Piece: R9\n  - Status: abandoned\n" for n in range(2, 12)]
        write_file(
            paths.passes(self.repo.path),
            f"- [ ] P1. edge-cases on R5\n  - Piece: R5\n  - Status: open\n  - Start: {head}\n\n"
            + "\n".join(entries)
            + f"\n- [ ] P12. tests on R9\n  - Piece: R9\n  - Status: open\n  - Start: {head}\n",
        )

    def test_a_pass_whose_id_starts_another_does_not_hide_its_step(self):
        code, out = self.repo.status("--focus", "implementation")
        self.assertEqual(code, 0, out)
        self.assertIn("Finish pass P12", out)
        self.assertNotIn("Finish pass P1 ", out)


if __name__ == "__main__":
    unittest.main()
