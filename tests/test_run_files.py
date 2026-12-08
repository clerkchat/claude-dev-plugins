import io
import os
import sys
import unittest
from contextlib import redirect_stderr
from unittest import mock

from helpers import SCRIPTS, PLAN, SLICES, RunCase, TempCase, build_id, defect, finding_id, init_repo, plan_md, write_file, write_finding_rows

sys.path.insert(0, SCRIPTS)
import ids
import paths
import run_files


class RawLensTest(unittest.TestCase):
    def test_names_the_lens_in_the_header(self):
        self.assertEqual(run_files.raw_lens("raw/security-entities.md", "# security on all\n"), "security")

    def test_falls_back_to_the_stem_without_part_or_number_suffix(self):
        self.assertEqual(run_files.raw_lens("raw/security-part2.md", "no header"), "security")


class LineSpanTest(unittest.TestCase):
    def test_names_a_single_line(self):
        self.assertEqual(run_files.line_span(3, 3), "3")

    def test_names_a_range(self):
        self.assertEqual(run_files.line_span(3, 5), "3-5")

    def test_names_the_start_when_there_is_no_end(self):
        self.assertEqual(run_files.line_span(3, None), "3")

    def test_names_the_start_when_the_end_is_empty(self):
        self.assertEqual(run_files.line_span("3", ""), "3")


class TsvCase(RunCase):
    FIELDS = ("status", "ref")

    def tsv_path(self):
        return os.path.join(self.run_dir, "t.tsv")

    def written(self):
        with open(self.tsv_path(), encoding="utf-8") as fh:
            return fh.read()


class ReadRowsTest(TsvCase):
    def parse(self, text, **kw):
        self.write("t.tsv", text)
        return run_files.read_rows(self.tsv_path(), **kw)

    def test_reads_nothing_from_a_missing_file(self):
        self.assertEqual(run_files.read_rows(self.tsv_path()), [])

    def test_skips_the_header(self):
        self.assertEqual(self.parse("merged_id\tstatus\n3\tfixed\n"), [["3", "fixed"]])

    def test_strips_the_cells(self):
        self.assertEqual(self.parse("3\t fixed \n"), [["3", "fixed"]])

    def test_keeps_the_empty_cells(self):
        self.assertEqual(self.parse("3\t\tabc\n"), [["3", "", "abc"]])

    def test_takes_the_rows_a_key_function_accepts(self):
        self.assertEqual(self.parse("thread:1\t4\nbad\t5\n", key=lambda text: text if text.startswith("thread:") else None), [["thread:1", "4"]])


class WriteRowsTest(TsvCase):
    def test_writes_the_header_then_the_rows(self):
        run_files.write_rows(self.tsv_path(), ["a", "b"], [["1", "2"]])
        self.assertEqual(self.written(), "a\tb\n1\t2\n")

    def test_writes_no_header_when_none_is_given(self):
        run_files.write_rows(self.tsv_path(), None, [["1", "2"]])
        self.assertEqual(self.written(), "1\t2\n")

    def test_creates_the_directories_of_the_path(self):
        path = os.path.join(self.run_dir, "deep", "er", "t.tsv")
        run_files.write_rows(path, None, [["1"]])
        self.assertEqual(run_files.read_rows(path), [["1"]])

    def test_replaces_a_tab_or_a_line_break_in_a_cell_with_a_space(self):
        run_files.write_rows(self.tsv_path(), None, [["1", "a\tb\nc\rd"]])
        self.assertEqual(self.written(), "1\ta b c d\n")

    def test_replaces_the_file_it_wrote_before(self):
        run_files.write_rows(self.tsv_path(), None, [["1"], ["2"]])
        run_files.write_rows(self.tsv_path(), None, [["3"]])
        self.assertEqual(self.written(), "3\n")


