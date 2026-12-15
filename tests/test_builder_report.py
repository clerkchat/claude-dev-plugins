import os
import re
import unittest

from helpers import PLUGIN

REPORT_LINES = [
    "status",
    "size",
    "scope",
    "files",
    "tests",
    "summary",
    "requirements",
    "decisions",
    "choices",
    "questions",
    "deviations",
    "edge cases raised",
    "refactor",
    "rollout",
    "cleanups",
    "follow-ups",
    "contract",
    "findings",
]


def read(*parts):
    with open(os.path.join(PLUGIN, *parts), encoding="utf-8") as f:
        return f.read()


def report_block():
    return re.search(r"```\n(status: .*?)```", read("agents", "builder.md"), re.S).group(1)


class BuilderReportTest(unittest.TestCase):
    def setUp(self):
        self.lines = re.findall(r"^([a-z -]+): ", report_block(), re.M)

    def test_lists_its_lines_in_order(self):
        self.assertEqual(self.lines, REPORT_LINES)

    def test_puts_edge_cases_raised_between_deviations_and_refactor(self):
        at = self.lines.index("edge cases raised")
        self.assertEqual(self.lines[at - 1 : at + 2], ["deviations", "edge cases raised", "refactor"])

    def test_never_stops_on_an_edge_case_raised(self):
        self.assertIn("never makes `status` `stopped`", report_block())

    def test_puts_cleanups_between_rollout_and_follow_ups(self):
        at = self.lines.index("cleanups")
        self.assertEqual(self.lines[at - 1 : at + 2], ["rollout", "cleanups", "follow-ups"])


class CleanupsReaderTest(unittest.TestCase):
    def test_building_reads_the_cleanups_line(self):
        self.assertIn("`cleanups:`", read("skills", "building", "SKILL.md"))

    def test_review_fix_names_the_cleanup_it_filed(self):
        self.assertIn("cleanup filed", read("skills", "review-fix", "SKILL.md"))

    def test_review_fix_ties_it_to_the_cleanups_line(self):
        self.assertIn("cleanups:", read("skills", "review-fix", "SKILL.md"))


class EdgeCasesRaisedReaderTest(unittest.TestCase):
    def test_builder_points_at_the_writing_code_section(self):
        self.assertIn("Edge cases the code already tolerates", " ".join(read("agents", "builder.md").split()))

    def test_writing_code_names_the_line_and_the_consensus(self):
        text = read("skills", "writing-code", "SKILL.md")
        self.assertIn("`edge cases raised:`", text)
        self.assertIn("one `path:line` per side", text)

    def test_building_reads_the_line_and_records_each_entry_as_a_discuss_item(self):
        text = " ".join(read("skills", "building", "SKILL.md").split())
        self.assertIn("`edge cases raised:`", text)
        self.assertIn("--instruction Discuss --note", text)

    def test_building_walks_the_discuss_list_with_a_repository_rule(self):
        self.assertIn("--scope repo --from <the item>", " ".join(read("skills", "building", "SKILL.md").split()))

    def test_pass_keeps_a_raised_edge_case_out_of_its_items(self):
        self.assertIn("it is raised, not listed", " ".join(read("skills", "pass", "SKILL.md").split()))


if __name__ == "__main__":
    unittest.main()
