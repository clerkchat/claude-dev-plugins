import os
import unittest

from helpers import TempCase, run_ok
import paths
import records

pr_posted = records.load_script("pr-posted.py")

URL = "https://github.com/clerk/api/pull/42"
COMMENT_URL = f"{URL}#issuecomment-1"


class PrPostedCase(TempCase):
    def setUp(self):
        super().setUp()
        self.wt = self.path("wt")
        os.makedirs(self.wt)

    def write_raw(self, path_of, text):
        os.makedirs(paths.ledger(self.wt))
        with open(path_of(self.wt), "w") as f:
            f.write(text)


class PrPostedTest(PrPostedCase):
    def test_nothing_is_read_before_a_pull_request_is_recorded(self):
        self.assertIsNone(pr_posted.read(self.wt))

    def test_reads_back_the_number_and_link_recorded(self):
        pr_posted.record(self.wt, 42, URL)
        self.assertEqual(pr_posted.read(self.wt), (42, URL))

    def test_a_later_record_replaces_the_earlier(self):
        pr_posted.record(self.wt, 41, "https://github.com/clerk/api/pull/41")
        pr_posted.record(self.wt, 42, URL)
        self.assertEqual(pr_posted.read(self.wt), (42, URL))

    def test_a_file_that_is_not_a_number_and_link_reads_as_nothing(self):
        self.write_raw(paths.pr_posted, "garbage\n")
        self.assertIsNone(pr_posted.read(self.wt))

    def test_a_number_of_non_decimal_digits_reads_as_nothing(self):
        self.write_raw(paths.pr_posted, f"\u00b2\t{URL}\n")
        self.assertIsNone(pr_posted.read(self.wt))


class PrCommentsTest(PrPostedCase):
    def test_nothing_is_read_before_a_comment_is_recorded(self):
        self.assertEqual(pr_posted.read_comments(self.wt), {})

    def test_reads_back_the_item_and_link_recorded(self):
        pr_posted.record_comment(self.wt, "01-retries.md", COMMENT_URL)
        self.assertEqual(pr_posted.read_comments(self.wt), {"01-retries.md": COMMENT_URL})

    def test_a_later_record_of_the_same_item_replaces_the_earlier(self):
        pr_posted.record_comment(self.wt, "01-retries.md", f"{URL}#issuecomment-0")
        pr_posted.record_comment(self.wt, "01-retries.md", COMMENT_URL)
        self.assertEqual(pr_posted.read_comments(self.wt), {"01-retries.md": COMMENT_URL})

    def test_keeps_the_comments_of_two_items(self):
        pr_posted.record_comment(self.wt, "01-retries.md", COMMENT_URL)
        pr_posted.record_comment(self.wt, "02-naming.md", f"{URL}#issuecomment-2")
        self.assertEqual(pr_posted.read_comments(self.wt), {"01-retries.md": COMMENT_URL, "02-naming.md": f"{URL}#issuecomment-2"})

    def test_a_line_that_is_not_an_item_and_link_is_skipped(self):
        self.write_raw(paths.pr_comments, f"garbage\n01-retries.md\t{COMMENT_URL}\n")
        self.assertEqual(pr_posted.read_comments(self.wt), {"01-retries.md": COMMENT_URL})


class PrPostedCommandTest(PrPostedCase):
    def test_record_then_show_prints_the_number_and_link(self):
        run_ok("pr-posted", "record", self.wt, "--number", 42, "--url", URL)
        self.assertEqual(run_ok("pr-posted", "show", self.wt), f"42\t{URL}")

    def test_show_prints_nothing_when_none_was_posted(self):
        self.assertEqual(run_ok("pr-posted", "show", self.wt), "")

    def test_record_comment_then_comments_prints_the_item_and_link(self):
        run_ok("pr-posted", "record-comment", self.wt, "--item", "01-retries.md", "--url", COMMENT_URL)
        self.assertEqual(run_ok("pr-posted", "comments", self.wt), f"01-retries.md\t{COMMENT_URL}")


if __name__ == "__main__":
    unittest.main()
