import ast
import re
import string
import sys
import unittest
from datetime import datetime, timedelta, timezone, tzinfo
from unittest import mock

from helpers import SCRIPTS, exit_message, run_ok, run_script

sys.path.insert(0, SCRIPTS)
import ids

BUILD = "web-app:feat/x:BUILD-9bz3e1w"
DECISION = ":feat/x:DEC-x7qa4tn"
BRIEF = ":feat/x:BRIEF-x7qa4tn"
BACKLOG_ITEM = "web-app::BL-k3f9xa2"
OUTSIDE = "cdc:feat/other:PASS-7qm2c0d"

FIELDS = {
    BUILD: ids.Id("web-app", "feat/x", "BUILD", "9bz3e1w"),
    DECISION: ids.Id("", "feat/x", "DEC", "x7qa4tn"),
    BACKLOG_ITEM: ids.Id("web-app", "", "BL", "k3f9xa2"),
    "::GUIDE-7qm2c0d": ids.Id("", "", "GUIDE", "7qm2c0d"),
    "my_repo.v2:fix/#12@a(b):F-0123456": ids.Id("my_repo.v2", "fix/#12@a(b)", "F", "0123456"),
    ":feat/x:BRIEF-x7qa4tn.4": ids.Id("", "feat/x", "BRIEF", "x7qa4tn", (ids.Part("", "4"),)),
    ":feat/x:BRIEF-x7qa4tn.CHECK-1.Q-6": ids.Id("", "feat/x", "BRIEF", "x7qa4tn", (ids.Part("CHECK", "1"), ids.Part("Q", "6"))),
    "web-app:feat/x:PASS-3hd8w2k.12.007": ids.Id("web-app", "feat/x", "PASS", "3hd8w2k", (ids.Part("", "12"), ids.Part("", "007"))),
}
NOT_IDS = {
    "a local name alone": "DEC-x7qa4tn",
    "one slot": "web-app:BL-k3f9xa2",
    "a third colon": "web-app:feat:x:DEC-x7qa4tn",
    "a slash in the repo slot": "web/app:feat/x:DEC-x7qa4tn",
    "a space in the repo slot": "web app:feat/x:DEC-x7qa4tn",
    "a space in the branch slot": "web-app:feat x:DEC-x7qa4tn",
    "a lowercase kind": ":feat/x:dec-x7qa4tn",
    "a kind with a digit": ":feat/x:B2-x7qa4tn",
    "no kind": ":feat/x:x7qa4tn",
    "a missing dash": ":feat/x:DECx7qa4tn",
    "a number of six characters": ":feat/x:DEC-x7qa4t",
    "a number of eight characters": ":feat/x:DEC-x7qa4tnz",
    "a number holding i": ":feat/x:DEC-x7qa4ti",
    "a number holding l": ":feat/x:DEC-x7qa4tl",
    "a number holding o": ":feat/x:DEC-x7qa4to",
    "a number holding u": ":feat/x:DEC-x7qa4tu",
    "a number holding a capital": ":feat/x:DEC-X7qa4tn",
    "a part with a lowercase kind": ":feat/x:BRIEF-x7qa4tn.check-1",
    "a part without its dash": ":feat/x:BRIEF-x7qa4tn.CHECK1",
    "a part without a number": ":feat/x:BRIEF-x7qa4tn.CHECK-",
    "a part numbered in letters": ":feat/x:BRIEF-x7qa4tn.x",
    "a final period": ":feat/x:BRIEF-x7qa4tn.4.",
    "a space before": " :feat/x:DEC-x7qa4tn",
    "a space after": ":feat/x:DEC-x7qa4tn ",
    "a line end after": ":feat/x:DEC-x7qa4tn\n",
    "nothing": "",
    "no text": None,
}
HOMES = {"repository": ("web-app", ""), "feature": ("", "feat/x"), "worktree": ("web-app", "feat/x"), None: ("", "")}


class ParseTests(unittest.TestCase):
    def test_a_canonical_id_gives_its_fields(self):
        for text, fields in FIELDS.items():
            with self.subTest(text=text):
                self.assertEqual(ids.parse(text), fields)

    def test_rendering_the_fields_gives_the_text_back(self):
        for text in FIELDS:
            with self.subTest(text=text):
                self.assertEqual(ids.render(ids.parse(text)), text)

    def test_any_other_text_is_not_an_id(self):
        for why, text in NOT_IDS.items():
            with self.subTest(why=why):
                self.assertIsNone(ids.parse(text))

    def test_a_kind_the_plugin_never_writes_parses(self):
        self.assertEqual(ids.parse("api:feat/x:ZZZ-x7qa4tn").kind, "ZZZ")

    def test_any_kind_parses_in_any_home(self):
        for kind in ids.KINDS:
            for repo, branch in HOMES.values():
                with self.subTest(kind=kind, repo=repo, branch=branch):
                    self.assertEqual(ids.parse(f"{repo}:{branch}:{kind}-x7qa4tn"), ids.Id(repo, branch, kind, "x7qa4tn"))


