import os
import re
import unittest

from helpers import TempCase, feature_md_link, printed_id, read_feature_md, record_file, record_id, record_path, records, run_ok, run_script, write_file, write_record
import config
import paths


def headings(text, level=2):
    return re.findall(rf"^{'#' * level} .*$", text, re.M)


def section(text, heading):
    m = re.search(rf"^## {heading}\n\n(.*?)\n*(?=^## |\Z)", text, re.S | re.M)
    return m.group(1).splitlines() if m else []


class FeatureCase(TempCase):
    def setUp(self):
        super().setUp()
        self.root = self.registered_repo("work", with_origin=False).path
        self.records("start", "Phone digits", "--summary", "Faster lookups.")

    def records(self, cmd, *args):
        return run_ok("records", cmd, self.root, *args)

    def text(self):
        return read_feature_md(self.root)

    def link(self, record):
        return feature_md_link(self.root, record_path(self.root, record))


class WhenTheFeatureStartsTests(FeatureCase):
    def test_opens_with_the_name_then_says_it_is_generated(self):
        self.assertEqual(self.text().splitlines()[:3], ["# Feature: Phone digits", "", records.GENERATED])

    def test_names_the_feature(self):
        self.assertEqual(headings(self.text(), 1), ["# Feature: Phone digits"])

    def test_carries_the_summary(self):
        self.assertEqual(section(self.text(), "Summary"), ["Faster lookups."])

    def test_lists_no_records(self):
        self.assertEqual(section(self.text(), "Contents"), ["None yet."])

    def test_the_ledger_file_holds_only_the_name_and_summary(self):
        with open(paths.feature_meta(self.root)) as f:
            self.assertEqual(re.findall(r"^#+ .*$", f.read(), re.M), ["# Feature: Phone digits", "## Summary"])

    def test_the_name_reads_from_the_ledger_file(self):
        self.assertEqual(records.feature_name(self.root), "Phone digits")

    def test_the_summary_reads_from_the_ledger_file(self):
        self.assertEqual(records.feature_summary(self.root), "Faster lookups.")

    def test_status_names_the_feature(self):
        self.assertIn("**Feature:** Phone digits: 0 records", run_ok("status", self.root, "--no-mark"))


class InAWorktreeOfARegisteredRepositoryCase(TempCase):
    def setUp(self):
        super().setUp()
        repo = self.registered_repo("app/app-main", "web-app")
        self.wt = self.path("app/feat")
        repo.git("worktree", "add", "-q", "-b", "feat", self.wt)

    def start(self):
        return run_script("records", "start", self.wt, "Phone digits")


class InAWorktreeOfARegisteredRepositoryTests(InAWorktreeOfARegisteredRepositoryCase):
    def test_the_started_feature_names_the_config_row(self):
        self.start()
        with open(paths.feature_meta(self.wt)) as f:
            self.assertIn(f"in web-app ({self.wt})", f.read())

    def test_a_new_record_takes_its_repo_from_the_config_row(self):
        self.start()
        path = run_ok("records", "new", self.wt, "decision", "Poll").split()[1]
        self.assertEqual(records.parse(path)[0]["repo"], "web-app")


class WhenTheRepositoryHasNoConfigRowTests(InAWorktreeOfARegisteredRepositoryCase):
    def setUp(self):
        super().setUp()
        self.unconfigure()
        self.configure()

    def test_starting_a_feature_exits_with_the_setup_line(self):
        self.assertEqual(self.start(), (1, config.UNLISTED.format(worktree=self.wt, config=self.config_file)))

    def test_starting_a_feature_writes_nothing(self):
        self.start()
        self.assertFalse(os.path.exists(paths.feature_meta(self.wt)))


class WithRecordsCase(FeatureCase):
    def setUp(self):
        super().setUp()
        self.poll = write_record(self.root, 1, "decision", "Poll", extra="area: delivery\n", body="## Decision\n\nPoll it.")
        self.ideas = write_record(self.root, 2, "brainstorm", "Ideas", status="", body="## Leaning\n\nPoll.")
        self.shape = write_record(self.root, 3, "design", "Shape", body="## Shape\n\n```\n# not a heading\n```")
        self.push = write_record(self.root, 4, "decision", "Push", body="## Decision\n\nPush it.")
        self.small = write_record(self.root, 5, "guidance", "Small", extra="area: delivery\n", body="## Rule\n\nKeep it small.")
        self.old_push = write_record(self.root, 6, "decision", "Old push", status="superseded", extra=f"superseded_by: {self.push}\n")
        self.dropped = write_record(self.root, 7, "decision", "Dropped", status="discarded", extra="note: not needed\n")
        self.records("index")


class WhenPlanStepsSitUnderAHeadingTests(FeatureCase):
    def test_indexing_warns_that_they_are_not_read(self):
        plan = write_record(self.root, 1, "plan", "Headed", body="## Steps\n\n1. Piece one. Done: when it is.")
        self.assertIn(f"warning: plan {plan} has numbered steps under a '## ' heading", self.records("index"))

    def test_indexing_stays_quiet_for_steps_under_the_title(self):
        write_record(self.root, 1, "plan", "Plain", body="1. Piece one. Done: when it is.")
        self.assertNotIn("warning", self.records("index"))


