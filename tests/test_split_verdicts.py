import os
import unittest

from helpers import RunCase, run_files, run_script

CONFIRMED = "id: 7 | verdict: confirmed | confidence: 85 | note: The guard is missing."
ADJUSTED = "id: 9 | verdict: adjusted | confidence: 55 | severity: minor | origin: existing | fix_size: small | note: Only on retry."
REJECTED = "id: 14 | verdict: rejected | confidence: 20 | note: The caller checks first."
VALID_BLOCKS = (CONFIRMED, ADJUSTED, REJECTED)


def without_id(block):
    return run_files.VERDICT_LINE.match(block).group(2).strip()


class SplitVerdictsCase(RunCase):
    def write_batch(self, *blocks, findings="7, 9, 14", number=2):
        header = [f"# verify batch {number}", "model: sonnet  effort: medium  started: 10:00  finished: 10:06"]
        if findings is not None:
            header.append(f"findings: {findings}")
        header.append("usage: unknown")
        self.write(f"verify-batches/{number}.md", "\n".join(header) + "\n\nMy verdicts follow.\n\n" + "".join(f"{block}\n" for block in blocks))

    def split(self, *args):
        self.code, self.out = run_script("split-verdicts", self.run_dir, *args)

    def has_verdict(self, merged_id):
        return os.path.exists(run_files.verify_path(self.run_dir, merged_id))