class HomeTests(unittest.TestCase):
    def test_the_filled_slots_say_the_home(self):
        for home, (repo, branch) in HOMES.items():
            with self.subTest(home=home):
                self.assertEqual(ids.parse(f"{repo}:{branch}:GUIDE-7qm2c0d").home, home)

    def test_the_homes_are_named_by_constants(self):
        self.assertEqual((ids.REPOSITORY, ids.FEATURE, ids.WORKTREE), ("repository", "feature", "worktree"))


class BuilderTests(unittest.TestCase):
    def test_a_repository_id_fills_only_the_repo_slot(self):
        self.assertEqual(ids.repository_id("web-app", ids.BL, "k3f9xa2"), BACKLOG_ITEM)

    def test_a_feature_id_fills_only_the_branch_slot(self):
        self.assertEqual(ids.feature_id("feat/x", ids.DEC, "x7qa4tn"), DECISION)

    def test_a_worktree_id_fills_both_slots(self):
        self.assertEqual(ids.worktree_id("web-app", "feat/x", ids.BUILD, "9bz3e1w"), BUILD)

    def test_a_blank_repo_where_the_home_needs_one_is_an_error(self):
        blank = {"repository": lambda: ids.repository_id("", ids.BL, "k3f9xa2"), "worktree": lambda: ids.worktree_id("", "feat/x", ids.BUILD, "9bz3e1w")}
        for home, build in blank.items():
            with self.subTest(home=home):
                self.assertRaises(ValueError, build)

    def test_fields_that_make_no_canonical_id_are_an_error(self):
        wrong = {
            "a lowercase kind": ("web-app", "feat/x", "build", "9bz3e1w"),
            "a number of four characters": ("web-app", "feat/x", "BUILD", "9bz3"),
            "a colon in the repo": ("web:app", "feat/x", "BUILD", "9bz3e1w"),
            "a space in the branch": ("web-app", "feat x", "BUILD", "9bz3e1w"),
            "a part in the number": ("web-app", "feat/x", "BUILD", "9bz3e1w.4"),
        }
        for why, fields in wrong.items():
            with self.subTest(why=why):
                self.assertRaises(ValueError, ids.worktree_id, *fields)

    def test_a_repository_id_with_fields_that_make_no_canonical_id_is_an_error(self):
        wrong = {
            "a lowercase kind": ("web-app", "bl", "k3f9xa2"),
            "a number of four characters": ("web-app", ids.BL, "k3f9"),
            "a slash in the repo": ("web/app", ids.BL, "k3f9xa2"),
        }
        for why, fields in wrong.items():
            with self.subTest(why=why):
                self.assertRaises(ValueError, ids.repository_id, *fields)

    def test_a_feature_id_with_fields_that_make_no_canonical_id_is_an_error(self):
        wrong = {
            "a lowercase kind": ("feat/x", "dec", "x7qa4tn"),
            "a number of four characters": ("feat/x", ids.DEC, "x7qa"),
            "a space in the branch": ("feat x", ids.DEC, "x7qa4tn"),
            "a colon in the branch": ("feat:x", ids.DEC, "x7qa4tn"),
        }
        for why, fields in wrong.items():
            with self.subTest(why=why):
                self.assertRaises(ValueError, ids.feature_id, *fields)


class DetachedHeadTests(unittest.TestCase):
    def refusal(self, builder, *repo):
        return exit_message(builder, *repo, "", ids.BUILD, "9bz3e1w")

    def test_a_worktree_id_is_refused_with_what_to_do(self):
        message = self.refusal(ids.worktree_id, "web-app")
        for said in ("HEAD is detached", "BUILD", "check out a branch"):
            with self.subTest(said=said):
                self.assertIn(said, message)

    def test_a_feature_id_is_refused_the_same_way(self):
        self.assertEqual(self.refusal(ids.feature_id), self.refusal(ids.worktree_id, "web-app"))


class PartTests(unittest.TestCase):
    def test_a_bare_number_is_appended(self):
        self.assertEqual(ids.part(BRIEF, 4), ":feat/x:BRIEF-x7qa4tn.4")

    def test_a_part_with_a_kind_is_appended(self):
        self.assertEqual(ids.part(BRIEF, 1, ids.CHECK), ":feat/x:BRIEF-x7qa4tn.CHECK-1")

    def test_a_part_takes_a_part(self):
        self.assertEqual(ids.part(":feat/x:BRIEF-x7qa4tn.CHECK-1", 6, ids.Q), ":feat/x:BRIEF-x7qa4tn.CHECK-1.Q-6")

    def test_what_makes_no_canonical_id_is_an_error(self):
        wrong = {"a local name": ("BRIEF-x7qa4tn", 4), "a number in letters": (BRIEF, "x"), "a lowercase kind": (BRIEF, 1, "check")}
        for why, arguments in wrong.items():
            with self.subTest(why=why):
                self.assertRaises(ValueError, ids.part, *arguments)


