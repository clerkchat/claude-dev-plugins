import re
import sys
import unittest

from helpers import (
    SCRIPTS,
    TempCase,
    check_id,
    check_path,
    feature_md_link,
    question_id,
    read_feature_md,
    record_id,
    run_ok,
    run_script,
    short_id,
    survey_id,
    write_feature_md,
    write_file,
    write_record,
    write_survey,
)

sys.path.insert(0, SCRIPTS)
import markdown_text
import record_files

SURVEY = """# Survey: src/export

Surveyed 2026-10-30: src/export. For: {target}. Lenses: tech-debt, tenancy.

- [ ] Q-1. Extract the export query helper
  - Lens: tech-debt
  - Kind: refactor
  - Weight: do-first
  - Status: open
- [ ] Q-2. Tenant missing on the export job
  - Lens: tenancy
  - Kind: trap
  - Weight: worth-doing
  - Status: open
"""

BRIEF_BODY = "## Requirements\n\n1. Five one.\n\n## Baseline\n\nClean."


def section(text, heading):
    m = re.search(rf"^# {heading}\n(.*?)(?=^# |\Z)", text, re.S | re.M)
    return m.group(1) if m else ""


class SurveyFileCase(TempCase):
    target = None

    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work", with_origin=False)
        self.root = self.repo.path
        write_feature_md(self.root)
        self.brief = write_record(self.root, 5, "brief", "Spec five", body=BRIEF_BODY)
        self.design_check = check_id(self.brief, 1)
        self.survey_id = write_survey(self.root, 1, SURVEY.format(target=self.target or self.brief))
        self.survey = check_path(self.root, self.survey_id)

    def status(self, *args):
        code, out = self.repo.status(*args)
        self.assertEqual(code, 0, out)
        return out

    def short(self, canonical):
        return short_id(self.root, canonical)

    def index(self):
        run_ok("records", "index", self.root)
        return read_feature_md(self.root)

    def survey_row(self, cells):
        return [f"[{self.survey_id}]({feature_md_link(self.root, self.survey)})", *(cell.strip() for cell in cells.split("|"))]

    def check_rows(self):
        return [list(row.values()) for row in markdown_text.table_rows(markdown_text.section(self.index(), "Checks"))]


class SurveyHeaderTests(SurveyFileCase):
    def test_the_header_reader_returns_a_survey_and_its_for_record(self):
        with open(self.survey) as f:
            self.assertEqual(record_files.check_header(f.read()), (record_files.SURVEY, [self.brief]))

    def test_the_index_lists_the_survey_under_checks_with_its_record(self):
        self.assertIn(self.survey_row(f"{self.brief} | 2 | 0"), self.check_rows())

    def test_names_glosses_the_survey(self):
        self.assertEqual(run_ok("records", "names", self.root, self.survey_id), f"{self.short(self.survey_id)}: survey of src/export")

    def test_names_glosses_an_item_of_the_survey(self):
        item = question_id(self.survey_id, 2)
        self.assertEqual(run_ok("records", "names", self.root, item), f"{self.short(item)}: item 2 of survey of src/export: Tenant missing on the export job")


class SurveyItemTests(SurveyFileCase):
    def test_changing_an_item_keeps_the_header(self):
        run_ok("items", "status", self.survey, "q1", "fixed")
        self.assertEqual(markdown_text.parse(self.survey)[0]["id"], self.survey_id)


class SurveyForNoRecordTests(SurveyFileCase):
    target = "none"

    def test_the_index_lists_paths_as_its_records(self):
        self.assertIn(self.survey_row("paths | 2 | 0"), self.check_rows())

    def test_no_brief_counts_it_as_its_design_check(self):
        self.assertIn(f"- {self.short(self.brief)} Spec five: not ready: no design check", self.status("--focus", "design"))


class SurveyNamesUnknownTests(SurveyFileCase):
    def test_a_survey_whose_file_is_missing_is_unknown(self):
        self.assertEqual(run_ok("records", "names", self.root, survey_id(9)), f"{survey_id(9)}: unknown")

    def test_an_item_id_that_is_not_in_the_file_is_unknown(self):
        item = question_id(self.survey_id, 9)
        self.assertEqual(run_ok("records", "names", self.root, item), f"{item}: unknown")

    def test_an_item_of_a_missing_survey_is_unknown(self):
        item = question_id(survey_id(9), 1)
        self.assertEqual(run_ok("records", "names", self.root, item), f"{item}: unknown")


class WrappedHeaderTests(unittest.TestCase):
    def test_a_surveyed_line_that_wraps_before_for_still_names_its_record(self):
        brief = record_id("brief", 85)
        text = f"# Survey: x\n\nSurveyed 2026-11-03: {brief}, src/a.py,\nsrc/b.py. For: {brief}. Lenses: tech debt.\n"
        self.assertEqual(record_files.check_header(text, survey_id(2)), (record_files.SURVEY, [brief]))

    def test_a_checked_line_that_wraps_in_its_record_list_names_every_record(self):
        first, second = record_id("brief", 85), record_id("brief", 86)
        text = f"# Check\n\nChecked 2026-11-03: {first},\n{second}. Lenses: tech debt.\n"
        self.assertEqual(record_files.check_header(text, check_id(first, 1)), (record_files.DESIGN_CHECK, [first, second]))

    def test_a_surveyed_line_does_not_read_a_for_from_the_next_paragraph(self):
        for gap in ("\n\n", "\n  \n", "\r\n\r\n"):
            with self.subTest(gap=repr(gap)):
                text = f"Surveyed 2026-11-03: src/a.py.{gap}For: {record_id('brief', 9)}.\n"
                self.assertEqual(record_files.check_header(text, survey_id(2)), (record_files.SURVEY, []))


