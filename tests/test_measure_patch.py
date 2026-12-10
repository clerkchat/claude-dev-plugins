from helpers import TempCase, run_ok, write_file
from markdown_text import table_rows

PATCH = "diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
LOCKFILE_PATCH = "diff --git a/yarn.lock b/yarn.lock\n--- a/yarn.lock\n+++ b/yarn.lock\n@@ -1 +1 @@\n-a\n+b\n"


class ScopeTableTests(TempCase):
    def scope_table(self, patch):
        write_file(self.path("all.patch"), patch)
        run_ok("measure-patch", self.path("all.patch"), "--md", self.path("scope-table.md"))
        with open(self.path("scope-table.md")) as f:
            return f.read()

    def test_the_tables_read_back_as_rows(self):
        rows = table_rows(self.scope_table(PATCH + LOCKFILE_PATCH))
        self.assertEqual([(row["file"], row.get("reason")) for row in rows], [("yarn.lock", "glob *.lock"), ("src/a.py", None)])

    def test_the_excluded_table_has_a_none_row_when_nothing_is_excluded(self):
        self.assertIn({"file": "none", "tokens": "", "lines": "", "reason": ""}, table_rows(self.scope_table(PATCH)))

    def test_the_columns_are_padded(self):
        self.assertIn("| file | tokens | lines | reason |\n| ---- | ------ | ----- | ------ |\n| none |        |       |        |", self.scope_table(PATCH))
