import contextlib
import os
import re
import sys
import unittest
from unittest import mock

from helpers import SCRIPTS, StartsFromTemplate, TempCase, git, run_in_process, run_ok, run_script, write_file

sys.path.insert(0, SCRIPTS)
import ids
import markdown_text
import paths
import record_files
import records

TITLE = "Keep handlers small"
BRANCH_RULE, REPOSITORY_RULE, FEATURE_RULE = "api:feat/x:GUIDE-k3f9xa2", "api::GUIDE-k3f9zz0", ":feat/x:GUIDE-k3f9yy1"


def listed_for_a_choice(*canonicals):
    """Several ids as a refusal lists them for the user to give one."""
    return " or ".join(sorted(canonicals))


def typed(canonical):
    """A rule id as the user types it: the kind and four characters of the number."""
    return ids.local(canonical)[: len(ids.GUIDE) + 1 + ids.SHORTEST]


class RuleCase(StartsFromTemplate, TempCase):
    """Two worktrees of one registered repository, with no feature started."""

    def build_template(self):
        self.api = self.registered_repo("api/api-main", "api", with_origin=False)
        self.feat = self.worktree("api/feat", "feat/x")
        self.other = self.worktree("api/other", "feat/y")

    def worktree(self, name, branch):
        path = self.path(name)
        git(self.api.path, "worktree", "add", "-q", "-b", branch, path)
        return path

    def records(self, cmd, *args, wt=None):
        return run_ok("records", cmd, wt or self.feat, *args)

    def refused(self, cmd, *args):
        code, out = run_script("records", cmd, self.feat, *args)
        self.assertNotEqual(code, 0, out)
        return out

    def refused_new(self, *args, title=TITLE):
        return self.refused("new", "guidance", title, *args)

    def listed_with_warnings(self):
        return run_in_process("records", "list", self.feat, "--type", "guidance")

    def start_feature(self):
        self.records("start", "Export")

    def new(self, scope, *args, title=TITLE, canonical=None):
        """The id of a rule written at scope, under canonical's number when one is given."""
        numbered = mock.patch.object(ids, "new_number", return_value=ids.parse(canonical).number) if canonical else contextlib.nullcontext()
        with numbered:
            return self.records("new", "guidance", title, "--scope", scope, *args).split()[0]

    def file(self, rule):
        return self.records("path", rule)

    def header(self, rule):
        return markdown_text.parse(self.file(rule))[0]

    def undo_supersede(self, rule):
        record_files.set_fields({"path": self.file(rule)}, status="active", superseded_by=None)

    def listed(self, *args, wt=None):
        return [line.split()[0] for line in self.records("list", "--type", "guidance", *args, wt=wt).splitlines()]


class NewBranchRuleTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.rule = self.new("branch")

    def test_its_id_carries_the_repository_and_the_branch(self):
        self.assertRegex(self.rule, rf"^api:feat/x:GUIDE-{ids.NUMBER}$")

    def test_its_file_is_in_the_worktrees_guidance_directory_under_its_local_id(self):
        self.assertEqual(self.file(self.rule), os.path.join(paths.guidance_dir(self.feat), f"{ids.local(self.rule)}.md"))

    def test_the_header_is_a_guidance_records_with_the_branch_it_was_recorded_on(self):
        header = self.header(self.rule)
        self.assertEqual(
            [header.get(field) for field in ("id", "type", "title", "repo", "branch", "status")],
            [self.rule, "guidance", TITLE, "api", "feat/x", "active"],
        )

    def test_the_header_has_no_area(self):
        self.assertNotIn("area", self.header(self.rule))

    def test_the_heading_cites_the_id(self):
        _, body = markdown_text.parse(self.file(self.rule))
        self.assertEqual(body, f"\n# {self.rule}. {TITLE}\n\n")

    def test_another_worktree_of_the_repository_does_not_list_it(self):
        self.assertEqual(self.listed(wt=self.other), [])

    def test_it_stays_listed_after_the_worktree_checks_out_another_branch(self):
        git(self.feat, "checkout", "-q", "-b", "feat/z")
        self.assertEqual(self.listed(), [self.rule])


class NewRepositoryRuleTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.rule = self.new("repo")

    def test_its_id_carries_the_repository_alone(self):
        self.assertRegex(self.rule, rf"^api::GUIDE-{ids.NUMBER}$")

    def test_its_file_is_beside_the_backlog_in_the_git_common_directory(self):
        self.assertEqual(self.file(self.rule), os.path.join(self.api.path, ".git", "clerk-dev", "guidance", f"{ids.local(self.rule)}.md"))

    def test_the_header_holds_the_branch_it_was_recorded_on(self):
        self.assertEqual(self.header(self.rule)["branch"], "feat/x")

    def test_another_worktree_of_the_repository_lists_it(self):
        self.assertEqual(self.listed(wt=self.other), [self.rule])


class NewFeatureRuleTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.start_feature()

    def test_a_rule_given_no_scope_is_a_record_of_the_feature(self):
        rule, file = self.records("new", "guidance", TITLE).split()[:2]
        self.assertRegex(rule, rf"^:feat/x:GUIDE-{ids.NUMBER}$")
        self.assertEqual(os.path.dirname(file), paths.records_dir(self.feat))

    def test_the_feature_scope_writes_the_same_record(self):
        self.assertRegex(self.new("feature"), rf"^:feat/x:GUIDE-{ids.NUMBER}$")

    def test_the_feature_scope_takes_an_area(self):
        self.assertEqual(self.header(self.new("feature", "--area", "delivery"))["area"], "delivery")


class RefusedNewRuleTests(RuleCase):
    def assert_nothing_written(self):
        self.assertFalse(os.path.exists(paths.guidance_dir(self.feat)))
        self.assertFalse(os.path.exists(paths.repo_guidance_dir(self.feat)))

    def test_a_scope_is_refused_for_another_record_type(self):
        self.assertIn("--scope is for guidance", self.refused("new", "decision", "Poll", "--scope", "branch"))

    def test_an_area_is_refused_outside_the_feature_scope(self):
        for scope, name in (("branch", "branch"), ("repo", "repository")):
            with self.subTest(scope):
                self.assertIn(f"a {name} rule has no area", self.refused_new("--scope", scope, "--area", "delivery"))

    def test_a_repository_name_is_refused_outside_the_feature_scope(self):
        self.assertIn("--repo is for a feature rule", self.refused_new("--scope", "repo", "--repo", "web"))

    def test_the_feature_scope_needs_a_feature(self):
        self.assertIn("no feature in", self.refused_new())

    def test_a_worktree_with_no_config_row_is_refused_before_anything_is_written(self):
        self.unconfigure()
        for scope in ("branch", "repo"):
            with self.subTest(scope):
                self.refused_new("--scope", scope)
                self.assert_nothing_written()


class WhenHeadIsDetachedTests(RuleCase):
    def setUp(self):
        super().setUp()
        git(self.feat, "checkout", "-q", "--detach")

    def test_a_branch_rule_is_refused_before_anything_is_written(self):
        self.assertIn("HEAD is detached", self.refused_new("--scope", "branch"))
        self.assertFalse(os.path.exists(paths.guidance_dir(self.feat)))

    def test_a_repository_rule_is_written_with_no_branch(self):
        self.assertNotIn("branch", self.header(self.new("repo")))


class WhenTheNewRulesFileExistsTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.new("repo", canonical=REPOSITORY_RULE)
        with mock.patch.object(ids, "new_number", return_value=ids.parse(REPOSITORY_RULE).number):
            self.out = self.refused_new("--scope", "repo", title="Another rule")

    def test_the_new_rule_is_refused(self):
        self.assertIn(f"already exists, so {REPOSITORY_RULE} was not written", self.out)

    def test_the_file_keeps_the_rule_it_held(self):
        self.assertEqual(self.header(REPOSITORY_RULE)["title"], TITLE)


