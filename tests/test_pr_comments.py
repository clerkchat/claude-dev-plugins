import io
import os
import sys
import unittest
from collections import Counter
from contextlib import redirect_stderr
from unittest import mock

from helpers import SCRIPTS, GhRunCase, merged_md, run_ok, write_file

sys.path.insert(0, SCRIPTS)
import records
import run_files

pr_comments = records.load_script("pr-comments.py")

DATE = "2026-11-06"


def comment(gid, body, review_state, login="me"):
    return {
        "databaseId": gid,
        "author": {"login": login},
        "viewerDidAuthor": login == "me",
        "body": body,
        "url": f"u{gid}",
        "pullRequestReview": {"state": review_state},
    }


def thread(gid, state="COMMENTED", body="Looks off.", replies=(), reply_state=None, login="me", **fields):
    comments = [comment(gid, body, state, login)]
    comments += [comment(gid * 10 + n, r, reply_state or state, "you") for n, r in enumerate(replies, 1)]
    return {
        "id": f"T{gid}",
        "path": "a.py",
        "line": 3,
        "originalLine": 3,
        "isResolved": False,
        "isOutdated": False,
        "viewerCanResolve": True,
        "comments": {"nodes": comments},
        **fields,
    }


def review(gid, state, body="Summary.", login="me"):
    return {"databaseId": gid, "author": {"login": login}, "body": body, "state": state, "url": f"u{gid}"}


def conversation_comment(gid, body, login="alice"):
    return {"databaseId": gid, "author": {"login": login}, "body": body, "url": f"u{gid}"}


def pull_request(threads=(), reviews=(), total=None, comments=(), review_total=None):
    return {
        "number": 7,
        "url": "https://gh/pull/7",
        "headRefName": "feat",
        "reviewThreads": {"totalCount": len(threads) if total is None else total, "nodes": list(threads)},
        "reviews": {"totalCount": len(reviews) if review_total is None else review_total, "nodes": list(reviews)},
        "comments": {"nodes": list(comments)},
    }


def posted_row(comment_id, kind="line"):
    return {"state": "posted", "kind": kind, "comment_id": str(comment_id), "thread_id": f"T{comment_id}", "path": "a.py", "line": "3"}


class GithubItemsTest(unittest.TestCase):
    def items(self, threads=(), reviews=()):
        return [(kind, gid) for kind, gid, *_ in pr_comments.github_items(pull_request(reviews=reviews), threads)]

    def test_brings_in_the_given_threads_and_submitted_reviews(self):
        self.assertEqual(self.items([thread(1)], [review(2, "COMMENTED")]), [("thread", 1), ("review", 2)])

    def test_skips_a_pending_review(self):
        self.assertEqual(self.items(reviews=[review(2, "PENDING")]), [])

    def test_keeps_the_submitted_reviews_beside_pending_ones(self):
        self.assertEqual(self.items(reviews=[review(2, "PENDING"), review(4, "APPROVED")]), [("review", 4)])

    def test_leaves_out_a_pending_reply_on_a_submitted_thread(self):
        submitted = thread(1, replies=["Unsent draft."], reply_state="PENDING")
        self.assertEqual(pr_comments.github_items(pull_request(), [submitted])[0].replies, [])

    def test_skips_a_review_without_a_body(self):
        self.assertEqual(self.items(reviews=[review(2, "COMMENTED", body="  ")]), [])

    def test_skips_a_review_posted_by_this_plugin(self):
        items = pr_comments.github_items(pull_request(reviews=[review(2, "COMMENTED"), review(4, "COMMENTED")]), [], {"2"})
        self.assertEqual([c.gid for c in items], [4])


