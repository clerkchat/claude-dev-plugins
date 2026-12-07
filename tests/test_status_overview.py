import unittest

from helpers import TempCase, run_ok, write_feature_md, write_file, write_record
import paths

FEATURE_STEP = 'Refresh the feature overview: "refresh the overview".'
DESIGN_STEP = 'Refresh the overview: "refresh the overview".'


class OverviewStatusCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        for number in range(1, 6):
            write_record(self.repo.path, number, "decision", f"Record {number}")

    def stamp_overview(self):
        write_file(paths.overview(self.repo.path), "# Overview\n\nBody.\n")
        run_ok("records", "stamp-overview", self.repo.path)


class WhenTheOverviewIsStaleTests(OverviewStatusCase):
    def test_the_full_view_says_to_refresh_the_feature_overview(self):
        self.assertIn(FEATURE_STEP, self.repo.status_ok())

    def test_the_design_view_says_to_refresh_the_overview(self):
        self.assertIn(DESIGN_STEP, self.repo.status_ok("--focus", "design"))


class WhenTheOverviewIsCurrentTests(OverviewStatusCase):
    def setUp(self):
        super().setUp()
        self.stamp_overview()

    def test_the_full_view_does_not_say_to_refresh_it(self):
        self.assertNotIn(FEATURE_STEP, self.repo.status_ok())

    def test_the_design_view_does_not_say_to_refresh_it(self):
        self.assertNotIn(DESIGN_STEP, self.repo.status_ok("--focus", "design"))


if __name__ == "__main__":
    unittest.main()