class WhenTheBranchNotesKeepOldRulesTests(RuleCase):
    def setUp(self):
        super().setUp()
        write_file(paths.notes(self.feat), "# Branch notes\n\n## Purpose\nBuilds X.\n\n## Guidance\n\n### Keep it small\n\nText.\n")

    def test_the_guidance_file_warns_that_agents_no_longer_read_them(self):
        _, _, warnings = run_in_process("guidance", self.feat)
        self.assertIn("warning: .clerk-dev/branch-notes.md has a Guidance section with 1 rule. Agents no longer read it;", warnings)

    def test_notes_without_a_guidance_section_give_no_warning(self):
        write_file(paths.notes(self.feat), "# Branch notes\n\n## Purpose\nBuilds X.\n")
        _, _, warnings = run_in_process("guidance", self.feat)
        self.assertEqual(warnings, "")


class SupersedeCase(RuleCase):
    def supersede(self, scope, old, *args):
        return self.new(scope, "--supersedes", typed(old), *args, title="Keep handlers smaller")

    def assert_superseded(self, old, new):
        self.assertEqual((self.header(old)["status"], self.header(old)["superseded_by"]), ("superseded", new))
        self.assertEqual((self.header(new)["status"], self.header(new)["supersedes"]), ("active", old))


class SupersedeTests(SupersedeCase):
    def test_a_branch_rule_supersedes_one_of_its_scope(self):
        old = self.new("branch")
        self.assert_superseded(old, self.supersede("branch", old))

    def test_a_repository_rule_supersedes_one_of_its_scope(self):
        old = self.new("repo")
        self.assert_superseded(old, self.supersede("repo", old))

    def test_a_repository_rule_supersedes_a_branch_rule_which_promotes_it(self):
        old = self.new("branch")
        self.assert_superseded(old, self.supersede("repo", old))

    def test_the_superseded_rule_keeps_the_branch_it_was_recorded_on(self):
        old = self.new("branch")
        self.supersede("repo", old)
        self.assertEqual(self.header(old)["branch"], "feat/x")

    def test_an_id_that_names_no_rule_is_reported_and_nothing_is_written(self):
        self.assertIn("names no id", self.refused_new("--scope", "branch", "--supersedes", "GUIDE-zzzz"))
        self.assertEqual(self.listed(), [])


class WhenTheNewRuleIsNarrowerTests(SupersedeCase):
    def setUp(self):
        super().setUp()
        self.old = self.new("repo")

    def refused_supersede(self, scope):
        return self.refused_new("--scope", scope, "--supersedes", typed(self.old))

    def test_a_branch_rule_is_refused_with_the_way_to_record_an_exception(self):
        self.assertIn("record the new one without --supersedes", self.refused_supersede("branch"))

    def test_the_wider_rule_stays_active(self):
        self.refused_supersede("branch")
        self.assertEqual(self.header(self.old)["status"], "active")

    def test_no_rule_is_written(self):
        self.refused_supersede("branch")
        self.assertEqual(self.listed(), [self.old])

    def test_a_feature_rule_is_refused(self):
        self.start_feature()
        self.assertIn(f"{self.old} holds for the whole repository", self.refused_supersede("feature"))

    def test_a_branch_rule_superseding_a_feature_rule_is_refused(self):
        self.start_feature()
        self.old = self.new("feature")
        self.assertIn(f"{self.old} holds for the whole feature", self.refused_supersede("branch"))


class WhenTheRuleIsNotActiveTests(SupersedeCase):
    def setUp(self):
        super().setUp()
        self.old = self.new("branch")
        self.replacement = self.supersede("branch", self.old)

    def test_a_superseded_rule_is_not_superseded_again(self):
        out = self.refused_new("--scope", "branch", "--supersedes", typed(self.old))
        self.assertIn(f"{self.old} is superseded", out)
        self.assertEqual(self.listed(), [self.old, self.replacement])

    def test_a_superseded_rule_refusal_names_its_replacement(self):
        out = self.refused_new("--scope", "branch", "--supersedes", typed(self.old))
        self.assertIn(f"{self.old} is superseded by {self.replacement}", out)
        self.assertNotIn("reactivate", out)

    def test_a_discarded_rule_is_not_superseded(self):
        self.records("discard", typed(self.replacement))
        out = self.refused_new("--scope", "repo", "--supersedes", typed(self.replacement))
        self.assertIn(f"{self.replacement} is discarded", out)
        self.assertEqual(self.listed(), [self.old, self.replacement])

    def test_a_superseded_rule_is_not_discarded(self):
        out = self.refused("discard", typed(self.old))
        self.assertIn(f"{self.old} is superseded", out)
        self.assertIn("nothing to discard", out)
        self.assertNotIn("use that one instead", out)
        self.assertEqual(self.header(self.old)["status"], "superseded")

    def test_a_discarded_rule_is_not_discarded_again(self):
        self.records("discard", typed(self.replacement), "--note", "first")
        self.assertIn("is discarded", self.refused("discard", typed(self.replacement), "--note", "second"))
        self.assertEqual(self.header(self.replacement)["note"], "first")

    def test_an_active_rule_is_not_reactivated(self):
        self.assertIn("only a superseded or discarded record is reactivated", self.refused("reactivate", typed(self.replacement)))