class SortThreadsTest(unittest.TestCase):
    def sort(self, *threads, linking=None):
        return pr_comments.sort_threads(pull_request(threads), linking or {})

    def test_imports_a_submitted_thread(self):
        self.assertEqual([t["id"] for t in self.sort(thread(1)).imported], ["T1"])

    def test_leaves_out_a_thread_of_a_pending_review(self):
        self.assertEqual(self.sort(thread(1, "PENDING")).imported, [])

    def test_counts_the_pending_threads_left_out(self):
        self.assertEqual(self.sort(thread(1, "PENDING"), thread(2, "PENDING"), thread(3)).left_out, 2)

    def test_skips_a_thread_with_no_comments(self):
        empty = {**thread(1), "comments": {"nodes": []}}
        self.assertEqual(self.sort(empty).imported, [])

    def test_links_a_thread_whose_root_comment_was_posted_under_its_finding(self):
        self.assertEqual(list(self.sort(thread(1), linking={1: 40}).linked), [40])

    def test_does_not_import_a_linked_thread(self):
        self.assertEqual(self.sort(thread(1), linking={1: 40}).imported, [])

    def test_links_a_pending_posted_thread_rather_than_leaving_it_out(self):
        self.assertEqual(self.sort(thread(1, "PENDING"), linking={1: 40}).left_out, 0)


class FoldInCase(GhRunCase):
    def setUp(self):
        super().setUp()
        self.write("merged.md", merged_md())

    def fold(self, *threads, reviews=(), comments=()):
        return pr_comments.fold_in(self.run_dir, pull_request(threads, reviews, comments=comments), DATE)


class FoldInTest(FoldInCase):
    def test_a_pending_comment_never_reaches_the_run(self):
        self.fold(thread(1, "PENDING", "Draft finding text."), reviews=[review(2, "PENDING", "Draft summary.")])
        self.assertNotIn("Draft", self.read("merged.md"))

    def test_a_submitted_comment_becomes_a_finding(self):
        self.fold(thread(1, body="Real comment."))
        self.assertIn("Real comment.", self.read("merged.md"))

    def test_returns_the_new_ids(self):
        self.assertEqual(self.fold(thread(1), reviews=[review(2, "COMMENTED")]).new_ids, [1, 2])

    def test_counts_the_pending_threads_left_out(self):
        self.assertEqual(self.fold(thread(1, "PENDING")).left_out, 1)

    def test_records_each_comment_as_seen(self):
        self.fold(thread(1))
        self.assertEqual(pr_comments.read_seen(self.run_dir), {"thread:1": {"merged_id": "1", "skipped": ""}})

    def test_keeps_the_payload_and_the_pull_request(self):
        self.fold()
        self.assertEqual(self.read("pr/pr.txt"), "7\thttps://gh/pull/7\n")

    def test_a_comment_posted_after_a_fetch_is_added_once_submitted(self):
        self.fold(thread(1, "PENDING", "Soon."))
        self.fold(thread(1, body="Soon."))
        self.assertEqual(self.read("merged.md").count("- id: "), 1)

    def test_joins_the_replies_into_the_entry(self):
        self.fold(thread(1, replies=["Fair.", "Done."]))
        self.assertIn("replies: @you: Fair.; @you: Done.", self.read("merged.md"))

    def test_counts_the_threads_past_the_first_page(self):
        folded = pr_comments.fold_in(self.run_dir, pull_request([thread(1)], total=130), DATE)
        self.assertEqual(folded.unread_threads, 129)

    def test_counts_the_reviews_past_the_first_page(self):
        folded = pr_comments.fold_in(self.run_dir, pull_request(reviews=[review(2, "APPROVED", "", "bob")], review_total=104), DATE)
        self.assertEqual(folded.unread_reviews, 103)

    def test_writes_no_threads_file_without_posted_findings(self):
        self.fold(thread(1))
        self.assertFalse(os.path.exists(run_files.threads_path(self.run_dir)))


class WhenAKnownCommentChangesTest(FoldInCase):
    def setUp(self):
        super().setUp()
        self.fold(thread(1, body="First words."))
        self.write("merged.md", self.read("merged.md").replace("```\n", "  duplicate_of: 9\n```\n"))
        self.folded = self.fold(thread(1, body="Edited words."))

    def test_counts_it_as_updated(self):
        self.assertEqual(self.folded.updated, 1)

    def test_counts_it_as_not_new(self):
        self.assertEqual(self.folded.new_ids, [])

    def test_refreshes_it_in_place(self):
        self.assertIn("Edited words.", self.read("merged.md"))

    def test_keeps_its_link(self):
        self.assertIn("duplicate_of: 9", self.read("merged.md"))