class WhenWritingRowsFailsTest(TsvCase):
    def setUp(self):
        super().setUp()
        run_files.write_rows(self.tsv_path(), None, [["1"]])

    def rows_that_fail(self):
        yield ["2"]
        raise OSError("disk full")

    def test_keeps_the_rows_written_before_when_the_rows_fail_partway(self):
        with self.assertRaises(OSError):
            run_files.write_rows(self.tsv_path(), None, self.rows_that_fail())
        self.assertEqual(self.written(), "1\n")

    def test_leaves_no_partial_file_when_the_replace_fails(self):
        with mock.patch.object(run_files.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            run_files.write_rows(self.tsv_path(), None, [["2"]])
        self.assertEqual(os.listdir(self.run_dir), ["t.tsv"])


class ReadKeyedTest(TsvCase):
    def parse(self, text, **kw):
        self.write("t.tsv", text)
        return run_files.read_keyed(self.tsv_path(), self.FIELDS, **kw)

    def test_skips_the_header_and_keys_rows_by_merged_id(self):
        self.assertEqual(self.parse("merged_id\tstatus\tref\n3\tfixed\tabc\n"), {3: {"status": "fixed", "ref": "abc"}})

    def test_fills_an_empty_cell_from_the_defaults(self):
        self.assertEqual(self.parse("3\t\tabc\n", defaults={"status": "open"})[3]["status"], "open")

    def test_strips_the_cells(self):
        self.assertEqual(self.parse("3\t fixed \tabc\n")[3]["status"], "fixed")

    def test_takes_string_keys(self):
        self.assertEqual(self.parse("thread:1\t4\n", key=str), {"thread:1": {"status": "4", "ref": ""}})

    def test_skips_a_row_with_only_a_key(self):
        self.assertEqual(self.parse("3\n"), {})

    def test_ignores_a_cell_past_the_known_fields(self):
        self.assertEqual(self.parse("3\tfixed\tabc\textra\n"), {3: {"status": "fixed", "ref": "abc"}})


class WriteKeyedTest(TsvCase):
    ROWS = {5: {"status": "open"}, 2: {"status": "fixed", "ref": "abc"}}

    def write_rows(self, rows=None, **kw):
        run_files.write_keyed(self.tsv_path(), self.FIELDS, rows or self.ROWS, **kw)
        return self.written()

    def test_writes_the_header_and_the_rows_by_key(self):
        self.assertEqual(self.write_rows(), "merged_id\tstatus\tref\n2\tfixed\tabc\n5\topen\t\n")

    def test_names_the_key_column(self):
        self.assertTrue(self.write_rows(header="number").startswith("number\tstatus\tref\n"))

    def test_writes_no_header(self):
        self.assertEqual(self.write_rows(header=None), "2\tfixed\tabc\n5\topen\t\n")

    def test_keeps_the_given_order(self):
        self.assertEqual(self.write_rows(header=None, order=list), "5\topen\t\n2\tfixed\tabc\n")

    def test_keeps_a_cell_with_a_tab_or_a_line_break_in_its_row(self):
        rows = {2: {"status": "wont-fix", "ref": "not\tours\nreally\rso"}}
        self.assertEqual(self.write_rows(rows, header=None), "2\twont-fix\tnot ours really so\n")

    def test_reads_back_what_it_wrote(self):
        self.write_rows()
        self.assertEqual(run_files.read_keyed(self.tsv_path(), self.FIELDS), {2: {"status": "fixed", "ref": "abc"}, 5: {"status": "open", "ref": ""}})


class NumberRowsTest(RunCase):
    def test_reads_the_finding_id_merged_id_and_section_of_each_row(self):
        self.write_numbers({7: "fix", 8: "hidden"})
        self.assertEqual(run_files.number_rows(self.run_dir), [(finding_id(7), 7, "fix"), (finding_id(8), 8, "hidden")])

    def test_reads_no_rows_without_the_file(self):
        self.assertEqual(run_files.number_rows(self.run_dir), [])

    def test_keeps_the_order_of_the_rows(self):
        self.write_numbers_backwards({7: "fix", 8: "fix"})
        self.assertEqual(list(run_files.read_numbers(self.run_dir)), [8, 7])


class WhenNumbersTsvIsShapedOddlyTest(RunCase):
    HEADER = "finding\tmerged_id\tsection\n"

    def rows(self, text):
        self.write("numbers.tsv", text)
        return run_files.number_rows(self.run_dir)

    def test_reads_no_rows_from_a_header_only(self):
        self.assertEqual(self.rows(self.HEADER), [])

    def test_reads_no_rows_from_an_empty_file(self):
        self.assertEqual(self.rows(""), [])

    def test_ignores_blank_trailing_lines(self):
        self.assertEqual(self.rows(f"{self.HEADER}{finding_id(7)}\t7\tfix\n\n  \n\n"), [(finding_id(7), 7, "fix")])

    def test_reads_crlf_line_ends(self):
        text = f"finding\tmerged_id\tsection\r\n{finding_id(7)}\t7\tfix\r\n{finding_id(8)}\t8\thidden\r\n"
        self.assertEqual(self.rows(text), [(finding_id(7), 7, "fix"), (finding_id(8), 8, "hidden")])

    def test_exits_for_a_row_with_only_a_finding_id(self):
        with self.assertRaises(SystemExit) as raised:
            self.rows(f"{self.HEADER}{finding_id(7)}\n")
        self.assertEqual(str(raised.exception.code), f"{self.run_dir}/numbers.tsv: '' is not a merged id")


class WhenNumbersTsvHoldsALineInAnotherFormTest(RunCase):
    def refusal(self, row):
        self.write("numbers.tsv", f"finding\tmerged_id\tsection\n{finding_id(7)}\t7\tfix\n{row}\n")
        with self.assertRaises(SystemExit) as raised:
            run_files.read_numbers(self.run_dir)
        return str(raised.exception.code)

    def test_refuses_a_number_naming_the_file_and_the_cell(self):
        self.assertEqual(self.refusal("12\t8\tfix"), f"{self.run_dir}/numbers.tsv: '12' is not a finding id")

    def test_refuses_a_finding_id_with_a_part(self):
        self.assertIn("is not a finding id", self.refusal(f"{ids.part(finding_id(8), 1)}\t8\tfix"))

    def test_refuses_an_id_of_another_kind(self):
        self.assertIn("is not a finding id", self.refusal(f"{build_id(8)}\t8\tfix"))

    def test_refuses_a_merged_id_that_is_not_a_number(self):
        self.assertEqual(self.refusal(f"{finding_id(8)}\t#8\tfix"), f"{self.run_dir}/numbers.tsv: '#8' is not a merged id")


class FindingTextTest(unittest.TestCase):
    FINDINGS = {7: finding_id("k3f9xa2"), 8: finding_id("9bz3c0d"), 9: finding_id("9bz3e1w")}
    RUN = "/runs/20261201-1432"

    def resolved(self, text):
        return run_files.finding_id(text, self.FINDINGS, self.RUN)

    def refusal(self, text):
        with self.assertRaises(SystemExit) as raised:
            self.resolved(text)
        return str(raised.exception.code)

    def test_reads_an_id_in_capitals_without_its_hyphen(self):
        self.assertEqual(self.resolved("FK3F9"), 7)

    def test_reads_an_id_in_lowercase_with_its_hyphen(self):
        self.assertEqual(self.resolved("f-k3f9"), 7)

    def test_reads_a_number_prefix_that_only_one_finding_has(self):
        self.assertEqual(self.resolved("k3f9"), 7)

    def test_lists_the_findings_that_share_a_prefix(self):
        self.assertEqual(self.refusal("9bz3"), f"9bz3 names more than one finding; give one of them: {self.FINDINGS[8]} or {self.FINDINGS[9]}")

    def test_exits_for_a_prefix_shorter_than_ids_are_printed(self):
        self.assertEqual(self.refusal("k3f"), ids.short_prefix_refusal("k3f", ids.F))

    def test_exits_for_the_kind_alone(self):
        self.assertIn("F- names no finding of this run", self.refusal("F-"))

    def test_exits_for_a_whole_id_of_another_repository(self):
        other = ids.worktree_id("web", "feat/x", ids.F, "k3f9xa2")
        self.assertEqual(self.refusal(other), f"{other} names no finding of this run; its findings are in {self.RUN}/numbers.tsv")

    def test_exits_for_a_whole_id_of_another_branch(self):
        other = ids.worktree_id("api", "feat/y", ids.F, "k3f9xa2")
        self.assertIn(f"{other} names no finding of this run", self.refusal(other))

    def test_exits_for_empty_text(self):
        self.assertEqual(self.refusal(""), f" names no finding of this run; its findings are in {self.RUN}/numbers.tsv")

    def test_exits_for_an_id_of_another_kind(self):
        self.assertIn("names no finding of this run", self.refusal(build_id("k3f9xa2")))

    def test_exits_for_a_run_with_no_rows(self):
        with self.assertRaises(SystemExit):
            run_files.finding_id("F-k3f9", {}, self.RUN)


class FindingNameTest(unittest.TestCase):
    NUMBERS = {8: finding_id(8), 7: finding_id(7)}

    def test_names_a_finding_by_its_id(self):
        self.assertEqual(run_files.numbered(7, self.NUMBERS), finding_id(7))

    def test_names_a_finding_without_a_row_by_its_merged_id(self):
        self.assertEqual(run_files.numbered(6, self.NUMBERS), "the finding with merged id 6")

    def test_orders_findings_by_their_rows(self):
        self.assertEqual(run_files.in_number_order([7, 8], self.NUMBERS), [8, 7])

    def test_orders_a_finding_without_a_row_last(self):
        self.assertEqual(run_files.in_number_order([6, 7, 8], self.NUMBERS), [8, 7, 6])


class FindingTextsTest(unittest.TestCase):
    def test_splits_a_list_on_its_commas(self):
        self.assertEqual(run_files.finding_texts("F-k3f9,9bz3"), ["F-k3f9", "9bz3"])

    def test_keeps_a_whole_id_whose_branch_holds_a_comma(self):
        whole = ids.worktree_id("api", "feat/a,b", ids.F, "9bz3e1w")
        self.assertEqual(run_files.finding_texts(f"k3f9,{whole}"), ["k3f9", whole])

    def test_reads_a_merged_id_after_a_hash_as_no_list(self):
        self.assertIsNone(run_files.finding_texts("#7"))


class WhenAWorktreeHasRunsTest(TempCase):
    def setUp(self):
        super().setUp()
        self.worktree = self.path("api")
        self.runs = paths.runs_dir(self.worktree)

    def write_rows(self, label, *findings):
        write_finding_rows(os.path.join(self.runs, label), ((finding, mid, "fix") for mid, finding in enumerate(findings, 1)))

    def test_gives_the_finding_ids_of_every_run_once(self):
        self.write_rows("20261201-1432", finding_id(1), finding_id(2))
        self.write_rows("20261202-0900", finding_id(2), finding_id(3))
        self.assertEqual(run_files.finding_ids_in_runs(self.worktree), [finding_id(1), finding_id(2), finding_id(3)])

    def test_skips_a_run_whose_numbers_tsv_cannot_be_read(self):
        self.write_rows("20261201-1432", finding_id(1))
        write_file(os.path.join(self.runs, "20261202-0900", "numbers.tsv"), "number\tmerged_id\tsection\n12\t7\tfix\n")
        self.assertEqual(run_files.finding_ids_in_runs(self.worktree), [finding_id(1)])


class ThreadRowsTest(RunCase):
    ROW = {"comment_id": "5", "thread_id": "T5", "state": "open", "outdated": "0", "can_resolve": "1", "by_viewer": "1", "line": "3-4", "date": "2026-11-06"}

    def write_threads(self, **replies):
        run_files.write_threads(self.run_dir, {7: {**self.ROW, **replies}})

    def read_threads(self):
        with redirect_stderr(io.StringIO()):
            return run_files.read_threads(self.run_dir)

    def test_reads_back_the_replies_with_their_authors(self):
        self.write_threads(replies=[("bob", "Fair."), ("amy", "Agreed.")])
        self.assertEqual(self.read_threads()[7]["replies"], [("bob", "Fair."), ("amy", "Agreed.")])

    def test_keeps_a_reply_of_several_lines_in_one_row(self):
        self.write_threads(replies=[("bob", "Fair.\n\n- [x] Fix as recommended\ttabbed")])
        self.assertEqual(self.read_threads()[7]["replies"], [("bob", "Fair.\n\n- [x] Fix as recommended\ttabbed")])

    def test_keeps_a_reply_with_other_scripts(self):
        self.write_threads(replies=[("bob", "Gut, danke ✓")])
        self.assertEqual(self.read_threads()[7]["replies"], [("bob", "Gut, danke ✓")])

    def test_reads_a_thread_without_replies(self):
        self.write_threads()
        self.assertEqual(self.read_threads()[7]["replies"], [])

    def test_reads_back_the_other_fields(self):
        self.write_threads()
        self.assertEqual({k: v for k, v in self.read_threads()[7].items() if k != "replies"}, self.ROW)


class MalformedThreadRowTest(RunCase):
    def setUp(self):
        super().setUp()
        good = {"comment_id": "5", "replies": [("bob", "Fair.")]}
        run_files.write_threads(self.run_dir, {7: good, 8: good})

    def corrupt(self, cell):
        path = run_files.threads_path(self.run_dir)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace('[["bob", "Fair."]]', cell, 1))

    def read_threads(self):
        self.err = io.StringIO()
        with redirect_stderr(self.err):
            return run_files.read_threads(self.run_dir)

    def test_skips_a_row_whose_replies_are_not_json(self):
        self.corrupt("[not json")
        self.assertEqual(sorted(self.read_threads()), [8])

    def test_skips_a_row_whose_replies_are_not_author_and_text_pairs(self):
        self.corrupt('["bob"]')
        self.assertEqual(sorted(self.read_threads()), [8])

    def test_skips_a_row_whose_replies_are_not_a_list(self):
        self.corrupt('{"bob": "Fair."}')
        self.assertEqual(sorted(self.read_threads()), [8])

    def test_says_which_row_it_skipped(self):
        self.corrupt("[not json")
        self.read_threads()
        self.assertIn("skipped the row of merged id 7", self.err.getvalue())


