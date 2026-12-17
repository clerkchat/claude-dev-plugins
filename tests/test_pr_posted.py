import json
import os
import unittest
from unittest import mock

from helpers import TempCase, exit_message, run_in_subprocess, run_ok
import paths
import loading

pr_posted = loading.load_script("pr-posted.py")

URL = "https://github.com/clerk/api/pull/42"
COMMENT_URL = f"{URL}#issuecomment-1"
NEW_COMMENT_URL = "https://github.com/clerk/api/pull/57#issuecomment-3"


class PrPostedCase(TempCase):
    def setUp(self):
        super().setUp()
        self.wt = self.path("wt")
        os.makedirs(self.wt)

    def write_raw(self, path_of, text):
        os.makedirs(paths.ledger(self.wt), exist_ok=True)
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


class PostedDiscussionCase(PrPostedCase):
    def setUp(self):
        super().setUp()
        pr_posted.record(self.wt, 42, URL)


class PostedDiscussionTest(PostedDiscussionCase):
    def test_nothing_is_read_before_an_item_is_recorded(self):
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})

    def test_reads_back_the_item_and_link_recorded(self):
        pr_posted.record_posted_discussion(self.wt, "01-retries.md", COMMENT_URL)
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": COMMENT_URL})

    def test_a_later_record_of_the_same_item_replaces_the_earlier(self):
        pr_posted.record_posted_discussion(self.wt, "01-retries.md", f"{URL}#issuecomment-0")
        pr_posted.record_posted_discussion(self.wt, "01-retries.md", COMMENT_URL)
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": COMMENT_URL})

    def test_keeps_the_comments_of_two_items(self):
        pr_posted.record_posted_discussion(self.wt, "01-retries.md", COMMENT_URL)
        pr_posted.record_posted_discussion(self.wt, "02-naming.md", f"{URL}#issuecomment-2")
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": COMMENT_URL, "02-naming.md": f"{URL}#issuecomment-2"})

    def test_a_line_that_is_not_an_item_and_link_is_skipped(self):
        self.write_raw(paths.pr_discussion_posted, f"garbage\n01-retries.md\t42\t{COMMENT_URL}\n")
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": COMMENT_URL})

    def test_a_line_with_an_empty_link_is_skipped(self):
        self.write_raw(paths.pr_discussion_posted, "01-retries.md\t42\t\n")
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})

    def test_a_line_with_an_empty_item_is_skipped(self):
        self.write_raw(paths.pr_discussion_posted, f"\t42\t{COMMENT_URL}\n")
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})

    def test_an_item_recorded_on_another_pull_request_is_not_read(self):
        self.write_raw(paths.pr_discussion_posted, f"01-retries.md\t41\t{COMMENT_URL}\n")
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})

    def test_an_unreadable_record_raises_rather_than_reading_as_empty(self):
        os.makedirs(paths.pr_discussion_posted(self.wt))
        with self.assertRaises(OSError):
            pr_posted.read_posted_discussion(self.wt)

    def test_refuses_an_item_given_as_a_path(self):
        self.assertIn("bare file name", record_refusal(self.wt, ".clerk-dev/pr-discussion/01-retries.md"))

    def test_refuses_an_item_name_outside_the_item_pattern(self):
        self.assertIn("bare file name", record_refusal(self.wt, "02-why $(curl x).md"))


def record_refusal(worktree, item):
    return exit_message(pr_posted.record_posted_discussion, worktree, item, COMMENT_URL)


class WhenTheBranchGetsANewPullRequestTest(PostedDiscussionCase):
    def setUp(self):
        super().setUp()
        pr_posted.record_posted_discussion(self.wt, "01-retries.md", COMMENT_URL)
        pr_posted.record(self.wt, 57, "https://github.com/clerk/api/pull/57")

    def test_starts_with_nothing_posted(self):
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})

    def test_reads_an_item_posted_on_the_new_one(self):
        pr_posted.record_posted_discussion(self.wt, "01-retries.md", NEW_COMMENT_URL)
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": NEW_COMMENT_URL})


class WhenNoPullRequestIsRecordedTest(PrPostedCase):
    def test_record_refuses(self):
        self.assertIn("no pull request is recorded", record_refusal(self.wt, "01-retries.md"))

    def test_reconcile_refuses(self):
        self.assertIn("no pull request is recorded", exit_message(pr_posted.reconcile_discussion, self.wt, {"comments": []}))

    def test_nothing_is_read(self):
        self.write_raw(paths.pr_discussion_posted, f"01-retries.md\t42\t{COMMENT_URL}\n")
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})


def marked_body(item, text="Should retries back off?"):
    return f"{pr_posted.discussion_marker(item)}\n\n{text}\n"


