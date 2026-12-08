import sys
import unittest

from helpers import SCRIPTS, RunCase

sys.path.insert(0, SCRIPTS)
import records

progress = records.load_script("progress.py")


class StateTest(RunCase):
    def setUp(self):
        super().setUp()
        self.write_plan()

    def test_state_counts_the_raw_files_written(self):
        self.write("raw/rollout.md", "done\n")
        self.assertEqual(progress.state(self.run_dir)[:2], ("reviewing", "1/2"))

    def test_state_counts_verify_files_but_not_batch_files(self):
        self.confirm(7)
        self.write("verify-batches/1.md", "# verify batch 1\nfindings: 7\n")
        self.assertEqual(progress.state(self.run_dir)[:2], ("verifying", "1 checked"))


if __name__ == "__main__":
    unittest.main()
