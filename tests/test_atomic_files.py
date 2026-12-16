import os
import stat
import sys
import unittest

from helpers import SCRIPTS, TempCase

sys.path.insert(0, SCRIPTS)
from atomic_files import read_text, write_atomic, write_text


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


class ReadTextTests(TempCase):
    def setUp(self):
        super().setUp()
        self.target = self.path("in.md")

    def test_raises_for_a_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            read_text(self.target)

    def test_raises_for_an_empty_path(self):
        with self.assertRaises(FileNotFoundError):
            read_text("")

    def test_returns_missing_for_a_missing_file(self):
        self.assertEqual(read_text(self.target, missing=""), "")
        self.assertIsNone(read_text(self.target, missing=None))

    def test_returns_missing_for_an_empty_path(self):
        self.assertEqual(read_text(None, missing="none"), "none")

    def test_keeps_the_text_as_it_is(self):
        write_atomic(self.target, "  x\n\n")
        self.assertEqual(read_text(self.target), "  x\n\n")

    def test_strips_on_request(self):
        write_atomic(self.target, "  x\n\n")
        self.assertEqual(read_text(self.target, strip=True), "x")


class WriteTextTests(TempCase):
    def test_creates_the_parent_directory(self):
        target = os.path.join(self.path("a"), "b", "out.md")
        write_text(target, "hello\n")
        self.assertEqual(read_text(target), "hello\n")

    def test_replaces_an_existing_file_and_leaves_no_temporary_file(self):
        target = self.path("out.md")
        write_text(target, "old\n")
        write_text(target, "new\n")
        self.assertEqual(read_text(target), "new\n")
        self.assertEqual(os.listdir(self.tmp), ["out.md"])


if __name__ == "__main__":
    unittest.main()