class PostedThreadCase(FoldInCase):
    def setUp(self):
        super().setUp()
        run_files.write_posted(self.run_dir, {40: posted_row(1), 41: posted_row(2, kind="range"), 42: posted_row(3, kind="body")})

    def row(self, mid):
        return run_files.read_threads(self.run_dir)[mid]


class PostedThreadTest(PostedThreadCase):
    def setUp(self):
        super().setUp()
        self.folded = self.fold(thread(1, body="Posted text.", replies=["Fair."]), thread(5, body="Their comment."))

    def test_does_not_import_it(self):
        self.assertNotIn("Posted text.", self.read("merged.md"))

    def test_does_not_mark_it_seen(self):
        self.assertNotIn("thread:1", pr_comments.read_seen(self.run_dir))

    def test_leaves_it_off_the_new_ids(self):
        self.assertEqual(self.folded.new_ids, [1])

    def test_counts_it_as_linked(self):
        self.assertEqual(self.folded.linked, 1)

    def test_still_imports_a_comment_of_someone_else(self):
        self.assertIn("Their comment.", self.read("merged.md"))

    def test_writes_its_row_under_the_finding(self):
        self.assertEqual(
            self.row(40),
            {
                "comment_id": "1",
                "thread_id": "T1",
                "state": "open",
                "outdated": "0",
                "can_resolve": "1",
                "by_viewer": "1",
                "line": "3",
                "replies": [("you", "Fair.")],
                "date": DATE,
            },
        )

    def test_marks_a_posting_the_fetch_did_not_return_missing(self):
        self.assertEqual((self.row(41)["state"], self.row(41)["thread_id"]), ("missing", "T2"))

    def test_writes_no_row_for_a_body_posting(self):
        self.assertNotIn(42, run_files.read_threads(self.run_dir))


class WhenAPostingWasDraftedButNeverSentTest(FoldInCase):
    def setUp(self):
        super().setUp()
        run_files.write_posted(self.run_dir, {40: {"state": "drafted", "kind": "", "comment_id": "", "thread_id": ""}})
        self.fold(thread(1, body="Their comment."))

    def test_imports_the_comment_as_one_of_someone_else(self):
        self.assertIn("Their comment.", self.read("merged.md"))

    def test_writes_no_thread_row_for_it(self):
        self.assertFalse(os.path.exists(run_files.threads_path(self.run_dir)))


class BodyOnlyReviewTest(FoldInCase):
    def test_does_not_import_a_review_this_run_sent_only_a_body_to(self):
        self.write("posted/pending-2.md", "")
        self.fold(reviews=[review(2, "APPROVED", "Our summary.")])
        self.assertNotIn("Our summary.", self.read("merged.md"))

    def test_does_not_import_a_review_this_run_submitted(self):
        self.write("posted/submitted-2.md", "")
        self.fold(reviews=[review(2, "APPROVED", "Our summary.")])
        self.assertNotIn("Our summary.", self.read("merged.md"))


class BodyOnlyReviewSubmittedInTheRunBeforeTest(FoldInCase):
    def setUp(self):
        super().setUp()
        prev = self.path("prev")
        write_file(os.path.join(prev, "merged.md"), merged_md())
        write_file(os.path.join(prev, "posted", "submitted-2.md"), "\n")
        self.write_matches({})
        run_ok("reconcile", prev, self.run_dir, "--seed")

    def test_does_not_import_it(self):
        self.fold(reviews=[review(2, "APPROVED", "Our summary.")])
        self.assertNotIn("Our summary.", self.read("merged.md"))


class PostedReviewTest(PostedThreadCase):
    def setUp(self):
        super().setUp()
        posted = run_files.read_posted(self.run_dir)
        posted[42]["review_id"] = "2"
        run_files.write_posted(self.run_dir, posted)
        self.folded = self.fold(reviews=[review(2, "COMMENTED", "Our summary."), review(4, "COMMENTED", "Their summary.")])

    def test_does_not_import_it(self):
        self.assertNotIn("Our summary.", self.read("merged.md"))

    def test_counts_it_as_linked(self):
        self.assertEqual(self.folded.linked, 1)

    def test_still_imports_a_review_of_someone_else(self):
        self.assertIn("Their summary.", self.read("merged.md"))


