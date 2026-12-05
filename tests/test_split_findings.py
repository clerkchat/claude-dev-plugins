import os
import re
import unittest

from helpers import RunCase, defect, run_ok


class SplitFindingsTest(RunCase):
    def setUp(self):
        super().setUp()
        self.write_merged(defect(3, "a.py"), defect(7, "b.py"), defect(12, "c.py"))
        self.kept, self.rest = self.path("kept.md"), self.path("rest.md")
        self.out = run_ok("split-findings", os.path.join(self.run_dir, "merged.md"), "--keep", "3,12", "-o", self.kept, "--rest", self.rest)

    def ids_in(self, path):
        with open(path, encoding="utf-8") as f:
            return re.findall(r"^- id: (\d+)$", f.read(), re.M)

    def test_writes_the_listed_findings_to_kept(self):
        self.assertEqual(self.ids_in(self.kept), ["3", "12"])

    def test_writes_the_others_to_rest(self):
        self.assertEqual(self.ids_in(self.rest), ["7"])

    def test_reports_how_many_it_kept(self):
        self.assertEqual(self.out.strip(), "kept 2 of 3")


if __name__ == "__main__":
    unittest.main()