class WhenASupersedeWasLeftHalfDoneTests(SupersedeCase):
    def setUp(self):
        super().setUp()
        self.old = self.new("branch")
        self.replacement = self.supersede("branch", self.old)
        self.undo_supersede(self.old)

    def test_a_rerun_finishes_it_without_a_second_rule(self):
        rerun = self.supersede("branch", self.old)
        self.assertEqual(rerun, self.replacement)
        self.assert_superseded(self.old, self.replacement)
        self.assertEqual(self.listed(), [self.old, self.replacement])

    def test_a_rerun_with_another_title_writes_its_own_rule(self):
        rerun = self.new("branch", "--supersedes", typed(self.old), title="Another rule")
        self.assertNotEqual(rerun, self.replacement)


class WhenTheOldRuleWasReactivatedTests(SupersedeCase):
    def setUp(self):
        super().setUp()
        self.old = self.new("branch")
        self.replacement = self.supersede("branch", self.old)
        self.records("reactivate", typed(self.old))

    def test_superseding_it_again_writes_its_own_rule(self):
        self.assertNotEqual(self.supersede("branch", self.old), self.replacement)

    def test_the_new_supersede_drops_the_mark(self):
        again = self.supersede("branch", self.old)
        self.assert_superseded(self.old, again)
        self.assertIsNone(self.header(self.old).get("note"))


class SupersedeAcrossTheFeatureTests(SupersedeCase):
    def setUp(self):
        super().setUp()
        self.start_feature()

    def test_a_rerun_after_a_half_done_supersede_writes_no_second_rule(self):
        old = self.new("branch")
        replacement = self.supersede("feature", old)
        self.undo_supersede(old)
        self.assertEqual(self.supersede("feature", old), replacement)
        self.assert_superseded(old, replacement)
        self.assertEqual(sorted(self.listed()), sorted([old, replacement]))

    def test_a_feature_rule_supersedes_a_branch_rule(self):
        old = self.new("branch")
        self.assert_superseded(old, self.supersede("feature", old))

    def test_a_repository_rule_supersedes_a_feature_rule(self):
        old = self.new("feature")
        self.assert_superseded(old, self.supersede("repo", old))


class SourcesTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.start_feature()
        self.decision = self.records("new", "decision", "Poll export status").split()[0]

    def source_of(self, scope):
        return self.header(self.new(scope, "--from", ids.local(self.decision)))["from"]

    def test_a_branch_rule_stores_the_canonical_id_it_cites(self):
        self.assertEqual(self.source_of("branch"), self.decision)

    def test_a_repository_rule_stores_the_id_it_cites_with_its_name(self):
        self.assertEqual(self.source_of("repo"), f"{self.decision} (Poll export status)")