class WhenEveryBlockIsValid(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(*VALID_BLOCKS)
        self.split()

    def test_writes_the_block_without_its_id_then_the_model_and_the_batch_file(self):
        self.assertEqual(self.read("verify/9.md"), f"{without_id(ADJUSTED)}\nmodel: sonnet  batch: verify-batches/2.md\n")

    def test_reads_back_as_the_verdicts_the_same_lines_give(self):
        expected = {int(run_files.VERDICT_LINE.match(block).group(1)): run_files.parse_verdict(without_id(block)) for block in VALID_BLOCKS}
        self.assertEqual(run_files.read_verdicts(self.run_dir), expected)

    def test_reports_every_verdict_written(self):
        self.assertEqual(self.out, "verify-batches/2.md: wrote 3 of 3 verdicts")

    def test_exits_0(self):
        self.assertEqual(self.code, 0)


class WhenAListedIdHasNoBlock(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(CONFIRMED, REJECTED)
        self.split()

    def test_writes_no_file_for_it(self):
        self.assertFalse(self.has_verdict(9))

    def test_writes_the_others(self):
        self.assertEqual(sorted(run_files.read_verdicts(self.run_dir)), [7, 14])

    def test_names_it(self):
        self.assertEqual(self.out, "verify-batches/2.md: wrote 2 of 3 verdicts\nno verdict for: 9")

    def test_exits_1(self):
        self.assertEqual(self.code, 1)


class WritesNoFileForABlock(SplitVerdictsCase):
    def assert_no_verdict_for_9(self, *blocks):
        self.write_batch(CONFIRMED, *blocks, REJECTED)
        self.split()
        self.assertFalse(self.has_verdict(9))

    def test_with_an_unknown_verdict_word(self):
        self.assert_no_verdict_for_9("id: 9 | verdict: plausible | confidence: 55 | note: Maybe.")

    def test_with_no_verdict_word(self):
        self.assert_no_verdict_for_9("id: 9 | confidence: 55 | note: Maybe.")

    def test_with_no_confidence(self):
        self.assert_no_verdict_for_9("id: 9 | verdict: confirmed | note: Maybe.")

    def test_with_a_confidence_above_100(self):
        self.assert_no_verdict_for_9("id: 9 | verdict: confirmed | confidence: 150 | note: Maybe.")

    def test_for_an_id_answered_twice(self):
        self.assert_no_verdict_for_9(ADJUSTED, ADJUSTED)

    def test_whose_confidence_appears_only_in_its_note(self):
        self.assert_no_verdict_for_9("id: 9 | verdict: confirmed | note: The reviewer's confidence: 90 was too high.")


class WhenANoteEndsInInlineCode(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.block = "id: 7 | verdict: confirmed | confidence: 80 | note: the guard in `parse_verdict`"
        self.write_batch(self.block, ADJUSTED, REJECTED)
        self.split()

    def test_keeps_its_closing_backtick(self):
        self.assertEqual(self.read("verify/7.md").split("\n")[0], without_id(self.block))


class WhenBlocksAreSetAsAListOrInBackticks(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(f"- {CONFIRMED}", f"* `{ADJUSTED}`", f"3. `{REJECTED}`")
        self.split()

    def test_writes_each_block_as_if_it_were_bare(self):
        self.assertEqual(self.read("verify/9.md"), f"{without_id(ADJUSTED)}\nmodel: sonnet  batch: verify-batches/2.md\n")

    def test_exits_0(self):
        self.assertEqual(self.code, 0)


class WhenABlockAnswersAnIdTheHeaderDoesNotList(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(*VALID_BLOCKS, "id: 21 | verdict: confirmed | confidence: 90 | note: Not asked.")
        self.split()

    def test_writes_no_file_for_it(self):
        self.assertFalse(self.has_verdict(21))

    def test_exits_0_since_every_listed_id_was_answered(self):
        self.assertEqual(self.code, 0)


class WhenAVerifyFileExists(SplitVerdictsCase):
    EARLIER = "verdict: rejected | confidence: 10 | note: Judged alone.\nmodel: sonnet  usage: unknown\n"

    def setUp(self):
        super().setUp()
        self.write("verify/9.md", self.EARLIER)
        self.write_batch(*VALID_BLOCKS)
        self.split()

    def test_keeps_it(self):
        self.assertEqual(self.read("verify/9.md"), self.EARLIER)

    def test_counts_its_id_as_answered(self):
        self.assertEqual(self.code, 0)


class WhenTheHeaderHasNoFindingsLine(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(*VALID_BLOCKS, findings=None)
        self.split()

    def test_writes_nothing(self):
        self.assertFalse(os.path.exists(run_files.verify_dir(self.run_dir)))

    def test_says_so(self):
        self.assertEqual(self.out, "verify-batches/2.md: no merged ids on a findings: line in its header, nothing written")

    def test_exits_1(self):
        self.assertEqual(self.code, 1)


class WhenTheFindingsLineListsNoIds(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(*VALID_BLOCKS, findings="")
        self.split()

    def test_writes_nothing(self):
        self.assertFalse(os.path.exists(run_files.verify_dir(self.run_dir)))

    def test_exits_1(self):
        self.assertEqual(self.code, 1)


class WithOut(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(*VALID_BLOCKS)
        self.replay = self.path("replay")
        self.split("--out", self.replay)

    def test_writes_the_verify_files_there(self):
        self.assertTrue(os.path.exists(run_files.verify_file(self.replay, 9)))

    def test_leaves_the_run_untouched(self):
        self.assertFalse(os.path.exists(run_files.verify_dir(self.run_dir)))


class WhenTheRunHasSeveralBatchFiles(SplitVerdictsCase):
    def setUp(self):
        super().setUp()
        self.write_batch(REJECTED, findings="14", number=10)
        self.write_batch(CONFIRMED, findings="7", number=2)

    def test_splits_every_batch_file_in_number_order_by_default(self):
        self.split()
        self.assertEqual(self.out, "verify-batches/2.md: wrote 1 of 1 verdicts\nverify-batches/10.md: wrote 1 of 1 verdicts")

    def test_splits_only_the_batch_files_named(self):
        self.split(os.path.join(run_files.verify_batches_dir(self.run_dir), "10.md"))
        self.assertEqual(list(run_files.read_verdicts(self.run_dir)), [14])


if __name__ == "__main__":
    unittest.main()