class ReplyTextTest(unittest.TestCase):
    def test_joins_the_replies_on_one_line_each_with_its_author(self):
        self.assertEqual(run_files.joined_replies([("bob", "Fair."), ("amy", "Agreed.")]), "@bob: Fair.; @amy: Agreed.")

    def test_folds_the_whitespace_of_a_reply(self):
        self.assertEqual(run_files.reply_line("bob", "Fair.\n  - [x] Open"), "@bob: Fair. - [x] Open")


class PostedRowTest(unittest.TestCase):
    def test_a_posted_line_comment_has_a_thread(self):
        self.assertTrue(run_files.has_thread({"kind": "line", "comment_id": "5", "state": "posted"}))

    def test_a_review_body_posting_has_no_thread(self):
        self.assertFalse(run_files.has_thread({"kind": "body", "comment_id": "", "state": "posted"}))

    def test_a_drafted_text_has_no_thread(self):
        self.assertFalse(run_files.has_thread({"kind": "", "comment_id": "", "state": "drafted"}))

    def test_an_edited_comment_still_has_a_thread(self):
        self.assertTrue(run_files.has_thread({"kind": "line", "comment_id": "5", "state": "edited"}))

    def test_an_edited_comment_is_not_in_the_posted_state(self):
        self.assertFalse(run_files.is_posted({"kind": "line", "comment_id": "5", "state": "edited"}))