class PostedThreadStateTest(PostedThreadCase):
    def test_marks_a_resolved_thread(self):
        self.fold(thread(1, isResolved=True))
        self.assertEqual(self.row(40)["state"], "resolved")

    def test_marks_a_thread_of_the_pending_review(self):
        self.fold(thread(1, "PENDING"))
        self.assertEqual(self.row(40)["state"], "pending")

    def test_flags_an_outdated_thread(self):
        self.fold(thread(1, isOutdated=True, line=None))
        self.assertEqual((self.row(40)["outdated"], self.row(40)["line"]), ("1", ""))

    def test_records_the_lines_of_a_range_thread(self):
        self.fold(thread(1, startLine=2, line=4))
        self.assertEqual(self.row(40)["line"], "2-4")

    def test_flags_a_thread_the_viewer_cannot_resolve(self):
        self.fold(thread(1, viewerCanResolve=False))
        self.assertEqual(self.row(40)["can_resolve"], "0")

    def test_flags_a_thread_someone_else_started(self):
        self.fold(thread(1, login="amy"))
        self.assertEqual(self.row(40)["by_viewer"], "0")

    def test_rewrites_the_row_from_the_live_pull_request(self):
        self.fold(thread(1, isResolved=True))
        self.fold()
        self.assertEqual(self.row(40)["state"], "missing")


class ThreadsPastTheLimitCase(PostedThreadCase):
    def fold_past_the_limit(self):
        pr_comments.fold_in(self.run_dir, pull_request([thread(1)], total=pr_comments.THREAD_LIMIT + 1), DATE)


class WhenThePullRequestHasMoreThreadsThanWereReadTest(ThreadsPastTheLimitCase):
    def test_writes_no_missing_row_for_a_posted_thread_it_did_not_read(self):
        self.fold_past_the_limit()
        self.assertNotIn(41, run_files.read_threads(self.run_dir))

    def test_still_writes_the_row_of_a_thread_it_read(self):
        self.fold_past_the_limit()
        self.assertEqual(self.row(40)["state"], "open")


class WhenAThreadPastTheLimitWasReadBeforeTest(ThreadsPastTheLimitCase):
    def setUp(self):
        super().setUp()
        self.fold(thread(2, isResolved=True))
        self.fold_past_the_limit()

    def test_keeps_its_last_read_row(self):
        self.assertEqual(self.row(41)["state"], "resolved")


class ApplyJudgedCase(FoldInCase):
    def setUp(self):
        super().setUp()
        self.fold(thread(1), thread(2))

    def judge(self, *lines):
        self.write("judged.tsv", "".join(line + "\n" for line in lines))
        return pr_comments.apply_judged(self.run_dir, os.path.join(self.run_dir, "judged.tsv"))

    def entry(self, mid):
        return self.read("merged.md").split(f"- id: {mid}\n", 1)[1].split("\n\n", 1)[0]


class ApplyJudgedTest(ApplyJudgedCase):
    def test_links_a_comment_judged_the_same(self):
        self.judge("2\t9\tsame")
        self.assertIn("duplicate_of: 9", self.entry(2))

    def test_counts_the_links(self):
        self.assertEqual(self.judge("1\t9\tsame", "2\t8\tdifferent"), 1)

    def test_leaves_a_comment_judged_different(self):
        self.judge("2\t9\tdifferent")
        self.assertNotIn("duplicate_of", self.read("merged.md"))


class WhenTheCommentIsAlreadyLinkedTest(ApplyJudgedCase):
    def setUp(self):
        super().setUp()
        self.judge("1\t9\tsame")

    def test_keeps_its_first_link(self):
        self.judge("1\t8\tsame")
        self.assertNotIn("duplicate_of: 8", self.entry(1))