class SurveyWithoutSurveyedLineTests(SurveyFileCase):
    def setUp(self):
        super().setUp()
        write_survey(self.root, 1, "# Survey: src/export\n\nSurveyed on some day.\n")

    def test_the_header_reader_reads_the_file_as_a_survey_by_its_name(self):
        self.assertEqual(record_files.check_header("Surveyed on some day.\n", survey_id(1)), (record_files.SURVEY, []))

    def test_the_index_lists_it_as_a_survey_of_paths(self):
        self.assertIn(self.survey_row("paths | 0 | 0"), self.check_rows())

    def test_a_design_check_without_a_checked_line_stays_a_design_check(self):
        self.assertEqual(record_files.check_header("# Check\n", self.design_check), (record_files.DESIGN_CHECK, []))


class SurveyStatusTests(SurveyFileCase):
    def test_a_survey_for_a_brief_is_not_its_design_check(self):
        self.assertIn(f"- {self.short(self.brief)} Spec five: not ready: no design check", self.status("--focus", "design"))

    def test_the_feature_lists_the_survey_items_open(self):
        self.assertIn(f"- survey items open in {self.short(self.survey_id)} (survey of src/export): 2", self.status())

    def test_the_feature_counts_no_design_questions(self):
        out = self.status()
        self.assertNotIn("design questions open", out)
        self.assertNotIn("open design question", out)


class SurveyDigestTests(SurveyFileCase):
    def setUp(self):
        super().setUp()
        self.digest = run_ok("records", "digest", self.root)

    def test_lists_the_open_items_under_open_survey_items(self):
        self.assertEqual(
            section(self.digest, "Open survey items").strip().splitlines(),
            [
                f"- {question_id(self.survey_id, 1)} (do-first): Extract the export query helper",
                f"- {question_id(self.survey_id, 2)} (worth-doing): Tenant missing on the export job",
            ],
        )

    def test_lists_no_survey_item_as_a_design_question(self):
        self.assertNotIn(self.survey_id, section(self.digest, "Open design questions"))


class SurveyBoxCheckedButStatusOpenTests(SurveyFileCase):
    def setUp(self):
        super().setUp()
        with open(self.survey) as f:
            text = f.read()
        write_file(self.survey, text.replace("- [ ] Q-1.", "- [x] Q-1."))

    def test_the_index_counts_the_item_open(self):
        self.assertIn(self.survey_row(f"{self.brief} | 2 | 0"), self.check_rows())

    def test_the_feature_counts_the_item_open(self):
        self.assertIn(f"- survey items open in {self.short(self.survey_id)} (survey of src/export): 2", self.status())

    def test_the_digest_lists_the_item_open(self):
        digest = run_ok("records", "digest", self.root)
        self.assertIn(f"- {question_id(self.survey_id, 1)} (do-first)", section(digest, "Open survey items"))


class ValidateSurveyItemsTests(SurveyFileCase):
    def setUp(self):
        super().setUp()
        with open(self.survey) as f:
            self.text = f.read().replace("  - Kind: refactor\n", "  - Kind: refactor\n  - Where: /repo/src/export/job.ts:42\n")

    def validate(self, text=None):
        write_file(self.survey, self.text if text is None else text)
        return run_script("items", "validate", self.survey)

    def test_a_valid_survey_passes(self):
        code, out = self.validate()
        self.assertEqual(code, 0, out)

    def test_a_weight_with_a_trailing_note_passes(self):
        code, out = self.validate(self.text.replace("Weight: do-first", "Weight: do-first (the next change needs it)"))
        self.assertEqual(code, 0, out)

    def test_rejects_a_weight_of_a_design_check(self):
        code, out = self.validate(self.text.replace("Weight: do-first", "Weight: settle-first"))
        self.assertNotEqual(code, 0)
        self.assertIn("Q-1: weight", out)

    def test_rejects_a_kind_other_than_refactor_or_trap(self):
        code, out = self.validate(self.text.replace("Kind: trap", "Kind: bug"))
        self.assertNotEqual(code, 0)
        self.assertIn("Q-2: kind", out)

    def test_rejects_a_relative_where(self):
        code, out = self.validate(self.text.replace("/repo/src/export/job.ts:42", "src/export/job.ts:42"))
        self.assertNotEqual(code, 0)
        self.assertIn("Q-1: where", out)

    def test_rejects_a_where_without_a_line(self):
        code, out = self.validate(self.text.replace("/repo/src/export/job.ts:42", "/repo/src/export/job.ts"))
        self.assertNotEqual(code, 0)
        self.assertIn("Q-1: where", out)


class ValidateDesignCheckWeightTests(SurveyFileCase):
    def setUp(self):
        super().setUp()
        self.check = check_path(self.root, self.design_check)

    def validate(self, weight):
        write_file(self.check, f"# Check\n\nChecked 2026-10-30: {self.brief}.\n\n- [ ] Q-1. A question\n  - Weight: {weight}\n  - Status: open\n")
        return run_script("items", "validate", self.check)

    def test_accepts_a_design_check_weight(self):
        code, out = self.validate("worth-settling")
        self.assertEqual(code, 0, out)

    def test_rejects_a_survey_weight(self):
        code, out = self.validate("do-first")
        self.assertNotEqual(code, 0)
        self.assertIn("Q-1: weight", out)


if __name__ == "__main__":
    unittest.main()