class CommitsNamedTest(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("repo"), with_origin=False)
        self.sha = self.repo.git("rev-parse", "HEAD")
        self.blob = self.repo.git("rev-parse", "HEAD:file.txt")

    def named(self, text):
        return run_files.commits_named(self.repo.path, text)

    def test_names_the_commit_of_a_short_sha(self):
        self.assertEqual(self.named(f"fixed in {self.sha[:7]}"), [self.sha])

    def test_names_the_commit_of_a_full_sha(self):
        self.assertEqual(self.named(self.sha), [self.sha])

    def test_names_each_commit_in_the_text(self):
        second = self.repo.commit("second")
        full_second = self.repo.git("rev-parse", second)
        self.assertEqual(self.named(f"{self.sha[:7]} then {second}"), [self.sha, full_second])

    def test_leaves_out_a_number_that_names_no_object(self):
        self.assertEqual(self.named("see ticket 1234567"), [])

    def test_leaves_out_an_object_that_is_not_a_commit(self):
        self.assertEqual(self.named(f"see {self.blob[:10]}"), [])

    def test_leaves_out_hex_inside_a_longer_word(self):
        self.assertEqual(self.named(f"x{self.sha[:7]}z"), [])

    def test_names_nothing_in_text_without_a_sha(self):
        self.assertEqual(self.named("the working tree"), [])