class SeenTest(GhRunCase):
    def test_reads_back_what_it_wrote(self):
        seen = {"thread:5": {"merged_id": "2", "skipped": ""}, "review:9": {"merged_id": "1", "skipped": ""}, "comment:3": {"merged_id": "", "skipped": "bot"}}
        pr_comments.write_seen(self.run_dir, seen)
        self.assertEqual(pr_comments.read_seen(self.run_dir), seen)

    def test_lists_skipped_rows_after_imported_ones(self):
        pr_comments.write_seen(self.run_dir, {"comment:3": {"merged_id": "", "skipped": "bot"}, "thread:5": {"merged_id": "2", "skipped": ""}})
        self.assertEqual(list(pr_comments.read_seen(self.run_dir)), ["thread:5", "comment:3"])

    def test_reads_a_file_of_one_column_rows_as_imported(self):
        self.write("pr/seen.tsv", "thread:5\t2\n")
        self.assertEqual(pr_comments.read_seen(self.run_dir), {"thread:5": {"merged_id": "2", "skipped": ""}})


class IsCourtesyTest(unittest.TestCase):
    def test_accepts_a_short_courtesy_phrase(self):
        self.assertTrue(all(map(pr_comments.is_courtesy, ["LGTM", "Thanks!", "Looks good to me.", "thanks, done", "Ship it", "+1", "👍", "👍🏽 👍\ufe0f"])))

    def test_rejects_a_phrase_with_more_in_it(self):
        self.assertFalse(pr_comments.is_courtesy("thanks, but rename X"))

    def test_rejects_more_than_five_words(self):
        self.assertFalse(pr_comments.is_courtesy("thanks thanks thanks thanks thanks thanks"))

    def test_rejects_an_empty_body(self):
        self.assertFalse(pr_comments.is_courtesy(" \n"))


class SkippedCommentsTest(FoldInCase):
    def test_skips_a_conversation_comment_of_a_noise_bot(self):
        folded = self.fold(comments=[conversation_comment(5, "Linked to ENG-1.", "Linear[bot]")])
        self.assertEqual((folded.new_ids, folded.skipped), ([], {"bot": 1}))

    def test_keeps_a_review_thread_of_the_same_bot(self):
        self.assertEqual(self.fold(thread(1, body="Real finding.", login="linear[bot]")).new_ids, [1])

    def test_keeps_a_conversation_comment_of_another_bot(self):
        self.assertEqual(self.fold(comments=[conversation_comment(5, "Found a bug.", "coderabbitai[bot]")]).new_ids, [1])

    def test_skips_a_courtesy_comment_of_a_human(self):
        folded = self.fold(comments=[conversation_comment(5, "LGTM")])
        self.assertEqual((folded.new_ids, folded.skipped), ([], {"courtesy": 1}))

    def test_skips_a_thread_whose_every_comment_is_courtesy(self):
        self.assertEqual(self.fold(thread(1, body="thanks!", replies=["+1"])).skipped, {"courtesy": 1})

    def test_keeps_a_courtesy_root_with_a_substantive_reply(self):
        self.assertEqual(self.fold(thread(1, body="thanks!", replies=["Please also fix b.py."])).new_ids, [1])

    def test_keeps_a_courtesy_opening_followed_by_more(self):
        self.assertEqual(self.fold(comments=[conversation_comment(5, "thanks, but rename X")]).new_ids, [1])

    def test_records_the_reason_in_seen(self):
        self.fold(comments=[conversation_comment(5, "LGTM")])
        self.assertEqual(pr_comments.read_seen(self.run_dir), {"comment:5": {"merged_id": "", "skipped": "courtesy"}})

    def test_does_not_write_a_finding_for_it(self):
        self.fold(comments=[conversation_comment(5, "LGTM")])
        self.assertNotIn("LGTM", self.read("merged.md"))


def discussion_body():
    return pr_comments.pr_posted.discussion_marker("01-retries.md") + "\n\nShould retries back off?"


