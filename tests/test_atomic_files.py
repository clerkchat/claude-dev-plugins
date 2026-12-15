import os
import stat
import sys
import unittest

from helpers import SCRIPTS, TempCase

sys.path.insert(0, SCRIPTS)
from atomic_files import write_atomic


class WriteAtomicTests(TempCase):
    def setUp(self):
        super().setUp()
        self.target = self.path("out.md")

    def test_writes_the_text_and_leaves_no_temporary_file(self):
        write_atomic(self.target, "hello\n")
        self.assertEqual(open(self.target).read(), "hello\n")
        self.assertEqual(os.listdir(self.tmp), ["out.md"])

    def test_replaces_an_existing_file(self):
        write_atomic(self.target, "old\n")
        write_atomic(self.target, "new\n")
        self.assertEqual(open(self.target).read(), "new\n")

    def test_the_file_is_private_by_default(self):
        write_atomic(self.target, "x")
        self.assertEqual(stat.S_IMODE(os.stat(self.target).st_mode), 0o600)

    def test_a_given_mode_is_narrowed_by_the_umask(self):
        umask = os.umask(0o022)
        try:
            write_atomic(self.target, "x", mode=0o666)
        finally:
            os.umask(umask)
        self.assertEqual(stat.S_IMODE(os.stat(self.target).st_mode), 0o644)

    def test_exclusive_refuses_an_existing_file_and_keeps_it(self):
        write_atomic(self.target, "old\n")
        with self.assertRaises(FileExistsError):
            write_atomic(self.target, "new\n", exclusive=True)
        self.assertEqual(open(self.target).read(), "old\n")
        self.assertEqual(os.listdir(self.tmp), ["out.md"])

    def test_exclusive_writes_a_new_file(self):
        write_atomic(self.target, "new\n", exclusive=True)
        self.assertEqual(open(self.target).read(), "new\n")


if __name__ == "__main__":
    unittest.main()