class LocalNameTests(unittest.TestCase):
    def test_the_local_name_is_the_id_without_its_slots(self):
        names = {BUILD: "BUILD-9bz3e1w", DECISION: "DEC-x7qa4tn", BACKLOG_ITEM: "BL-k3f9xa2", ":feat/x:BRIEF-x7qa4tn.CHECK-1.Q-6": "BRIEF-x7qa4tn.CHECK-1.Q-6"}
        for canonical, name in names.items():
            with self.subTest(canonical=canonical):
                self.assertEqual(ids.local(canonical), name)

    def test_text_that_is_not_an_id_is_an_error(self):
        self.assertRaises(ValueError, ids.local, "DEC-x7qa4tn")


class FileNameTests(unittest.TestCase):
    def test_a_record_file_starts_with_the_local_name(self):
        self.assertEqual(ids.record_file("DEC-x7qa4tn", "decision", "poll-export-status"), "DEC-x7qa4tn-decision-poll-export-status.md")

    def test_a_check_file_is_named_after_the_check(self):
        self.assertEqual(ids.check_file("BRIEF-x7qa4tn.CHECK-1"), "BRIEF-x7qa4tn.CHECK-1.md")

    def test_a_check_files_name_gives_the_local_name_back(self):
        self.assertEqual(ids.check_from_file("BRIEF-x7qa4tn.CHECK-1.md"), "BRIEF-x7qa4tn.CHECK-1")

    def test_any_other_file_name_gives_nothing(self):
        others = (
            "DEC-x7qa4tn-decision-poll-export-status.md",
            "BRIEF-x7qa4tn.md",
            "BRIEF-x7qa4tn.CHECK-1.Q-6.md",
            "BRIEF-x7qa4tn.CHECK-1.txt",
            "BRIEF-x7qa4tn.CHECK-1",
            ":feat/x:BRIEF-x7qa4tn.CHECK-1.md",
            "brief-x7qa4tn.check-1.md",
            "BRIEF-13-1.md",
            "notes.md",
            "",
        )
        for filename in others:
            with self.subTest(filename=filename):
                self.assertIsNone(ids.check_from_file(filename))


class NumberTests(unittest.TestCase):
    def test_the_alphabet_is_the_digits_and_lowercase_letters_without_i_l_o_u(self):
        self.assertEqual(sorted(ids.ALPHABET), sorted(set(string.digits + string.ascii_lowercase) - set("ilou")))

    def test_a_number_is_number_length_characters_of_the_alphabet(self):
        numbers = [ids.new_number() for _ in range(200)]
        self.assertEqual([number for number in numbers if not re.fullmatch(ids.NUMBER, number)], [])

    def test_each_character_is_drawn_with_secrets(self):
        with mock.patch.object(ids.secrets, "choice", side_effect="x7qa4tn") as draw:
            self.assertEqual(ids.new_number(), "x7qa4tn")
        self.assertEqual(draw.call_args_list, [mock.call(ids.ALPHABET)] * 7)

    def test_a_new_number_makes_a_canonical_id(self):
        self.assertIsNotNone(ids.parse(ids.feature_id("feat/x", ids.DEC, ids.new_number())))


class CreatedTests(unittest.TestCase):
    AT = datetime(2026, 12, 1, 14, 32, 5, 123456, tzinfo=timezone.utc)

    def test_a_time_is_written_to_the_millisecond(self):
        self.assertEqual(ids.created(self.AT), "2026-12-01T14:32:05.123Z")

    def test_the_milliseconds_are_always_three_digits(self):
        written = {0: "2026-12-01T14:32:05.000Z", 5000: "2026-12-01T14:32:05.005Z", 50000: "2026-12-01T14:32:05.050Z", 999999: "2026-12-01T14:32:05.999Z"}
        for microsecond, text in written.items():
            with self.subTest(microsecond=microsecond):
                self.assertEqual(ids.created(self.AT.replace(microsecond=microsecond)), text)

    def test_a_time_in_another_zone_is_written_in_utc(self):
        self.assertEqual(ids.created(self.AT.astimezone(timezone(timedelta(hours=-8)))), "2026-12-01T14:32:05.123Z")

    def test_a_time_without_a_zone_is_refused(self):
        class NoOffset(tzinfo):
            def utcoffset(self, at):
                return None

        for zone in (None, NoOffset()):
            with self.subTest(zone=zone), self.assertRaises(ValueError):
                ids.created(self.AT.replace(tzinfo=zone))

    def test_results_compare_as_strings_in_time_order(self):
        later = (0, 1, 9, 10, 99, 100, 877, 1000, 59999, 3600000, 86400000)
        written = [ids.created(self.AT + timedelta(milliseconds=milliseconds)) for milliseconds in later]
        self.assertEqual(sorted(written), written)

    def test_without_a_time_it_is_now(self):
        before = ids.created(datetime.now(timezone.utc))
        written = ids.created()
        self.assertTrue(before <= written <= ids.created(datetime.now(timezone.utc)), written)