class CommitsUnknownTest(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("repo"), with_origin=False)
        self.sha = self.repo.git("rev-parse", "HEAD")

    def unknown(self, text):
        return run_files.commits_unknown(self.repo.path, text)

    def test_leaves_out_a_short_sha_the_clone_has(self):
        self.assertEqual(self.unknown(f"fixed in {self.sha[:7]}"), [])

    def test_names_a_full_sha_the_clone_lacks(self):
        self.assertEqual(self.unknown("fixed in " + "d" * 40), ["d" * 40])

    def test_names_every_unknown_token_once(self):
        self.assertEqual(self.unknown(f"deadbee, {self.sha[:7]}, 1234567 and deadbee"), ["deadbee", "1234567"])

    def test_names_nothing_in_text_without_a_sha(self):
        self.assertEqual(self.unknown("the working tree"), [])


class ClosableCase(RunCase):
    def setUp(self):
        super().setUp()
        self.write_merged(defect(1, "a.py"), defect(2, "b.py"), defect(3, "c.py", lens="credit"))
        self.posted, self.statuses, self.threads = {}, {}, {}
        self.add(1)

    def add(self, mid, status="fixed", **thread):
        self.posted[mid] = {"state": "posted", "kind": "line", "comment_id": str(900 + mid), "thread_id": f"T{mid}"}
        self.statuses[mid] = (status, "")
        self.threads[mid] = {"comment_id": str(900 + mid), "thread_id": f"T{mid}", "state": "open", "by_viewer": "1", "replies": [], **thread}
        self.save()

    def save(self):
        run_files.write_posted(self.run_dir, self.posted)
        self.write_status(self.statuses)
        run_files.write_threads(self.run_dir, self.threads)

    def closable(self):
        return sorted(run_files.closable(self.run_dir))


class ClosableTest(ClosableCase):
    def test_takes_a_posted_finding_marked_fixed_whose_thread_is_open(self):
        self.assertEqual(self.closable(), [1])

    def test_pairs_the_finding_with_its_posted_row_status_and_thread(self):
        found = run_files.closable(self.run_dir)[1]
        self.assertEqual((found.posted["comment_id"], found.status["status"], found.thread["thread_id"]), ("901", "fixed", "T1"))

    def test_takes_every_such_finding_in_order(self):
        self.add(2)
        self.assertEqual(self.closable(), [1, 2])

    def test_leaves_out_a_finding_not_marked_fixed(self):
        self.add(1, status="open")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_finding_marked_wont_fix(self):
        self.add(1, status="wont-fix")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_finding_posted_in_the_review_body(self):
        self.posted[1]["kind"] = "body"
        self.save()
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_credit(self):
        self.add(3)
        self.assertEqual(self.closable(), [1])

    def test_leaves_out_a_thread_kept_open(self):
        run_files.write_kept_open(self.run_dir, {1: {"reason": "", "date": ""}})
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_resolved_thread(self):
        self.add(1, state="resolved")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_thread_in_the_pending_review(self):
        self.add(1, state="pending")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_missing_thread(self):
        self.add(1, state="missing")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_thread_row_of_an_earlier_comment(self):
        self.add(1, comment_id="899")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_thread_the_viewer_did_not_start(self):
        self.add(1, by_viewer="0")
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_finding_without_a_thread_row(self):
        del self.threads[1]
        self.save()
        self.assertEqual(self.closable(), [])

    def test_leaves_out_a_finding_with_no_status_row(self):
        del self.statuses[1]
        self.save()
        self.assertEqual(self.closable(), [])