class OwnDiscussionCommentsTest(FoldInCase):
    def test_skips_a_conversation_comment_that_opens_with_a_discussion_marker(self):
        folded = self.fold(comments=[conversation_comment(5, discussion_body(), "me")])
        self.assertEqual((folded.new_ids, folded.skipped), ([], {"own discussion": 1}))

    def test_skips_a_thread_whose_first_comment_opens_with_a_discussion_marker(self):
        folded = self.fold(thread(1, body=discussion_body(), replies=["Yes, exponentially."]))
        self.assertEqual((folded.new_ids, folded.skipped), ([], {"own discussion": 1}))

    def test_records_the_reason_in_seen(self):
        self.fold(comments=[conversation_comment(5, discussion_body(), "me")])
        self.assertEqual(pr_comments.read_seen(self.run_dir), {"comment:5": {"merged_id": "", "skipped": "own discussion"}})


class WhenASkippedCommentIsFetchedAgainTest(FoldInCase):
    def setUp(self):
        super().setUp()
        self.fold(comments=[conversation_comment(5, "LGTM")])
        self.folded = self.fold(comments=[conversation_comment(5, "LGTM, but fix the typo in a.py please")])

    def test_does_not_import_it_even_with_a_changed_body(self):
        self.assertEqual(self.folded.new_ids, [])

    def test_does_not_count_it_again(self):
        self.assertEqual(self.folded.skipped, {})


class ApprovalsTest(FoldInCase):
    def approvals(self):
        return {k: v["author"] for k, v in run_files.read_approvals(self.run_dir).items()}

    def test_records_an_approval_with_a_courtesy_body(self):
        self.fold(reviews=[review(2, "APPROVED", "LGTM", "bob")])
        self.assertEqual(self.approvals(), {2: "bob"})

    def test_records_an_approval_without_a_body(self):
        self.fold(reviews=[review(2, "APPROVED", "", "bob")])
        self.assertEqual(self.approvals(), {2: "bob"})

    def test_records_an_approval_that_also_becomes_a_card(self):
        folded = self.fold(reviews=[review(2, "APPROVED", "Fix a.py first.", "bob")])
        self.assertEqual((self.approvals(), folded.new_ids), ({2: "bob"}, [1]))

    def test_records_the_approvals_in_the_order_given(self):
        self.fold(reviews=[review(9, "APPROVED", "", "bob"), review(2, "APPROVED", "", "carol")])
        self.assertEqual(list(self.approvals().values()), ["bob", "carol"])

    def test_leaves_out_a_reviewer_who_later_requested_changes(self):
        self.fold(reviews=[review(2, "APPROVED", "", "bob"), review(3, "CHANGES_REQUESTED", "Not yet.", "bob")])
        self.assertEqual(self.approvals(), {})

    def test_keeps_a_reviewer_who_approved_after_requesting_changes(self):
        self.fold(reviews=[review(2, "CHANGES_REQUESTED", "Not yet.", "bob"), review(3, "COMMENTED", "Hm.", "bob"), review(4, "APPROVED", "", "bob")])
        self.assertEqual(self.approvals(), {4: "bob"})

    def test_leaves_out_a_review_that_is_not_an_approval(self):
        self.fold(reviews=[review(2, "COMMENTED", "", "bob"), review(3, "PENDING", "", "carol")])
        self.assertEqual(self.approvals(), {})

    def test_leaves_out_an_approval_this_run_posted(self):
        self.write("posted/submitted-2.md", "")
        self.fold(reviews=[review(2, "APPROVED", "Our summary.", "me")])
        self.assertEqual(self.approvals(), {})

    def test_rewrites_the_file_from_the_pull_request_each_time(self):
        self.fold(reviews=[review(2, "APPROVED", "", "bob")])
        self.fold()
        self.assertEqual(self.approvals(), {})

    def test_counts_the_approvals(self):
        self.assertEqual(self.fold(reviews=[review(2, "APPROVED", "", "bob")]).approvals, 1)

    def test_counts_a_courtesy_approval_as_skipped(self):
        self.assertEqual(self.fold(reviews=[review(2, "APPROVED", "LGTM", "bob")]).skipped, {"courtesy": 1})