class IsCreatedTests(unittest.TestCase):
    def test_a_time_created_writes_is_one(self):
        self.assertTrue(ids.is_created(ids.created()))

    def test_text_in_any_other_form_is_not(self):
        others = (
            "",
            None,
            "2026-12-01",
            "2026-12-01T14:32:05Z",
            "2026-12-01T14:32:05.12Z",
            "2026-12-01T14:32:05.1234Z",
            "2026-12-01T14:32:05.123",
            "2026-12-01T14:32:05.123+00:00",
            "2026-12-01 14:32:05.123Z",
            " 2026-12-01T14:32:05.123Z",
            "2026-12-01T14:32:05.123Z\n",
        )
        for text in others:
            with self.subTest(text=text):
                self.assertFalse(ids.is_created(text))


class NewCommandTests(unittest.TestCase):
    def test_it_prints_the_kind_with_a_number_then_the_created_time(self):
        printed = run_ok("ids", "new", "SURVEY")
        self.assertRegex(printed, rf"\ASURVEY-{ids.NUMBER}\ncreated: \d{{4}}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{{3}}Z\Z")

    def test_a_kind_that_is_not_capital_letters_is_refused(self):
        for kind in ("survey", "Survey", "SURVEY-1", "S2", ""):
            with self.subTest(kind=kind):
                code, message = run_script("ids", "new", kind)
                self.assertEqual((code, "capital letters" in message), (1, True), message)


class PatternTests(unittest.TestCase):
    PROSE = "see (web-app:feat/x:BUILD-9bz3e1w), then :feat/x:BRIEF-x7qa4tn.4."

    def test_ids_in_running_text_are_found_in_order(self):
        self.assertEqual(ids.mentions(self.PROSE), [BUILD, ":feat/x:BRIEF-x7qa4tn.4"])

    def test_only_the_kinds_named_are_found(self):
        self.assertEqual(ids.mentions(self.PROSE, ids.BRIEF, ids.DEC), [":feat/x:BRIEF-x7qa4tn.4"])

    def test_a_named_kind_is_not_found_at_the_end_of_another(self):
        self.assertEqual(ids.mentions("web-app:feat/x:DEF-k3f9xa2 and web-app:feat/x:F-k3f9xa2", ids.F), ["web-app:feat/x:F-k3f9xa2"])

    def test_the_pattern_has_no_groups(self):
        for kinds in ((), (ids.BUILD, ids.MILE)):
            with self.subTest(kinds=kinds):
                self.assertEqual(re.compile(ids.pattern(*kinds)).groups, 0)

    def test_an_id_that_parses_alone_is_found_whole(self):
        for text in FIELDS:
            with self.subTest(text=text):
                self.assertEqual(ids.mentions(f"`{text}`, as written"), [text])

    def test_only_whole_ids_are_found(self):
        found = {
            "DEC-x7qa4tn is a local name": [],
            "after a third colon, web-app:feat:x:DEC-x7qa4tn": [],
            "a longer number, :feat/x:DEC-x7qa4tnz": [],
            "a lowercase kind, :feat/x:dec-x7qa4tn": [],
            "the file BRIEF-x7qa4tn.CHECK-1.md": [],
            "after a longer colon chain, x:a:b:c:DEC-x7qa4tn": [],
            "an underscore after, :feat/x:DEC-x7qa4tn_": [],
            "a part that is not one, :feat/x:BRIEF-x7qa4tn.md": [BRIEF],
            "a list: :feat/x:DEC-x7qa4tn, web-app::BL-k3f9xa2; and no more": [DECISION, BACKLOG_ITEM],
        }
        for text, mentioned in found.items():
            with self.subTest(text=text):
                self.assertEqual(ids.mentions(text), mentioned)