class KeptOpenTest(RunCase):
    def test_reads_back_the_reason_and_the_date(self):
        run_files.write_kept_open(self.run_dir, {4: {"reason": "the author wants a follow-up", "date": "2026-11-06"}})
        self.assertEqual(run_files.read_kept_open(self.run_dir), {4: {"reason": "the author wants a follow-up", "date": "2026-11-06"}})

    def test_reads_nothing_when_no_thread_was_kept_open(self):
        self.assertEqual(run_files.read_kept_open(self.run_dir), {})


class GroupRowsTest(RunCase):
    ROWS = {7: {"lead": "4", "date": "2026-11-10"}, 9: {"lead": "4", "date": "2026-11-10"}, 12: {"lead": "2", "date": "2026-11-09"}}

    def setUp(self):
        super().setUp()
        run_files.write_groups(self.run_dir, self.ROWS)
        self.groups = run_files.read_groups(self.run_dir)

    def test_reads_back_the_lead_and_the_date(self):
        self.assertEqual(self.groups, self.ROWS)

    def test_finds_the_lead_of_a_member(self):
        self.assertEqual(run_files.lead_of(self.groups, 9), 4)

    def test_finds_no_lead_for_a_finding_in_no_group(self):
        self.assertIsNone(run_files.lead_of(self.groups, 4))

    def test_lists_the_members_of_each_lead_in_order(self):
        self.assertEqual(run_files.members_of(self.groups), {2: [12], 4: [7, 9]})


class WithoutAGroupsFileTest(RunCase):
    def test_reads_no_groups(self):
        self.assertEqual(run_files.read_groups(self.run_dir), {})


class FencedLinesCase(unittest.TestCase):
    def kinds(self, *lines):
        return [kind for _, kind in run_files.fenced_lines(lines)]


class FencedLinesTest(FencedLinesCase):
    def test_marks_prose_fences_and_bodies(self):
        self.assertEqual(self.kinds("a", "```", "b", "```", "c"), ["", "fence", "body", "fence", ""])

    def test_walks_a_tilde_fence(self):
        self.assertEqual(self.kinds("~~~", "x", "~~~", "y"), ["fence", "body", "fence", ""])

    def test_holds_a_backtick_fence_inside_a_tilde_fence_as_body(self):
        self.assertEqual(self.kinds("~~~", "```", "x", "```", "~~~", "y"), ["fence", "body", "body", "body", "fence", ""])

    def test_holds_a_shorter_fence_inside_a_longer_one_as_body(self):
        self.assertEqual(self.kinds("````", "```suggestion", "x", "```", "````", "y"), ["fence", "body", "body", "body", "fence", ""])

    def test_closes_on_a_longer_fence(self):
        self.assertEqual(self.kinds("```", "x", "````", "y"), ["fence", "body", "fence", ""])

    def test_does_not_close_on_a_fence_with_an_info_string(self):
        self.assertEqual(self.kinds("```", "```js", "x"), ["fence", "body", "body"])

    def test_holds_the_rest_after_an_unclosed_fence_as_body(self):
        self.assertEqual(self.kinds("```", "a", "##### Instruction"), ["fence", "body", "body"])

    def test_holds_quoted_lines_inside_an_unquoted_fence_as_body(self):
        self.assertEqual(self.kinds("```", "> ```", "x", "```"), ["fence", "body", "body", "fence"])


class QuotedFencedLinesTest(FencedLinesCase):
    def test_marks_a_quoted_fence_and_its_body(self):
        self.assertEqual(self.kinds("> ```suggestion", "> x", "> ```", "> y"), ["fence", "body", "fence", ""])

    def test_holds_a_quoted_heading_inside_it_as_body(self):
        self.assertEqual(self.kinds("> ```", "> # x", "> ```"), ["fence", "body", "fence"])

    def test_holds_a_bare_quote_marker_inside_it_as_body(self):
        self.assertEqual(self.kinds("> ```", ">", "> ```"), ["fence", "body", "fence"])

    def test_closes_at_the_end_of_the_quoted_run(self):
        self.assertEqual(self.kinds("> ```", "> x", "", "##### Instruction"), ["fence", "body", "", ""])

    def test_reads_the_line_that_ends_the_quoted_run_on_its_own(self):
        self.assertEqual(self.kinds("> ```", "> x", "```", "y"), ["fence", "body", "fence", "body"])