class WhenARecordFileIsBrokenTests(FeatureCase):
    def write_raw(self, name, text):
        with open(os.path.join(paths.records_dir(self.root), name), "w") as f:
            f.write(text)

    def test_indexing_names_a_file_whose_header_is_missing(self):
        write_record(self.root, 1, "plan", "Plain", body="1. Piece one. Done: when it is.")
        bare = record_file(2, "brief", "Bare")
        self.write_raw(bare, f"# {record_id('brief', 2)}. Bare\n\nbody only\n")
        out = self.records("index")
        self.assertIn(f"warning: {bare} has no record header with an id: the body replaced the header", out)

    def test_indexing_names_two_files_sharing_an_id(self):
        plan = write_record(self.root, 1, "plan", "First", body="1. A. Done: when it is.")
        copy = record_file(1, "plan", "Copy")
        self.write_raw(copy, f"---\nid: {plan}\ntype: plan\ntitle: Copy\n---\n\n1. B. Done: when it is.\n")
        self.assertIn(f"warning: {plan} is used by both {copy} and {record_file(1, 'plan', 'First')}", self.records("index"))

    def test_indexing_stays_quiet_for_whole_distinct_records(self):
        write_record(self.root, 1, "plan", "First", body="1. A. Done: when it is.")
        write_record(self.root, 2, "design", "Second", body="## Shape\n\nX.")
        self.assertNotIn("warning", self.records("index"))


class ConcatenationTests(WithRecordsCase):
    def test_contents_list_the_current_records_in_body_order(self):
        self.assertEqual(
            [line for line in section(self.text(), "Contents") if line.startswith("- ")],
            [f"- {record}: {title}" for record, title in ((self.shape, "Shape"), (self.push, "Push"), (self.ideas, "Ideas"), (self.small, "Small"), (self.poll, "Poll"))],
        )

    def test_groups_by_area_feature_wide_first_and_ends_with_the_past(self):
        self.assertEqual(headings(self.text()), ["## Summary", "## Contents", "## Feature-wide", "## delivery", "## Superseded and discarded"])

    def test_orders_records_by_type_with_brainstorms_last_within_an_area(self):
        self.assertEqual(headings(self.text(), 3), [f"### {record}. {title}" for record, title in ((self.shape, "Shape"), (self.push, "Push"), (self.ideas, "Ideas"), (self.small, "Small"), (self.poll, "Poll"))])

    def test_demotes_a_records_sections_two_levels(self):
        self.assertEqual(headings(self.text(), 4), ["#### Shape", "#### Decision", "#### Leaning", "#### Rule", "#### Decision"])

    def test_leaves_lines_inside_code_fences_alone(self):
        self.assertIn("```\n# not a heading\n```", self.text())

    def test_carries_each_records_body(self):
        self.assertIn("Keep it small.", section(self.text(), "delivery"))

    def test_lists_superseded_and_discarded_records_with_their_fate(self):
        self.assertEqual(
            section(self.text(), "Superseded and discarded"),
            [f"- {self.old_push}: [Old push]({self.link(self.old_push)}), superseded by {self.push}", f"- {self.dropped}: [Dropped]({self.link(self.dropped)}), discarded: not needed"],
        )

    def test_leaves_superseded_and_discarded_records_out_of_the_body(self):
        self.assertNotRegex(self.text(), rf"^### ({self.old_push}|{self.dropped})\.")

    def test_is_written_whole(self):
        write_file(paths.feature_md(self.root), "## Hand-written\n")
        self.records("index")
        self.assertNotIn("## Hand-written", self.text())


class WhenAnOverviewExistsTests(WithRecordsCase):
    def setUp(self):
        super().setUp()
        write_file(paths.overview(self.root), "# Overview\n")
        self.records("stamp-overview")

    def test_the_overview_link_resolves_from_feature_md(self):
        target = re.search(r"\[overview\.md\]\(([^)]+)\)", self.text()).group(1)
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(paths.feature_md(self.root)), target)))


class RegenerationTests(FeatureCase):
    def setUp(self):
        super().setUp()
        self.first = printed_id(self.records("new", "decision", "First", "--area", "delivery"))
        write_file(paths.feature_md(self.root), "stale\n")

    def test_after_new(self):
        second = printed_id(self.records("new", "decision", "Second"))
        self.assertIn(f"- {second}: Second", section(self.text(), "Contents"))

    def test_after_new_superseding(self):
        second = printed_id(self.records("new", "decision", "Second", "--supersedes", self.first))
        self.assertIn(f"- {self.first}: [First]({self.link(self.first)}), superseded by {second}", self.text())

    def test_after_discard(self):
        self.records("discard", self.first, "--note", "not needed")
        self.assertIn(f"- {self.first}: [First]({self.link(self.first)}), discarded: not needed", self.text())

    def test_after_reactivate(self):
        self.records("discard", self.first)
        write_file(paths.feature_md(self.root), "stale\n")
        self.records("reactivate", self.first)
        self.assertEqual(section(self.text(), "Contents"), [f"- {self.first}: First"])

    def test_after_tag(self):
        self.records("tag", self.first)
        self.assertIn("## Feature-wide", headings(self.text()))

    def test_after_rename_area(self):
        self.records("rename-area", "delivery", "export")
        self.assertIn("## export", headings(self.text()))

    def test_after_index(self):
        self.records("index")
        self.assertIn(records.GENERATED, self.text().splitlines())

    def test_after_stamp_overview(self):
        write_file(paths.overview(self.root), "# Overview\n")
        self.records("stamp-overview")
        self.assertIn(records.GENERATED, self.text().splitlines())


if __name__ == "__main__":
    unittest.main()