class ShortTests(unittest.TestCase):
    def test_text_that_is_not_an_id_is_an_error(self):
        self.assertRaises(ValueError, ids.short, "BUILD-9bz3e1w", [BUILD])

    def test_an_id_alone_in_its_kind_shows_four_characters(self):
        self.assertEqual(ids.short(BUILD, [BUILD, "web-app:feat/x:MILE-9bz3e1w", DECISION]), "BUILD-9bz3")

    def test_a_prefix_shared_by_another_id_of_the_kind_grows_by_one(self):
        self.assertEqual(ids.short(BUILD, [BUILD, "api:feat/x:BUILD-9bz3k2m"]), "BUILD-9bz3e")

    def test_a_third_id_sharing_five_characters_grows_it_to_six(self):
        self.assertEqual(ids.short(BUILD, [BUILD, "api:feat/x:BUILD-9bz3k2m", "web-app:feat/x:BUILD-9bz3e7q"]), "BUILD-9bz3e1")

    def test_ids_that_differ_in_the_last_character_show_the_whole_number(self):
        self.assertEqual(ids.short(BUILD, [BUILD, "web-app:feat/x:BUILD-9bz3e1x"]), "BUILD-9bz3e1w")

    def test_an_id_outside_known_is_shown_whole(self):
        self.assertEqual(ids.short(BUILD, [OUTSIDE, "cdc:feat/other:BUILD-9bz3k2m"]), BUILD)

    def test_an_id_whose_whole_number_another_of_its_kind_shares_is_shown_whole(self):
        known = [BUILD, "api:feat/x:BUILD-9bz3e1w"]
        for canonical in known:
            with self.subTest(canonical=canonical):
                self.assertEqual(ids.short(canonical, known), canonical)

    def test_the_parts_are_kept(self):
        self.assertEqual(ids.short(":feat/x:BRIEF-x7qa4tn.CHECK-1.Q-6", [BRIEF]), "BRIEF-x7qa.CHECK-1.Q-6")

    def test_the_parts_are_kept_on_an_id_shown_whole(self):
        self.assertEqual(ids.short(":feat/x:BRIEF-x7qa4tn.4", [OUTSIDE]), ":feat/x:BRIEF-x7qa4tn.4")

    def test_the_same_id_twice_in_known_counts_once(self):
        self.assertEqual(ids.short(BUILD, [BUILD, BUILD]), "BUILD-9bz3")

    def test_known_changed_between_calls_is_read_again(self):
        known = [BUILD]
        ids.short(BUILD, known)
        known.append("api:feat/x:BUILD-9bz3k2m")
        self.assertEqual(ids.short(BUILD, known), "BUILD-9bz3e")

    def test_known_may_be_any_iterable(self):
        self.assertEqual(ids.short(BUILD, iter([BUILD])), "BUILD-9bz3")

    def test_known_holds_only_canonical_top_level_ids(self):
        wrong = {"a local name": "BUILD-9bz3e1w", "an id with a part": ":feat/x:BRIEF-x7qa4tn.4"}
        for why, text in wrong.items():
            with self.subTest(why=why):
                self.assertRaises(ValueError, ids.short, BUILD, [BUILD, text])


KNOWN = [
    DECISION,
    ":feat/x:DEC-x7qb9mz",
    BRIEF,
    BUILD,
    "api:feat/x:BUILD-9bz3k2m",
    "api:feat/x:MILE-3hd8w2k",
    BACKLOG_ITEM,
]


class ResolveTests(unittest.TestCase):
    def test_a_kind_and_a_number_prefix_name_the_id_of_known(self):
        for text in ("DEC-x7qa", "DEC-x7qa4", "DEC-x7qa4tn"):
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN), [DECISION])

    def test_a_prefix_shorter_than_four_characters_names_nothing(self):
        for text in ("BL-k", "BL-k3", "BL-k3f", "bl-k3f.2"):
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN), [])

    def test_several_matches_all_come_back_sorted(self):
        self.assertEqual(ids.resolve("BUILD-9bz3", KNOWN), ["api:feat/x:BUILD-9bz3k2m", BUILD])

    def test_text_that_names_none_gives_an_empty_list(self):
        for text in ("DEC-zzzz", "PASS-x7qa", "DEC-x7qa4tnz", "DEC-x7qi", "DEC-", "-x7qa", "the decision", "", None):
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN), [])

    def test_the_parts_are_carried_onto_each_match(self):
        self.assertEqual(ids.resolve("BUILD-9bz3.CHECK-1.Q-6", KNOWN), ["api:feat/x:BUILD-9bz3k2m.CHECK-1.Q-6", BUILD + ".CHECK-1.Q-6"])

    def test_a_whole_number_without_slots_is_still_looked_up_in_known(self):
        self.assertEqual(ids.resolve("PASS-7qm2c0d", KNOWN), [])

    def test_known_holds_only_canonical_top_level_ids(self):
        wrong = {"a local name": "DEC-x7qb9mz", "an id with a part": ":feat/x:DEC-x7qb9mz.4"}
        for why, text in wrong.items():
            with self.subTest(why=why):
                self.assertRaises(ValueError, ids.resolve, "DEC-x7qa", [DECISION, text])