class OpenFenceTest(unittest.TestCase):
    def test_reports_an_unquoted_fence_left_open(self):
        self.assertEqual(run_files.open_fence(["```", "x"]), "```")

    def test_never_reports_a_quoted_fence_left_open(self):
        self.assertEqual(run_files.open_fence(["> ```", "> x"]), "")


class ReadTargetTest(RunCase):
    def test_reads_the_target_base_and_head(self):
        self.write_target("pr 7", "abc123", "def456")
        self.assertEqual(run_files.read_target(self.run_dir), ("pr 7", "abc123", "def456"))

    def test_leaves_missing_lines_empty(self):
        self.write_target("pr 7")
        self.assertEqual(run_files.read_target(self.run_dir), ("pr 7", "", ""))

    def test_reads_nothing_without_the_file(self):
        self.assertEqual(run_files.read_target(self.run_dir), ("", "", ""))

    def test_keeps_base_and_head_in_place_after_a_blank_first_line(self):
        self.write_target("", "abc123", "def456")
        self.assertEqual(run_files.read_target(self.run_dir), ("", "abc123", "def456"))

    def test_reviewed_head_is_the_third_line(self):
        self.write_target("pr 7", "abc123", "def456 ")
        self.assertEqual(run_files.reviewed_head(self.run_dir), "def456")


class LabelOfTest(RunCase):
    def setUp(self):
        super().setUp()
        self.write("slices.md", SLICES)
        self.slices = run_files.read_slices(self.run_dir)

    def test_gives_the_label_of_a_slice(self):
        self.assertEqual(run_files.label_of(self.slices, "webhook-schema"), "Webhook schema")

    def test_derives_a_label_for_a_name_not_in_slices_md(self):
        self.assertEqual(run_files.label_of(self.slices, "billing-core"), "Billing core")


class ReadSlicesTest(RunCase):
    def setUp(self):
        super().setUp()
        self.write("slices.md", SLICES)

    def slices(self):
        return run_files.read_slices(self.run_dir)

    def test_reads_the_label_and_the_summary(self):
        self.assertEqual(self.slices().by_name["webhook-schema"].label, "Webhook schema")

    def test_joins_a_summary_continued_on_the_next_line(self):
        self.assertEqual(self.slices().by_name["webhook-schema"].summary, "new delivery-attempts table and its migration")

    def test_labels_a_slice_without_a_label_from_its_name(self):
        self.assertEqual(self.slices().by_name["delivery"], ("Delivery", "webhook intake retried through the queue"))

    def test_reads_the_order(self):
        self.assertEqual(self.slices().order, ["delivery", "webhook-schema"])

    def test_reads_an_order_written_as_a_list(self):
        self.write("slices.md", SLICES.replace("delivery, webhook-schema", "- delivery\n- webhook-schema"))
        self.assertEqual(self.slices().order, ["delivery", "webhook-schema"])

    def test_leaves_out_an_order_name_that_is_no_slice(self):
        self.write("slices.md", SLICES.replace("delivery, webhook-schema", "delivery whole webhook-schema"))
        self.assertEqual(self.slices().order, ["delivery", "webhook-schema"])

    def test_reads_the_seams(self):
        self.assertEqual(self.slices().seams, [("webhook-schema", "delivery", "the delivery-attempts row")])

    def test_reads_a_seam_whose_slice_names_are_in_backticks(self):
        self.write("slices.md", SLICES.replace("- webhook-schema -> delivery:", "- `webhook-schema` -> `delivery`:"))
        self.assertEqual(self.slices().seams, [("webhook-schema", "delivery", "the delivery-attempts row")])

    def test_reads_nothing_without_the_file(self):
        self.write("slices.md", "")
        self.assertEqual(self.slices(), ({}, [], []))


class ReadInstancesTest(RunCase):
    def test_reads_the_lens_scope_and_raw_file_in_table_order(self):
        self.write_plan()
        self.assertEqual(run_files.read_instances(self.run_dir), [("security", "entities", "raw/security-entities.md"), ("rollout", "all", "raw/rollout.md")])

    def test_ignores_a_table_outside_the_instances_section(self):
        self.write_plan(
            PLAN + "\n## Not run\n| lens | scope | patch | model | raw file |\n| --- | --- | --- | --- | --- |\n| design | all | p | opus | raw/design.md |\n"
        )
        self.assertEqual([i.lens for i in run_files.read_instances(self.run_dir)], ["security", "rollout"])

    def test_reads_none_without_a_plan(self):
        self.assertIsNone(run_files.read_instances(self.run_dir))