class MarkedItemTest(unittest.TestCase):
    def test_reads_back_the_item_of_its_marker(self):
        self.assertEqual(pr_posted.marked_item(marked_body("01-retries.md")), "01-retries.md")

    def test_a_body_without_a_marker_has_no_item(self):
        self.assertIsNone(pr_posted.marked_item("Should retries back off?"))

    def test_a_marker_below_the_first_line_does_not_count(self):
        self.assertIsNone(pr_posted.marked_item("Quoting it:\n" + marked_body("01-retries.md")))

    def test_an_empty_body_has_no_item(self):
        self.assertIsNone(pr_posted.marked_item(""))


def conversation_comment(body, url=COMMENT_URL):
    return {"body": body, "url": url}


def review_comment(body, url=COMMENT_URL):
    return {"body": body, "html_url": url}


class ReconcileDiscussionTest(PostedDiscussionCase):
    def test_records_a_marked_conversation_comment(self):
        pr_posted.reconcile_discussion(self.wt, {"comments": [conversation_comment(marked_body("01-retries.md"))]})
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": COMMENT_URL})

    def test_records_a_marked_review_comment(self):
        pr_posted.reconcile_discussion(self.wt, [review_comment(marked_body("01-retries.md"))])
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {"01-retries.md": COMMENT_URL})

    def test_ignores_an_unmarked_comment(self):
        pr_posted.reconcile_discussion(self.wt, {"comments": [conversation_comment("LGTM")]})
        self.assertEqual(pr_posted.read_posted_discussion(self.wt), {})

    def test_returns_the_items_it_recorded(self):
        comments = [review_comment(marked_body("01-retries.md")), review_comment("LGTM", f"{URL}#discussion_r2")]
        self.assertEqual(pr_posted.reconcile_discussion(self.wt, comments), ["01-retries.md"])


class PrPostedCommandTest(PrPostedCase):
    def test_record_then_show_prints_the_number_and_link(self):
        run_ok("pr-posted", "record", self.wt, "--number", 42, "--url", URL)
        self.assertEqual(run_ok("pr-posted", "show", self.wt), f"42\t{URL}")

    def test_show_prints_nothing_when_none_was_posted(self):
        self.assertEqual(run_ok("pr-posted", "show", self.wt), "")


class PostedDiscussionCommandTest(PostedDiscussionCase):
    def test_record_discussion_then_discussion_prints_the_item_and_link(self):
        run_ok("pr-posted", "record-discussion", self.wt, "--item", "01-retries.md", "--url", COMMENT_URL)
        self.assertEqual(run_ok("pr-posted", "discussion", self.wt), f"01-retries.md\t{COMMENT_URL}")

    def test_reconcile_discussion_prints_each_item_it_recorded(self):
        payload = json.dumps({"comments": [conversation_comment(marked_body("01-retries.md"))]})
        self.assertEqual(run_in_subprocess("pr-posted", "reconcile-discussion", self.wt, input=payload)[1], "01-retries.md\n")


class SignBodyTest(PrPostedCase):
    def sign(self, body, version="9.8.7"):
        self.write_raw(paths.pr_body, body)
        with mock.patch.object(pr_posted, "plugin_version", return_value=version):
            pr_posted.sign_body(self.wt)
        with open(paths.pr_body(self.wt)) as f:
            return f.read()

    def test_ends_the_body_with_the_assisted_by_line(self):
        self.assertEqual(
            self.sign("## Summary\n\nAdds retries.\n"), "## Summary\n\nAdds retries.\n\n<sub>Description assisted by Matthias' clerk-dev 9.8.7</sub>\n"
        )

    def test_leaves_the_version_out_when_none_is_readable(self):
        self.assertTrue(self.sign("Adds retries.\n", version=None).endswith("\n\n<sub>Description assisted by Matthias' clerk-dev</sub>\n"))

    def test_replaces_the_line_of_an_earlier_post(self):
        once = self.sign("Adds retries.\n", version="1.0.0")
        self.assertEqual(self.sign(once, version="2.0.0"), "Adds retries.\n\n<sub>Description assisted by Matthias' clerk-dev 2.0.0</sub>\n")

    def test_keeps_a_quoted_line_above_the_end_of_the_body(self):
        quoted = "```\n<sub>Description assisted by Matthias' clerk-dev 1.0.0</sub>\n```\n"
        self.assertEqual(
            self.sign(f"Adds the line:\n\n{quoted}"), f"Adds the line:\n\n{quoted}\n<sub>Description assisted by Matthias' clerk-dev 9.8.7</sub>\n"
        )

    def test_the_command_signs_the_body_in_place(self):
        self.write_raw(paths.pr_body, "Adds retries.\n")
        run_ok("pr-posted", "sign-body", self.wt)
        with open(paths.pr_body(self.wt)) as f:
            self.assertIn("\n\n<sub>Description assisted by Matthias' clerk-dev", f.read())


if __name__ == "__main__":
    unittest.main()