class ResolveLeniencyTests(unittest.TestCase):
    def test_any_case_and_a_missing_dash_are_read(self):
        typed = {
            "dec-X7QA": DECISION,
            "decx7qa": DECISION,
            "DECX7QA4TN": DECISION,
            "Bl-K3F9": BACKLOG_ITEM,
            "brief-x7qa.check1.q6": ":feat/x:BRIEF-x7qa4tn.CHECK-1.Q-6",
            "briefx7qa.CHECK1.4": ":feat/x:BRIEF-x7qa4tn.CHECK-1.4",
        }
        for text, canonical in typed.items():
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN), [canonical])

    def test_parse_refuses_the_same_text(self):
        for text in ("dec-X7QA", "decx7qa", "brief-x7qa.check1.q6", ":feat/x:decx7qa4tn", ":feat/x:BRIEF-x7qa4tn.check1"):
            with self.subTest(text=text):
                self.assertIsNone(ids.parse(text))


class ResolveWithSlotsTests(unittest.TestCase):
    def test_a_prefix_is_matched_only_in_the_home_typed(self):
        self.assertEqual(ids.resolve("api:feat/x:BUILD-9bz3", KNOWN), ["api:feat/x:BUILD-9bz3k2m"])

    def test_the_slots_are_matched_as_typed(self):
        for text in ("API:feat/x:BUILD-9bz3", "api:feat/y:BUILD-9bz3", "api::BUILD-9bz3", ":feat/x:BUILD-9bz3", "api:BUILD-9bz3"):
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN), [])

    def test_a_whole_number_resolves_to_itself_outside_known(self):
        self.assertEqual(ids.resolve(OUTSIDE, KNOWN), [OUTSIDE])

    def test_a_whole_number_keeps_its_parts(self):
        self.assertEqual(ids.resolve("cdc:feat/other:PASS-7qm2c0d.2", KNOWN), ["cdc:feat/other:PASS-7qm2c0d.2"])

    def test_the_local_name_is_read_in_any_case_and_without_its_dash(self):
        typed = {"cdc:feat/other:pass7qm2c0d.q2": "cdc:feat/other:PASS-7qm2c0d.Q-2", "api:feat/x:build9BZ3": "api:feat/x:BUILD-9bz3k2m"}
        for text, canonical in typed.items():
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN), [canonical])

    def test_a_third_colon_names_nothing(self):
        self.assertEqual(ids.resolve("cdc:feat:other:PASS-7qm2c0d", KNOWN), [])


class ResolveNamedKindsTests(unittest.TestCase):
    def test_only_ids_of_the_kinds_named_are_matched(self):
        for text in ("DEC-x7qa", "decx7qa", ":feat/x:DEC-x7qa4tn", OUTSIDE):
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN, ids.BUILD, ids.MILE), [])

    def test_text_with_a_kind_named_resolves_as_without_named_kinds(self):
        self.assertEqual(ids.resolve("mile3hd8", KNOWN, ids.BUILD, ids.MILE), ["api:feat/x:MILE-3hd8w2k"])

    def test_text_with_no_kind_is_a_number_prefix_of_each_named_kind(self):
        typed = {
            "9bz3e": [BUILD],
            "9BZ3": ["api:feat/x:BUILD-9bz3k2m", BUILD],
            "3hd8": ["api:feat/x:MILE-3hd8w2k"],
            "3hd8w2k.2": ["api:feat/x:MILE-3hd8w2k.2"],
            "api:feat/x:9bz3": ["api:feat/x:BUILD-9bz3k2m"],
            "zzzz": [],
        }
        for text, found in typed.items():
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN, ids.BUILD, ids.MILE), found)

    def test_text_with_no_kind_shorter_than_four_characters_names_nothing(self):
        for text in ("3", "3hd", "api:feat/x:9"):
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN, ids.BUILD, ids.MILE), [])

    def test_a_whole_number_with_slots_and_no_kind_is_still_looked_up_in_known(self):
        typed = {"api:feat/x:9bz3k2m": ["api:feat/x:BUILD-9bz3k2m"], "cdc:feat/other:9bz3k2m": []}
        for text, found in typed.items():
            with self.subTest(text=text):
                self.assertEqual(ids.resolve(text, KNOWN, ids.BUILD, ids.MILE), found)

    def test_text_that_reads_both_ways_gives_the_matches_of_both_readings(self):
        findings = ["web-app:feat/x:F-3k9aaaa", "web-app:feat/x:F-f3k9abb"]
        self.assertEqual(ids.resolve("f3k9a", findings, ids.F), findings)

    def test_without_named_kinds_text_with_no_kind_matches_nothing(self):
        self.assertEqual(ids.resolve("9bz3e", KNOWN), [])