class ShortlistTest(GhRunCase):
    def test_a_credit_is_never_a_candidate_for_a_comment(self):
        self.write(
            "merged.md",
            merged_md(
                "- id: 1\n  lens: credit\n  file: a.py\n  line: 1\n  title: Looks off\n  claim: Looks off here.\n",
                "- id: 2\n  lens: correctness\n  file: a.py\n  line: 1\n  title: Looks off\n  claim: Looks off here.\n",
            ),
        )
        folded = pr_comments.fold_in(self.run_dir, pull_request([thread(1, body="Looks off.")]), DATE)
        pr_comments.shortlist(self.run_dir, folded.new_ids)
        self.assertEqual(self.read("pr/candidates.tsv").split("\n")[1].split("\t")[1], "2")
        self.assertNotIn("\t1\t", self.read("pr/candidates.tsv"))


class SummaryTest(unittest.TestCase):
    def summary(self, linked=0, left_out=0, unread=0, skipped=None, approvals=0, unread_reviews=0):
        folded = pr_comments.Folded([5, 6, 7], 1, linked, left_out, unread, Counter(skipped or {}), approvals, unread_reviews)
        return pr_comments.summary(12, folded, [(5, 1, 0.5)])

    def test_counts_the_skipped_comments_by_reason(self):
        self.assertIn("1 updated, 3 skipped (2 from noise bots, 1 courtesy-only), ", self.summary(skipped={"bot": 2, "courtesy": 1}))

    def test_counts_the_own_discussion_items(self):
        self.assertIn(", 2 skipped (2 own discussion items), ", self.summary(skipped={"own discussion": 2}))

    def test_names_only_the_reasons_that_occurred(self):
        self.assertIn(", 1 skipped (1 courtesy-only), ", self.summary(skipped={"courtesy": 1}))

    def test_says_nothing_when_nothing_was_skipped(self):
        self.assertNotIn("skipped", self.summary())

    def test_adds_the_approvals(self):
        self.assertIn("1 updated, 2 approvals, ", self.summary(approvals=2))

    def test_says_approval_for_one(self):
        self.assertIn(", 1 approval, ", self.summary(approvals=1))

    def test_counts_new_updated_and_candidates(self):
        self.assertEqual(self.summary(), "PR #12: 3 new comments, 1 updated, 1 candidate links for 1 comments to judge")

    def test_adds_the_linked_count(self):
        self.assertIn("1 updated, 2 posted findings linked, ", self.summary(linked=2))

    def test_adds_the_pending_threads_left_out(self):
        self.assertIn(", 2 threads of your own pending review left out, ", self.summary(left_out=2))

    def test_adds_the_reviews_past_the_first_page(self):
        self.assertIn(", 5 reviews past the first 100 not read; the approval line may miss a later verdict", self.summary(unread_reviews=5))

    def test_adds_the_threads_past_the_first_page(self):
        self.assertIn(", 30 review threads past the first 100 not read; ", self.summary(unread=30))


class MainTest(GhRunCase):
    def run_main(self, *args):
        with mock.patch.object(sys, "argv", ["pr-comments", self.run_dir, *args]), redirect_stderr(io.StringIO()):
            pr_comments.main()

    def test_fetches_the_pull_request_and_folds_it_in(self):
        self.write("merged.md", merged_md())
        graphql = {"data": {"repository": {"pullRequest": pull_request([thread(1, body="Real comment.")])}}}
        with (
            mock.patch.object(pr_comments, "graphql", return_value=graphql),
            mock.patch.object(pr_comments, "repo_owner_name", return_value=["o", "r"]),
            redirect_stderr(io.StringIO()),
        ):
            self.run_main("--pr", "7", "--repo", self.tmp)
        self.assertIn("Real comment.", self.read("merged.md"))

    def test_makes_no_call_when_applying_judged_links(self):
        self.write("merged.md", merged_md("- id: 2\n  lens: pr-review\n  file: a.py\n  line: 1\n  claim: Looks off.\n"))
        self.write("judged.tsv", "2\t9\tsame\n")
        self.run_main("--judged", os.path.join(self.run_dir, "judged.tsv"))
        self.assertIn("duplicate_of: 9", self.read("merged.md"))


if __name__ == "__main__":
    unittest.main()