class ReadNotRunTest(RunCase):
    def test_reads_the_lens_and_the_cause_of_each_row(self):
        self.write_plan(plan_md([("security", "all")], [("tenancy", "quick"), ("design", "removed")]))
        self.assertEqual(run_files.read_not_run(self.run_dir), [("tenancy", "quick"), ("design", "removed")])

    def test_reads_nothing_from_a_table_without_rows(self):
        self.write_plan(plan_md([("security", "all")], []))
        self.assertEqual(run_files.read_not_run(self.run_dir), [])

    def test_reads_nothing_without_the_table(self):
        self.write_plan()
        self.assertEqual(run_files.read_not_run(self.run_dir), [])

    def test_reads_nothing_without_a_plan(self):
        self.assertEqual(run_files.read_not_run(self.run_dir), [])


class IncludedFilesTest(RunCase):
    def test_lists_the_files_with_no_exclusion_reason(self):
        self.write_files(["src/a.py", "src/b.py"], ["package-lock.json"])
        self.assertEqual(run_files.included_files(self.run_dir), ["src/a.py", "src/b.py"])

    def test_lists_nothing_without_the_file(self):
        self.assertEqual(run_files.included_files(self.run_dir), [])


class VerifyFormatTest(unittest.TestCase):
    def test_reads_the_bar_line(self):
        self.assertEqual(run_files.verdict_bar("verdict: confirmed\nbar: security: leaks\n"), "security: leaks")

    def test_reads_no_bar_without_the_line(self):
        self.assertIsNone(run_files.verdict_bar("verdict: confirmed\n"))

    def test_places_the_final_verify_file_under_final(self):
        self.assertEqual(run_files.final_verify_path("run", 4), os.path.join("run", "final", "verify", "4.md"))

    def test_reads_the_model_and_batch_of_a_split_verify_file(self):
        text = "id: 7\nmodel: sonnet  batch: verify-batches/1.md\n"
        self.assertEqual(run_files.model_line(text), run_files.ModelLine("sonnet", "verify-batches/1.md"))

    def test_reads_the_model_of_a_per_finding_verify_file(self):
        text = "verdict: confirmed\nmodel: opus  usage: 30.0k tokens, 2m 00s\n"
        self.assertEqual(run_files.model_line(text), run_files.ModelLine("opus", ""))

    def test_reads_the_unknown_model_without_a_model_line(self):
        self.assertEqual(run_files.model_line("verdict: confirmed\n"), run_files.ModelLine(run_files.UNKNOWN_MODEL, ""))

    def test_an_empty_model_is_written_as_the_unknown_model_and_reads_back(self):
        text = run_files.model_line_text(run_files.ModelLine("", "verify-batches/1.md"))
        self.assertEqual(run_files.model_line(f"verdict: confirmed\n{text}\n"), run_files.ModelLine(run_files.UNKNOWN_MODEL, "verify-batches/1.md"))

    def test_writes_the_model_line_of_a_split_verify_file(self):
        line = run_files.ModelLine("sonnet", "verify-batches/1.md")
        self.assertEqual(run_files.model_line_text(line), "model: sonnet  batch: verify-batches/1.md")

    def test_writes_no_batch_field_for_a_per_finding_verify_file(self):
        self.assertEqual(run_files.model_line_text(run_files.ModelLine("opus", "")), "model: opus")

    def test_a_written_model_line_reads_back(self):
        for line in (run_files.ModelLine("sonnet", "verify-batches/1.md"), run_files.ModelLine("opus", "")):
            with self.subTest(line=line):
                self.assertEqual(run_files.model_line(f"verdict: confirmed\n{run_files.model_line_text(line)}\n"), line)

    def test_splits_a_batch_file_at_the_first_blank_line(self):
        header, reply = run_files.split_batch("# batch\nfindings: 7, 9\n\nid: 7 | verdict: confirmed\n\nmore\n")
        self.assertEqual((header, reply), ("# batch\nfindings: 7, 9", "id: 7 | verdict: confirmed\n\nmore\n"))

    def test_lists_each_finding_of_a_batch_header_once(self):
        self.assertEqual(run_files.batch_findings("findings: 7, 9, 7"), [7, 9])

    def test_lists_no_findings_without_the_line(self):
        self.assertEqual(run_files.batch_findings("# batch"), [])


class NumberedPathsTest(RunCase):
    def test_lists_the_numbered_files_in_number_order(self):
        for name in ("10.md", "2.md", "notes.md"):
            self.write(f"verify/{name}", "")
        verify_dir = run_files.verify_dir(self.run_dir)
        self.assertEqual(run_files.numbered_paths(verify_dir), [os.path.join(verify_dir, "2.md"), os.path.join(verify_dir, "10.md")])

    def test_lists_nothing_without_the_directory(self):
        self.assertEqual(run_files.numbered_paths(run_files.verify_dir(self.run_dir)), [])


if __name__ == "__main__":
    unittest.main()