class RoundTripTests(unittest.TestCase):
    KNOWN = [
        DECISION,
        ":feat/x:DEC-x7qa4tz",
        ":feat/x:DEC-x7qb9mz",
        BRIEF,
        BUILD,
        "api:feat/x:BUILD-9bz3e1w",
        "api:feat/x:BUILD-9bz3k2m",
        "api:feat/x:MILE-9bz3k2m",
        BACKLOG_ITEM,
        "api::BL-k3f9xa2",
    ]

    def test_resolve_restores_what_short_shows(self):
        for canonical in self.KNOWN:
            for parts in ("", ".4", ".CHECK-1.Q-6"):
                with self.subTest(canonical=canonical, parts=parts):
                    self.assertEqual(ids.resolve(ids.short(canonical + parts, self.KNOWN), self.KNOWN), [canonical + parts])

    def test_an_id_outside_known_comes_back_too(self):
        self.assertEqual(ids.resolve(ids.short(OUTSIDE, self.KNOWN), self.KNOWN), [OUTSIDE])


class ProsePatternTests(unittest.TestCase):
    def found(self, text, *kinds):
        return re.findall(ids.prose_pattern(*kinds), text)

    def test_an_id_in_either_form_is_found_without_the_punctuation_after_it(self):
        self.assertEqual(self.found("Piece one, brief BRIEF-4tn8. Done: see (:feat/x:PLAN-k3f9xa2.2)."), ["BRIEF-4tn8", ":feat/x:PLAN-k3f9xa2.2"])

    def test_the_pattern_has_no_groups(self):
        for kinds in ((), (ids.BUILD, ids.MILE)):
            with self.subTest(kinds=kinds):
                self.assertEqual(re.compile(ids.prose_pattern(*kinds)).groups, 0)

    def test_a_short_form_keeps_its_parts(self):
        self.assertEqual(self.found("see BRIEF-4tn8.CHECK-1.Q-6 and BRIEF-4tn8.4."), ["BRIEF-4tn8.CHECK-1.Q-6", "BRIEF-4tn8.4"])

    def test_only_the_kinds_named_are_found(self):
        self.assertEqual(self.found("DEC-x7qa, BRIEF-4tn8, and :feat/x:DEC-x7qa4tn", ids.BRIEF), ["BRIEF-4tn8"])

    def test_a_short_form_is_spelled_as_short_prints_it(self):
        for text in ("dec-x7qa", "DECx7qa", "DEC-x7q", "DEC-X7QA", "decade", "DEC-x7qi"):
            with self.subTest(text=text):
                self.assertEqual(self.found(f"see {text}."), [])

    def test_a_local_name_inside_something_longer_is_not_found(self):
        for text in (
            "records/DEC-x7qa4tn-decision-poll.md",
            "checks/BRIEF-4tn8v2c.CHECK-1.md",
            "BRIEF-4tn8v2c.CHECK-1.md",
            "backlog/BL-k3f9xa2.md",
            "BL-k3f9xa2.md",
            "DEC-x7qa4tnz",
            "aDEC-x7qa",
            "DEC-x7qa-old",
            "a.DEC-x7qa",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.found(f"see {text} now"), [])

    def test_the_tail_of_a_canonical_id_is_found_only_as_the_canonical_id(self):
        self.assertEqual(self.found(f"see {BUILD} and {DECISION}"), [BUILD, DECISION])


class CitedTests(unittest.TestCase):
    KNOWN = [DECISION, ":feat/x:DEC-x7qab2c", BRIEF, BUILD, BACKLOG_ITEM]

    def test_a_short_form_is_cited_as_the_one_id_of_known_it_names(self):
        self.assertEqual(ids.cited("see BUILD-9bz3 and BL-k3f9.", self.KNOWN), [BUILD, BACKLOG_ITEM])

    def test_a_short_form_is_cited_with_its_parts(self):
        self.assertEqual(ids.cited("see BRIEF-x7qa.CHECK-1.Q-6.", self.KNOWN), [":feat/x:BRIEF-x7qa4tn.CHECK-1.Q-6"])

    def test_a_canonical_id_is_cited_whether_or_not_known_holds_it(self):
        self.assertEqual(ids.cited(f"see {OUTSIDE} and {DECISION}", self.KNOWN), [OUTSIDE, DECISION])

    def test_ids_come_in_the_order_mentioned_once_per_mention(self):
        self.assertEqual(ids.cited(f"BL-k3f9, {DECISION}, BL-k3f9xa2", self.KNOWN), [BACKLOG_ITEM, DECISION, BACKLOG_ITEM])

    def test_a_short_form_that_names_no_id_of_known_is_not_cited(self):
        for text in ("ISO-8601", "CVE-2024", "PASS-7qm2"):
            with self.subTest(text=text):
                self.assertEqual(ids.cited(f"see {text}.", self.KNOWN), [])

    def test_a_short_form_that_names_several_ids_is_not_cited(self):
        self.assertEqual(ids.cited("see DEC-x7qa.", self.KNOWN), [])

    def test_only_the_kinds_named_are_cited(self):
        self.assertEqual(ids.cited(f"BUILD-9bz3, {DECISION}, DEC-x7qa4", self.KNOWN, ids.DEC), [DECISION, DECISION])

    def test_known_holds_only_canonical_top_level_ids(self):
        self.assertRaises(ValueError, ids.cited, "see DEC-x7qa4.", [":feat/x:DEC-x7qa4tn.4"])