class RuleOutsideTheFeature:
    """The commands that take a rule kept outside the feature, in a worktree with no feature started."""

    scope = name = None

    def setUp(self):
        super().setUp()
        self.rule = self.new(self.scope)
        self.short = typed(self.rule)

    def list_line(self):
        return self.records("list", "--type", "guidance")

    def test_path_prints_its_file_for_an_abbreviated_id(self):
        self.assertEqual(self.records("path", self.short), self.file(self.rule))

    def test_list_shows_it_with_its_status(self):
        self.assertRegex(self.list_line(), rf"^{self.rule} guidance: {TITLE}  \[api \S+ active\]")

    def test_names_says_its_scope(self):
        self.assertEqual(self.records("names", self.rule), f"{self.short}: {self.name}: {TITLE}")

    def test_gloss_names_it_after_its_short_form(self):
        shown = records.gloss(self.feat, f"See {self.rule}.", records.feature_ids(self.feat))
        self.assertEqual(shown, f"See {self.short} ({self.name}: {TITLE}).")

    def test_discard_sets_its_status_and_note(self):
        self.records("discard", self.short, "--note", "promoted to CLAUDE.md")
        self.assertEqual((self.header(self.rule)["status"], self.header(self.rule)["note"]), ("discarded", "promoted to CLAUDE.md"))

    def test_discard_keeps_the_branch_it_was_recorded_on(self):
        self.records("discard", self.short)
        self.assertEqual(self.header(self.rule)["branch"], "feat/x")

    def test_a_discarded_rule_is_listed_as_discarded(self):
        self.records("discard", self.short)
        self.assertIn(" discarded]", self.list_line())

    def test_names_gives_the_status_of_a_discarded_rule(self):
        self.records("discard", self.short)
        self.assertEqual(self.records("names", self.rule), f"{self.short}: {self.name}: {TITLE} (discarded)")

    def test_reactivate_makes_it_active_and_drops_the_note(self):
        self.records("discard", self.short, "--note", "retracted")
        self.records("reactivate", self.short)
        header = self.header(self.rule)
        self.assertEqual((header["status"], header.get("note")), ("active", None))


class BranchRuleOutsideTheFeatureTests(RuleOutsideTheFeature, RuleCase):
    scope, name = "branch", "branch rule"


class RepositoryRuleOutsideTheFeatureTests(RuleOutsideTheFeature, RuleCase):
    scope, name = "repo", "repository rule"


class WithNoRuleAndNoFeatureTests(RuleCase):
    def test_list_has_no_rules(self):
        self.assertEqual(self.listed(), [])

    def test_a_record_id_still_asks_for_a_feature(self):
        for cmd in ("path", "discard", "reactivate"):
            with self.subTest(cmd):
                self.assertIn("no feature in", self.refused(cmd, "DEC-x7qa"))


class AbbreviatedIdOfTwoScopesTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.new("branch", canonical=BRANCH_RULE)
        self.new("repo", canonical=REPOSITORY_RULE)
        self.both = listed_for_a_choice(BRANCH_RULE, REPOSITORY_RULE)

    def test_each_command_that_takes_a_rule_refuses_it_with_both_canonical_ids(self):
        for cmd in ("path", "discard", "reactivate"):
            with self.subTest(cmd):
                self.assertIn(self.both, self.refused(cmd, "GUIDE-k3f9"))

    def test_supersedes_refuses_it_with_both_canonical_ids(self):
        self.assertIn(self.both, self.refused_new("--scope", "branch", "--supersedes", "GUIDE-k3f9"))

    def test_names_lists_both_canonical_ids(self):
        self.assertEqual(self.records("names", "GUIDE-k3f9"), f"GUIDE-k3f9: more than one id: {self.both}")

    def test_more_of_the_number_names_one_rule(self):
        self.assertEqual(self.records("path", "GUIDE-k3f9z"), self.file(REPOSITORY_RULE))

    def test_a_canonical_id_names_one_rule(self):
        self.assertEqual(os.path.dirname(self.file(BRANCH_RULE)), paths.guidance_dir(self.feat))

    def test_a_feature_rule_with_the_same_start_is_listed_among_them(self):
        self.start_feature()
        self.new("feature", canonical=FEATURE_RULE)
        self.assertIn(listed_for_a_choice(FEATURE_RULE, BRANCH_RULE, REPOSITORY_RULE), self.refused("path", "GUIDE-k3f9"))


class ListingEveryScopeTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.start_feature()
        self.repository_rule = self.new("repo")
        self.feature_rule = self.new("feature")
        self.branch_rule = self.new("branch")

    def test_lists_the_narrowest_scope_first(self):
        self.assertEqual(self.listed(), [self.branch_rule, self.feature_rule, self.repository_rule])

    def test_the_active_filter_drops_a_superseded_rule_of_any_scope(self):
        newer = self.new("repo", "--supersedes", typed(self.branch_rule))
        self.assertEqual(self.listed("--active"), [self.feature_rule, self.repository_rule, newer])

    def test_a_listing_of_every_type_holds_the_features_records_only(self):
        self.assertEqual([line.split()[0] for line in self.records("list").splitlines()], [self.feature_rule])

    def test_tag_refuses_a_rule_kept_outside_the_feature(self):
        self.assertIn("names no id of this feature", self.refused("tag", typed(self.branch_rule), "--area", "delivery"))


class AFileThatIsNoRuleTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.stray = os.path.join(paths.guidance_dir(self.feat), f"{ids.local(REPOSITORY_RULE)}.md")
        write_file(self.stray, f"---\nid: {REPOSITORY_RULE}\ncreated: 2026-12-01T14:32:05.123Z\ntype: guidance\ntitle: {TITLE}\nstatus: active\n---\n")
        _, self.out, self.warnings = self.listed_with_warnings()

    def test_a_file_whose_id_is_of_another_home_is_not_listed(self):
        self.assertEqual(self.out, "")

    def test_list_warns_that_it_is_left_out(self):
        self.assertIn(f"has the id {REPOSITORY_RULE}, not a worktree id that ends in GUIDE-k3f9zz0", self.warnings)
        self.assertIn("it is left out of the branch rules", self.warnings)


@unittest.skipIf(os.geteuid() == 0, "root reads a directory whose mode is 0")
class WhenTheRuleStoreCannotBeListedTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.rule = self.new("repo")
        self.store = os.path.dirname(self.file(self.rule))
        os.chmod(self.store, 0)
        self.addCleanup(os.chmod, self.store, 0o755)

    def test_list_warns_and_lists_nothing(self):
        _, out, warnings = self.listed_with_warnings()
        self.assertEqual(out, "")
        self.assertIn(f"{self.store} cannot be read (PermissionError); nothing from it is in the repository rules", warnings)

    def test_a_lookup_by_id_warns_that_the_store_cannot_be_read(self):
        code, out = run_script("records", "discard", self.feat, typed(self.rule))
        self.assertNotEqual(code, 0)
        self.assertIn(f"warning: {self.store} cannot be read", out)

    def test_the_guidance_file_still_prints_and_warns(self):
        _, out, warnings = run_in_process("guidance", self.feat)
        self.assertIn("## Repository guidance", out)
        self.assertIn(f"warning: {self.store} cannot be read", warnings)


class WhenTheRuleStoreIsMissingTests(RuleCase):
    def test_list_has_no_rules_and_no_warning(self):
        _, out, warnings = self.listed_with_warnings()
        self.assertEqual((out, warnings), ("", ""))


class WhenARuleFileIsNotTextTests(RuleCase):
    def setUp(self):
        super().setUp()
        self.rule = self.new("branch")
        with open(self.file(self.rule), "wb") as f:
            f.write(b"\xff\xfe\x00")

    def test_list_warns_that_it_is_left_out(self):
        _, out, warnings = self.listed_with_warnings()
        self.assertEqual(out, "")
        self.assertIn("cannot be read (UnicodeDecodeError)", warnings)


class RulesOutsideAGitRepositoryTests(TempCase):
    def test_a_directory_that_is_no_repository_lists_no_rules(self):
        os.makedirs(self.path("plain"))
        self.assertEqual(run_ok("records", "list", self.path("plain"), "--type", "guidance"), "")


RULE_TEXT = "Keep each handler under a screen."


class GuidanceFileCase(RuleCase):
    def rule(self, scope, *args, text=RULE_TEXT):
        """The id of a rule written at scope with text as its Rule section."""
        rule = self.new(scope, *args)
        with open(self.file(rule), "a", encoding="utf-8") as f:
            f.write(f"## Rule\n\n{text}\n")
        return rule

    def guidance(self, wt=None):
        return run_ok("guidance", wt or self.feat)

    def warnings(self):
        _, _, err = run_in_process("guidance", self.feat)
        return err

    def sections(self):
        return re.findall(r"^## (.+)$", self.guidance(), re.M)

    def section(self, title, wt=None):
        return self.guidance(wt).split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0].strip()