class ShortAndCitedRoundTripTests(unittest.TestCase):
    def test_cited_restores_what_short_shows(self):
        for canonical in RoundTripTests.KNOWN:
            for parts in ("", ".4", ".CHECK-1.Q-6"):
                with self.subTest(canonical=canonical, parts=parts):
                    self.assertEqual(ids.cited(f"see {ids.short(canonical + parts, RoundTripTests.KNOWN)}.", RoundTripTests.KNOWN), [canonical + parts])


class OnlyTests(unittest.TestCase):
    def test_one_match_is_returned(self):
        self.assertEqual(ids.only("dec-x7qa", KNOWN), DECISION)

    def test_the_kinds_named_are_passed_on(self):
        self.assertEqual(ids.only("9bz3e", KNOWN, ids.BUILD, ids.MILE), BUILD)

    def test_no_match_exits_saying_the_text_names_no_id_of_this_feature(self):
        self.assertIn("DEC-zzzz names no id of this feature", exit_message(ids.only, "DEC-zzzz", KNOWN))

    def test_a_prefix_shorter_than_four_characters_exits_naming_the_minimum(self):
        self.assertEqual(
            exit_message(ids.only, "DEC-x7q", KNOWN),
            "DEC-x7q is too short to name an id: give at least 4 characters of its number, as the plugin prints ids; an old counted id such as DEC-3 names nothing",
        )

    def test_an_old_counted_id_exits_the_same_way_though_one_id_starts_with_it(self):
        self.assertIn("is too short to name an id", exit_message(ids.only, "MILE-3", KNOWN))

    def test_a_bare_old_number_exits_the_same_way_when_kinds_are_named(self):
        self.assertIn("is too short to name an id", exit_message(ids.only, "3", KNOWN, ids.MILE))

    def test_a_short_word_that_reads_as_no_id_still_names_no_id_of_this_feature(self):
        self.assertIn("3 names no id of this feature", exit_message(ids.only, "3", KNOWN))

    def test_several_matches_exit_listing_their_canonical_forms(self):
        message = exit_message(ids.only, "BUILD-9bz3", KNOWN)
        for said in ("api:feat/x:BUILD-9bz3k2m", BUILD, "give one of them"):
            with self.subTest(said=said):
                self.assertIn(said, message)


class KindTests(unittest.TestCase):
    WRITTEN = ("STORM", "DESIGN", "DEC", "GUIDE", "PIECES", "PLAN", "BRIEF", "PASS", "BUILD", "MILE", "DEFER", "BL", "F", "SURVEY", "CHECK", "Q")

    def test_one_tuple_holds_every_kind_the_plugin_writes(self):
        self.assertEqual(sorted(ids.KINDS), sorted(self.WRITTEN))

    def test_each_kind_is_a_constant_spelled_as_written(self):
        self.assertEqual({kind: getattr(ids, kind) for kind in self.WRITTEN}, {kind: kind for kind in self.WRITTEN})

    def test_each_record_type_has_its_kind(self):
        kinds = {"brainstorm": "STORM", "design": "DESIGN", "decision": "DEC", "guidance": "GUIDE", "pieces": "PIECES", "plan": "PLAN", "brief": "BRIEF"}
        self.assertEqual(ids.KIND_OF_TYPE, kinds)

    def test_the_record_types_are_the_mappings(self):
        self.assertEqual(ids.RECORD_TYPES, tuple(ids.KIND_OF_TYPE))


class ModuleTests(unittest.TestCase):
    def setUp(self):
        with open(ids.__file__, encoding="utf-8") as f:
            self.tree = ast.parse(f.read())

    def imported(self):
        nodes = [node for node in ast.walk(self.tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        return {name.split(".")[0] for node in nodes for name in ([node.module] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names])}

    def test_it_imports_only_the_standard_library(self):
        self.assertEqual(self.imported() - sys.stdlib_module_names, set())

    def test_it_imports_nothing_that_reads_files_or_runs_commands(self):
        self.assertEqual(self.imported() & {"os", "pathlib", "io", "glob", "shutil", "subprocess"}, set())

    def test_it_opens_no_file(self):
        self.assertNotIn("open", {node.id for node in ast.walk(self.tree) if isinstance(node, ast.Name)})


if __name__ == "__main__":
    unittest.main()