class GuidanceFileWithNoFeatureTests(GuidanceFileCase):
    def test_lists_branch_scope_then_the_branch_and_repository_guidance(self):
        self.assertEqual(self.sections(), ["Branch scope", "Branch guidance", "Repository guidance"])

    def test_an_empty_scope_says_none(self):
        for title in ("Branch guidance", "Repository guidance"):
            with self.subTest(title):
                self.assertEqual(self.section(title), "None.")

    def test_the_first_line_names_the_three_scopes_and_that_the_narrower_holds(self):
        self.assertIn(
            "narrowest scope first: the branch, the feature, and the repository. Where rules of two scopes disagree, the narrower scope holds.",
            self.guidance().splitlines()[2],
        )

    def test_the_context_flag_is_refused(self):
        code, _ = run_script("guidance", self.feat, "--context", self.path("REVIEW-CONTEXT.md"))
        self.assertNotEqual(code, 0)


class GuidanceFileWithAFeatureTests(GuidanceFileCase):
    def setUp(self):
        super().setUp()
        self.start_feature()

    def test_lists_the_feature_guidance_between_the_branch_and_the_repository(self):
        self.assertEqual(self.sections(), ["Branch scope", "Branch guidance", "Feature guidance", "Repository guidance"])

    def test_an_empty_feature_scope_says_none(self):
        self.assertEqual(self.section("Feature guidance"), "None.")


class GuidanceFileRulesTests(GuidanceFileCase):
    def setUp(self):
        super().setUp()
        self.start_feature()
        self.rules = {
            title: self.rule(scope) for scope, title in (("branch", "Branch guidance"), ("feature", "Feature guidance"), ("repo", "Repository guidance"))
        }

    def test_each_rule_is_printed_in_its_scopes_section_under_its_canonical_id(self):
        for title, rule in self.rules.items():
            with self.subTest(title):
                self.assertEqual(self.section(title), f"### {rule}. {TITLE}\n\n{RULE_TEXT}")

    def test_a_superseded_rule_leaves_the_file(self):
        old = self.rules["Branch guidance"]
        self.new("repo", "--supersedes", typed(old))
        self.assertNotIn(old, self.guidance())

    def test_a_discarded_rule_leaves_the_file(self):
        self.records("discard", typed(self.rules["Repository guidance"]))
        self.assertNotIn(self.rules["Repository guidance"], self.guidance())


class RepositoryRuleInAnotherWorktreeTests(GuidanceFileCase):
    def setUp(self):
        super().setUp()
        self.repository_rule = self.rule("repo")
        self.branch_rule = self.rule("branch")

    def test_its_guidance_file_carries_the_repository_rule(self):
        self.assertIn(f"### {self.repository_rule}. ", self.section("Repository guidance", wt=self.other))

    def test_its_guidance_file_leaves_out_the_branch_rule(self):
        self.assertEqual(self.section("Branch guidance", wt=self.other), "None.")


class GuidanceFileWithNoConfigRowTests(GuidanceFileCase):
    def setUp(self):
        super().setUp()
        self.repository_rule = self.rule("repo")
        self.unconfigure()

    def test_still_lists_the_repository_rules(self):
        self.assertIn(f"### {self.repository_rule}. ", self.section("Repository guidance"))


class CodeNamingWarningTests(GuidanceFileCase):
    CODE_NAMING_RULE = "Keep `export_handler.py` small."

    def test_warns_about_a_branch_rule_that_names_code(self):
        rule = self.rule("branch", text=self.CODE_NAMING_RULE)
        self.assertIn(f"warning: {rule}: ", self.warnings())

    def test_never_warns_about_a_repository_rule_that_names_code(self):
        self.rule("repo", text=self.CODE_NAMING_RULE)
        self.assertEqual(self.warnings(), "")


if __name__ == "__main__":
    unittest.main()
