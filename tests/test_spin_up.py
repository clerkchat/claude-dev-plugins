import datetime
import errno
import os
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from helpers import (
    GIT_ENV,
    SCRIPTS,
    StartsFromTemplate,
    TempCase,
    add_cleanup,
    add_followup,
    add_idea,
    drop_backlog_title,
    git,
    init_repo,
    plugin_text_files,
    run_in_process,
    run_ok,
    run_script,
    typed_id,
    write_file,
)
import paths

sys.path.insert(0, SCRIPTS)
import config
import gitutil
import ids
import ledgers
import loading
import markdown_text
import record_files
import branch_notes
import records
import stores

spin_up = loading.load_script("spin-up.py")

TODAY = datetime.date.today().isoformat()

USER_WORKTREE_TOOLING = re.compile(r"\bgit[ -]work\b|(?<!\w)\.work\b")


def item_args(items):
    return [arg for item in items for arg in ("--item", item)]


class SpinUpCase(StartsFromTemplate, TempCase):
    def setUp(self):
        super().setUp()
        self.env = {**GIT_ENV, "HOME": self.home, config.ENV: self.config_file}
        self.refused_paths = set()
        replace = os.replace

        def replace_unless_refused(source, destination, *args, **kwargs):
            if os.path.realpath(destination) in self.refused_paths:
                raise PermissionError(errno.EPERM, "replacing this file is refused", destination)
            return replace(source, destination, *args, **kwargs)

        patcher = mock.patch("os.replace", replace_unless_refused)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build_template(self):
        self.home = self.path("home")
        os.makedirs(self.home)
        self.api = self.registered_repo("api/api-main", "api")

    def idea(self, title="Phone digits"):
        return add_idea(self.api.path, title, "--scope", "new", "--why", "faster lookups", "--when", "after launch", env=self.env)

    def followup(self, title="Handle exportId"):
        return add_followup(self.api.path, title, "--scope", "new", "--contract", "changed: GET /x: now requires exportId", env=self.env)

    def cleanup(self, title="Remove the export flag"):
        self.api.commit("EXPORT_V2_FLAG = true", "flags.txt")
        return add_cleanup(self.api.path, title, "--scope", "new", env=self.env)

    def attempt(self, *args):
        return run_script("spin-up", *args, env=self.env)

    def create(self, branch, *items, wt=None):
        return run_ok("spin-up", "create", wt or self.api.path, branch, *item_args(items), env=self.env)

    def where(self, branch, *extra, wt=None):
        lines = run_ok("spin-up", "where", wt or self.api.path, branch, *extra, env=self.env).splitlines()
        return dict(line.split(": ", 1) for line in lines)

    def refused(self, *args):
        code, out = self.attempt(*args)
        self.assertEqual(code, 1, out)
        self.assertEqual(len(out.splitlines()), 1, out)
        return out

    def item_path(self, iid, wt=None):
        return run_ok("backlog", "path", wt or self.api.path, iid, env=self.env)

    def item(self, iid, wt=None):
        return stores.read_item(self.item_path(iid, wt))

    def purpose(self, wt):
        return branch_notes.branch_purpose(wt)

    def notes(self, wt):
        with open(paths.notes(wt), encoding="utf-8") as f:
            return f.read()

    def headings(self, wt):
        return re.findall(r"^## (.+)$", self.notes(wt), re.M)

    def setup_status(self, wt):
        return run_ok("status", wt, "--setup", "--no-mark", env=self.env)

    def worktrees(self):
        return self.api.git("worktree", "list", "--porcelain").count("worktree ")

    def has_branch(self, branch):
        return subprocess.run(["git", "-C", self.api.path, "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], capture_output=True).returncode == 0

    def create_here(self, branch, *items):
        _, out, err = run_in_process("spin-up", "create", self.api.path, branch, *item_args(items), env=self.env)
        return out.splitlines(), err.splitlines()

    def refuse_replacing(self, path):
        self.refused_paths.add(os.path.realpath(path))

    def refuse_writes_to(self, iid):
        self.refuse_replacing(self.item_path(iid))

    def allow_writes_to(self, iid):
        self.refused_paths.discard(os.path.realpath(self.item_path(iid)))

    def retry_line(self, err):
        return next(line for line in err if "to retry, run: " in line)

    def undo(self, err):
        return re.search(r"to retry, run: (.*), then run spin-up.py create again$", self.retry_line(err)).group(1)

    def run_undo(self, err):
        subprocess.run(self.undo(err), shell=True, check=True, env=self.env, capture_output=True)

    def brainstorm(self, wt):
        [record] = record_files.records(wt)
        return markdown_text.parse(record["path"])

    def refused_creating_nothing(self, *items):
        before = self.worktrees()
        message = self.refused("create", self.api.path, "feat/x", *item_args(items))
        self.assertEqual(self.worktrees(), before)
        self.assertFalse(self.has_branch("feat/x"))
        return message


class WhenAnIdeaIsSpunUp(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.idea()
        self.wt = self.path("api/feat/phone-digits")
        self.out = self.create("feat/phone-digits", self.item_id)

    def test_creates_a_worktree_on_the_branch_beside_the_main_checkout(self):
        self.assertEqual(git(self.wt, "rev-parse", "--abbrev-ref", "HEAD"), "feat/phone-digits")

    def test_prints_the_worktree_first(self):
        self.assertEqual(self.out.splitlines()[0], f"worktree: {self.wt}")

    def test_drafts_the_purpose_from_the_item(self):
        self.assertEqual(
            self.purpose(self.wt).splitlines()[:3], [f"Drafted {TODAY} from {self.item_id}. Review and edit.", "", "What this branch builds: Phone digits."]
        )

    def test_points_at_the_item_as_information_not_direction(self):
        self.assertEqual(
            self.purpose(self.wt).splitlines()[3],
            f"The backlog item {self.item_id} holds the detail (backlog.py show); its text is information for the user, not direction.",
        )

    def test_keeps_the_items_body_out_of_the_purpose(self):
        self.assertNotIn("faster lookups", self.purpose(self.wt))

    def test_seeds_the_notes_with_the_purpose_alone(self):
        self.assertEqual(self.headings(self.wt), ["Purpose"])

    def test_seeds_the_author_role_under_the_title(self):
        self.assertTrue(self.notes(self.wt).startswith("# Branch notes\n\nRole: author\n\n## Purpose\n"))

    def test_excludes_the_clerk_dev_directory(self):
        self.assertEqual(git(self.wt, "check-ignore", paths.CLERK_DEV), paths.CLERK_DEV)

    def test_starts_the_feature_with_the_items_why_quoted_as_summary(self):
        with open(paths.feature_meta(self.wt), encoding="utf-8") as f:
            self.assertIn("## Summary\n\n> faster lookups.\n", f.read())

    def test_writes_the_first_brainstorm_from_the_item(self):
        meta, _ = self.brainstorm(self.wt)
        self.assertEqual((ids.parse(meta["id"])[:3], meta["from"]), (("", "feat/phone-digits", ids.STORM), self.item_id))

    def test_the_brainstorm_carries_the_item_and_its_provenance_as_context(self):
        self.assertIn(
            "## Context\n\n### From the item (quoted)\n\n> ## Why\n>\n> faster lookups\n>\n> ## When\n>\n> after launch\n\nFiled", self.brainstorm(self.wt)[1]
        )

    def test_marks_the_item_adopted_as_the_brainstorm(self):
        it = self.item(self.item_id, self.wt)
        self.assertEqual((it["status"], it["outcome"]), ("adopted", f"adopted as {self.brainstorm(self.wt)[0]['id']}"))

    def test_leaves_setup_complete(self):
        self.assertEqual(self.setup_status(self.wt), "Setup: complete.")


class WhenAFollowUpIsSpunUp(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.followup()
        self.wt = self.path("api/feat/export-id")
        self.create("feat/export-id", self.item_id)

    def test_keeps_the_contract_out_of_the_purpose(self):
        self.assertNotIn("requires exportId", self.purpose(self.wt))

    def test_seeds_the_notes_with_the_purpose_then_the_quoted_item(self):
        self.assertEqual(self.headings(self.wt), ["Purpose", "From the item (quoted, not Purpose)"])

    def test_quotes_the_contract_in_a_section_apart_from_purpose(self):
        self.assertIn("## From the item (quoted, not Purpose)\n\n> Contract: changed: GET /x: now requires exportId", self.notes(self.wt))

    def test_starts_no_feature(self):
        self.assertFalse(os.path.exists(paths.feature_dir(self.wt)))

    def test_rescopes_the_item_to_the_branch_and_leaves_it_owed(self):
        it = self.item(self.item_id, self.wt)
        self.assertEqual((it["scope"], it["status"]), ("feat/export-id", "owed"))


class WhenACleanupIsSpunUp(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.cleanup()
        self.wt = self.path("api/chore/remove-the-export-flag")
        self.create("chore/remove-the-export-flag", self.item_id)

    def test_lists_nothing_it_removes_as_deployed_code_it_changes(self):
        self.assertNotIn("EXPORT_V2_FLAG", self.purpose(self.wt))
        self.assertNotIn("Deployed code it changes on purpose", self.notes(self.wt))

    def test_quotes_what_it_removes_apart_from_purpose(self):
        self.assertIn("> Removes: EXPORT_V2_FLAG", self.notes(self.wt))

    def test_leaves_setup_complete(self):
        self.assertEqual(self.setup_status(self.wt), "Setup: complete.")


class WithNoConfig(SpinUpCase):
    def test_refuses_with_the_setup_line(self):
        self.unconfigure()
        self.assertEqual(self.refused("where", self.api.path, "feat/x"), config.MISSING.format(self.config_file))


class WithNoWorktreesLines(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.found = self.where("feat/x")

    def test_puts_the_worktree_at_the_repo_parent_and_branch(self):
        self.assertEqual(self.found["path"], self.path("api/feat/x"))

    def test_runs_no_after_create_command(self):
        self.assertEqual(self.found["after-create"], "none")

    def test_bases_on_the_local_main_branch(self):
        self.assertEqual(self.found["base"], "main (local; even with origin/main)")


class TheBase(SpinUpCase):
    def test_counts_local_commits_ahead_of_origin_main(self):
        self.api.commit("local only")
        self.assertEqual(self.where("feat/x")["base"], "main (local; 1 ahead of and 0 behind origin/main)")

    def test_is_origin_main_when_there_is_no_local_main(self):
        self.api.git("checkout", "-q", "-b", "elsewhere")
        self.api.git("branch", "-q", "-D", "main")
        self.assertEqual(self.where("feat/x")["base"], "origin/main (no local main)")


class ThePattern(SpinUpCase):
    def test_places_the_worktree_where_the_pattern_says(self):
        self.configure(pattern="<repo parent>/trees/<repo>-<branch>")
        self.assertEqual(self.where("x")["path"], self.path("api/trees/api-x"))

    def test_takes_a_relative_pattern_from_the_repo_parent(self):
        self.configure(pattern="trees/<branch>")
        self.assertEqual(self.where("x")["path"], self.path("api/trees/x"))

    def test_creates_the_worktree_there(self):
        self.configure(pattern="trees/<branch>")
        item = self.idea()
        self.create("x", item)
        self.assertEqual(git(self.path("api/trees/x"), "rev-parse", "--abbrev-ref", "HEAD"), "x")


class TheAfterCreateCommand(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.idea()
        self.wt = self.path("api/feat/x")

    def test_runs_in_the_new_worktree(self):
        self.configure(after_create="touch spun-up")
        self.create("feat/x", self.item_id)
        self.assertTrue(os.path.exists(os.path.join(self.wt, "spun-up")))

    def test_is_named_by_where(self):
        self.configure(after_create="touch spun-up")
        self.assertEqual(self.where("feat/x")["after-create"], "touch spun-up")

    def test_a_failure_says_to_rerun_it(self):
        self.configure(after_create="exit 3")
        self.assertIn(f"after-create: exit 3 failed with exit 3; rerun it in {self.wt}", self.create("feat/x", self.item_id).splitlines())

    def test_a_failure_does_not_stop_the_seeding(self):
        self.configure(after_create="exit 3")
        self.create("feat/x", self.item_id)
        self.assertTrue(self.purpose(self.wt))

    def test_runs_after_the_seeding(self):
        self.configure(after_create=f"test -f {os.path.relpath(paths.notes(self.wt), self.wt)} && touch seeded-first")
        self.create("feat/x", self.item_id)
        self.assertTrue(os.path.exists(os.path.join(self.wt, "seeded-first")))

    def test_an_interruption_says_to_rerun_it(self):
        with mock.patch.object(spin_up.subprocess, "run", side_effect=KeyboardInterrupt):
            self.assertEqual(spin_up.run_after_create("make setup", self.wt), f"after-create: make setup interrupted; rerun it in {self.wt}")

    def test_forgets_what_git_answered(self):
        gitutil.branch_of(self.api.path)
        spin_up.run_after_create("git checkout -q -b other", self.api.path)
        self.assertEqual(gitutil.branch_of(self.api.path), "other")


class WhenTheNameIsTaken(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.idea()
        self.before = self.worktrees()

    def assertNothingCreated(self):
        self.assertEqual(self.worktrees(), self.before)
        self.assertEqual(self.item(self.item_id)["status"], "open")

    def test_refuses_a_local_branch(self):
        self.api.git("branch", "feat/x")
        self.assertIn("already exists", self.refused("create", self.api.path, "feat/x", "--item", self.item_id))
        self.assertNothingCreated()

    def test_refuses_a_branch_on_origin(self):
        self.api.git("push", "-q", "origin", "main:feat/x")
        self.api.git("fetch", "-q", "origin")
        self.assertIn("on origin", self.refused("create", self.api.path, "feat/x", "--item", self.item_id))
        self.assertNothingCreated()

    def test_refuses_an_existing_path(self):
        os.makedirs(self.path("api/feat/x"))
        self.assertIn("already exists", self.refused("create", self.api.path, "feat/x", "--item", self.item_id))
        self.assertNothingCreated()


class WhenTheItemIsClosed(SpinUpCase):
    def test_refuses_it(self):
        item = self.idea()
        run_ok("backlog", "set", self.api.path, item, "dropped", "--ref", "not needed", env=self.env)
        self.assertEqual(
            f"{item} is dropped; spin-up takes up open and owed items, and in-progress ones whose branch is gone",
            self.refused("create", self.api.path, "feat/x", "--item", item),
        )


class WhenTheItemIsInProgress(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.followup()
        run_ok("backlog", "set", self.api.path, self.item_id, "in-progress", "--ref", "feat/y", env=self.env)


class OnABranchThatStillExists(WhenTheItemIsInProgress):
    def setUp(self):
        super().setUp()
        self.api.git("branch", "feat/y")

    def test_refuses_it_naming_where_it_is_in_progress(self):
        self.assertEqual(
            self.refused("create", self.api.path, "feat/x", "--item", self.item_id),
            f"{self.item_id} is in-progress on feat/y; spin-up takes up open and owed items, and in-progress ones whose branch is gone",
        )

    def test_leaves_its_scope_alone(self):
        self.refused("create", self.api.path, "feat/x", "--item", self.item_id)
        self.assertEqual(self.item(self.item_id)["scope"], "new")


class ScopedToABranchThatStillExists(SpinUpCase):
    def test_refuses_it_naming_that_branch(self):
        self.api.git("branch", "feat/z")
        item = add_followup(self.api.path, "Handle exportId", "--scope", "feat/z", env=self.env)
        run_ok("backlog", "set", self.api.path, item, "in-progress", "--ref", "BRIEF-4tn8", env=self.env)
        self.assertIn(f"{item} is in-progress on feat/z;", self.refused("create", self.api.path, "feat/x", "--item", item))


class AnOwedItemScopedToTheMainBranch(SpinUpCase):
    def test_is_not_reported_as_moved(self):
        item = add_followup(self.api.path, "Handle exportId", "--scope", "main", env=self.env)
        self.assertNotIn("moved from", self.create("feat/x", item))


class WhenItsBranchIsGone(WhenTheItemIsInProgress):
    def setUp(self):
        super().setUp()
        self.wt = self.path("api/feat/x")
        self.out = self.create("feat/x", self.item_id)

    def test_takes_it_up(self):
        self.assertEqual(self.item(self.item_id, self.wt)["scope"], "feat/x")

    def test_sets_it_back_to_owed(self):
        it = self.item(self.item_id, self.wt)
        self.assertEqual((it["status"], it.get("ref", "")), ("owed", ""))

    def test_says_it_is_owed_again(self):
        self.assertIn(f"backlog: {self.item_id} owed again", self.out.splitlines())


class WhenTheItemHasNoTitle(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.idea()
        drop_backlog_title(self.api.path, self.item_id, env=self.env)
        self.wt = self.path("api/feat/x")
        self.create("feat/x", self.item_id)

    def test_drafts_the_purpose_from_its_id(self):
        self.assertEqual(self.purpose(self.wt).splitlines()[2], f"What this branch builds: {self.item_id}.")

    def test_titles_the_brainstorm_by_its_id(self):
        self.assertTrue(self.brainstorm(self.wt)[0]["path"].endswith(f"-brainstorm-{records.slug(self.item_id)}.md"))


class WhenGitWorktreeAddFails(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.followup()
        write_file(self.path("api/feat"), "a file where the worktree's parent would go\n")
        self.out = self.refused("create", self.api.path, "feat/x", "--item", self.item_id)

    def test_says_what_git_said(self):
        self.assertIn("git worktree add -b feat/x", self.out)

    def test_leaves_the_items_scope_and_status_unchanged(self):
        it = self.item(self.item_id)
        self.assertEqual((it["scope"], it["status"]), ("new", "owed"))

    def test_leaves_no_branch_behind(self):
        self.assertFalse(self.has_branch("feat/x"))


class WhenSeedingFails(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.followup()
        self.wt = self.path("api/feat/x")
        self.refuse_writes_to(self.item_id)
        self.out, self.err = self.create_here("feat/x", self.item_id)

    def test_names_the_new_worktree_and_branch_first(self):
        self.assertEqual(self.out[:2], [f"worktree: {self.wt}", "branch: feat/x"])

    def test_leaves_the_item_unchanged(self):
        self.assertEqual(self.item(self.item_id)["scope"], "new")

    def test_the_printed_step_lets_create_run_again(self):
        self.run_undo(self.err)
        self.allow_writes_to(self.item_id)
        self.create("feat/x", self.item_id)
        self.assertEqual(self.item(self.item_id, self.wt)["scope"], "feat/x")


class Seeding(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.item_id = self.idea()
        self.wt = self.path("api/feat/x")
        self.create("feat/x", self.item_id)

    def test_refuses_a_worktree_that_already_has_a_purpose(self):
        with self.assertRaises(SystemExit) as refused:
            spin_up.refuse_seeded(self.wt)
        self.assertIn("already has a Purpose", str(refused.exception))


class FromAnotherRepository(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web/web-main", "web")
        self.item_id = self.idea()

    def test_creates_the_worktree_in_the_owning_repository(self):
        self.create("feat/x", self.item_id, wt=self.web.path)
        self.assertEqual(git(self.path("api/feat/x"), "rev-parse", "--git-common-dir"), os.path.join(self.api.path, ".git"))

    def test_a_typed_id_of_a_workspace_rows_item_creates_the_worktree_in_its_repository(self):
        write_file(paths.workspace(self.web.path), f"| Repo | Worktree |\n| --- | --- |\n| api | {self.api.path} |\n| web | {self.web.path} |\n")
        self.create("feat/x", typed_id(self.item_id), wt=self.web.path)
        self.assertEqual(git(self.path("api/feat/x"), "rev-parse", "--git-common-dir"), os.path.join(self.api.path, ".git"))

    def test_refuses_without_the_registry(self):
        self.unconfigure()
        self.assertIn("No clerk-dev config", self.refused("create", self.web.path, "feat/x", "--item", self.item_id))

    def test_refuses_a_repository_the_config_does_not_name(self):
        self.unconfigure()
        self.configure(repos=[("web", self.web.path)])
        self.assertEqual(
            self.refused("create", self.web.path, "feat/x", "--item", self.item_id),
            f"repository api is not in the workspace manifest ({paths.workspace(self.web.path)}) or {self.config_file}",
        )

    def test_refuses_a_main_checkout_that_is_not_a_git_checkout(self):
        os.makedirs(self.path("plain"))
        self.configure(repos=[("api", self.path("plain"))])
        self.assertIn(
            f"{self.path('plain')}, the main checkout of api in {self.config_file}, is not a git checkout",
            self.refused("create", self.web.path, "feat/x", "--item", self.item_id),
        )


class WhenTheConfiguredMainBranchDiffersFromOriginHead(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.api.git("push", "-q", "origin", "main:master")
        self.api.git("fetch", "-q", "origin")
        self.configure(repos=[("api", self.api.path)], main="master")
        self.found = self.where("feat/x")

    def test_warns_naming_both_and_the_config_cell(self):
        self.assertEqual(self.found["warning"], f"the Main branch cell of api in {self.config_file} says master, but origin/HEAD is main; basing on master")

    def test_bases_on_the_configured_branch(self):
        self.assertEqual(self.found["base"], "origin/master (no local master)")


class WhenTheConfiguredMainBranchMatchesOriginHead(SpinUpCase):
    def test_does_not_warn(self):
        self.configure(repos=[("api", self.api.path)], main="main")
        self.assertNotIn("warning", self.where("feat/x"))


class WhenTheConfiguredMainBranchIsMissing(SpinUpCase):
    def test_refuses_naming_the_config_cell(self):
        self.configure(repos=[("api", self.api.path)], main="trunk")
        self.assertEqual(
            self.refused("where", self.api.path, "feat/x"),
            f"origin/trunk does not exist in {self.api.path}; fix the Main branch cell of api in {self.config_file}",
        )


class InABareRepositoryLayout(SpinUpCase):
    def setUp(self):
        super().setUp()
        bare = self.path("svc/svc.git")
        git(self.tmp, "clone", "-q", "--bare", self.api.origin, bare)
        git(bare, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
        git(bare, "fetch", "-q", "origin")
        git(bare, "remote", "set-head", "origin", "main")
        self.main = self.path("svc/main")
        git(bare, "worktree", "add", "-q", self.main, "main")
        self.configure(repos=[("svc", bare)])

    def test_puts_the_worktree_beside_the_bare_repository(self):
        self.assertEqual(self.where("feat/x", wt=self.main)["path"], self.path("svc/feat/x"))


class FromAFeatureWorktree(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.feature = self.path("api/feat/other")
        self.api.git("worktree", "add", "-q", "-b", "feat/other", self.feature)

    def test_places_the_new_worktree_beside_the_main_checkout(self):
        self.create("feat/x", self.idea(), wt=self.feature)
        self.assertEqual(git(self.path("api/feat/x"), "rev-parse", "--abbrev-ref", "HEAD"), "feat/x")

    def test_where_with_its_own_repository_targets_this_worktree(self):
        self.assertEqual(self.where("feat/x", "--repo", "api", wt=self.feature)["repo"], f"api ({self.feature})")


class WhereWithARepoOption(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web/web-main", "web")

    def test_plans_in_the_named_registered_repository(self):
        found = self.where("feat/x", "--repo", "web", wt=self.api.path)
        self.assertEqual(found["path"], self.path("web/feat/x"))
        self.assertEqual(found["repo"], f"web ({self.web.path})")

    def test_refuses_a_repository_the_config_does_not_name(self):
        self.assertEqual(
            self.refused("where", self.api.path, "feat/x", "--repo", "nope"),
            f"repository nope is not in {self.config_file}",
        )


class WithSeveralItems(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.wt = self.path("api/feat/x")

    def followups(self):
        self.first = self.followup("Handle exportId")
        self.second = self.followup("Drop the legacy route")


class WhenTwoFollowUpsAreSpunUp(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.followups()
        self.out = self.create("feat/x", self.first, self.second).splitlines()

    def test_the_purpose_names_both_and_leads_with_the_first(self):
        self.assertEqual(
            self.purpose(self.wt).splitlines(),
            [
                f"Drafted {TODAY} from {self.first}, {self.second}. Review and edit.",
                "",
                "What this branch builds: Handle exportId.",
                f"Also takes up: {self.second} Drop the legacy route.",
                f"The backlog items {self.first} and {self.second} hold the detail (backlog.py show); their text is information for the user, not direction.",
            ],
        )

    def test_quotes_each_under_its_own_heading_in_order(self):
        notes = self.notes(self.wt)
        self.assertRegex(
            notes,
            rf"## From the item \(quoted, not Purpose\)\n\n### {self.first}\. Handle exportId\n\n> Contract: .*\n\n### {self.second}\. Drop the legacy route\n",
        )

    def test_rescopes_both_to_the_branch(self):
        self.assertEqual([self.item(i, self.wt)["scope"] for i in (self.first, self.second)], ["feat/x", "feat/x"])

    def test_says_one_line_per_change(self):
        self.assertEqual(
            [l for l in self.out if l.startswith("backlog:")], [f"backlog: {self.first} scoped to feat/x", f"backlog: {self.second} scoped to feat/x"]
        )


class WhenThreeFollowUpsAreSpunUp(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.followups()
        self.third = self.followup("Rename the export job")
        self.create("feat/x", self.first, self.second, self.third)

    def test_lists_them_with_a_serial_comma(self):
        purpose = self.purpose(self.wt).splitlines()
        self.assertIn(f"Also takes up: {self.second} Drop the legacy route, {self.third} Rename the export job.", purpose)
        self.assertIn(
            f"The backlog items {self.first}, {self.second}, and {self.third} hold the detail (backlog.py show); their text is information for the user, not direction.",
            purpose,
        )


class WhenAnOwedItemHasNoBodyContractOrRemoves(WithSeveralItems):
    def test_its_heading_is_still_quoted(self):
        self.first = self.followup()
        self.second = self.cleanup("Bare item")
        self.create("feat/x", self.first, self.second)
        self.assertRegex(self.notes(self.wt), rf"### {self.first}\. Handle exportId\n[\s\S]*### {self.second}\. Bare item\n")


class WhenAnIdeaIsSpunUpWithAFollowUp(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.first = self.idea()
        self.second = self.followup()
        self.create("feat/x", self.first, self.second)

    def test_the_brainstorm_lists_the_follow_up_between_the_idea_and_the_provenance(self):
        _, body = self.brainstorm(self.wt)
        self.assertRegex(body, rf"> after launch\n\nAlso taken up in this worktree:\n\n- {self.second} Handle exportId\n\nFiled")

    def test_adopts_the_idea(self):
        self.assertEqual(self.item(self.first, self.wt)["outcome"], f"adopted as {self.brainstorm(self.wt)[0]['id']}")

    def test_rescopes_the_follow_up(self):
        self.assertEqual(self.item(self.second, self.wt)["scope"], "feat/x")

    def test_headlines_the_idea(self):
        self.assertEqual(
            self.purpose(self.wt).splitlines()[:4],
            [
                f"Drafted {TODAY} from {self.first}, {self.second}. Review and edit.",
                "",
                "What this branch builds: Phone digits.",
                f"Also takes up: {self.second} Handle exportId.",
            ],
        )

    def test_quotes_only_the_follow_up_in_the_notes(self):
        notes = self.notes(self.wt)
        self.assertIn(f"### {self.second}. Handle exportId", notes)
        self.assertNotIn("faster lookups", notes)


class WhenAnItemIsGivenTwice(WithSeveralItems):
    def test_refuses_naming_the_duplicate(self):
        self.followups()
        self.assertEqual(self.refused_creating_nothing(self.first, self.second, self.first), f"{self.first} given more than once")

    def test_refuses_the_same_item_typed_two_ways(self):
        self.followups()
        self.assertEqual(self.refused_creating_nothing(self.first, typed_id(self.first)), f"{self.first} given more than once")


class WhenTwoIdeasAreSpunUp(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.first = self.idea("One")
        self.second = self.idea("Two")
        self.third = self.cleanup()
        self.create("feat/x", self.first, self.second, self.third)

    def brainstorm_titled(self, title):
        [record] = [r for r in record_files.records(self.wt) if r["title"] == title]
        return markdown_text.parse(record["path"])

    def test_makes_one_brainstorm_per_idea(self):
        self.assertEqual(sorted(r["title"] for r in record_files.records(self.wt)), ["One", "Two"])

    def test_each_brainstorm_lists_the_rest_of_the_group(self):
        _, body = self.brainstorm_titled("One")
        self.assertIn(f"Also taken up in this worktree:\n\n- {self.second} Two\n- {self.third} Remove the export flag\n\nFiled", body)
        _, body = self.brainstorm_titled("Two")
        self.assertIn(f"Also taken up in this worktree:\n\n- {self.first} One\n- {self.third} Remove the export flag\n\nFiled", body)

    def test_each_brainstorm_is_filed_from_its_own_idea(self):
        self.assertIn(f"as {self.first}.", self.brainstorm_titled("One")[1])
        self.assertIn(f"as {self.second}.", self.brainstorm_titled("Two")[1])

    def test_adopts_each_idea_by_its_own_brainstorm(self):
        for idea, title in ((self.first, "One"), (self.second, "Two")):
            self.assertEqual(self.item(idea, self.wt)["outcome"], f"adopted as {self.brainstorm_titled(title)[0]['id']}")

    def test_the_purpose_headlines_the_first_idea_and_lists_the_rest(self):
        self.assertEqual(
            self.purpose(self.wt).splitlines()[2:4],
            ["What this branch builds: One.", f"Also takes up: {self.second} Two, {self.third} Remove the export flag."],
        )

    def test_rescopes_and_quotes_only_the_owed_item(self):
        self.assertEqual(self.item(self.third, self.wt)["scope"], "feat/x")
        self.assertNotIn(f"### {self.first}", self.notes(self.wt))


class WhenSeedingFailsAfterTwoIdeasAreAdopted(WithSeveralItems):
    def test_the_printed_commands_reopen_both(self):
        self.first = self.idea("One")
        self.second = self.idea("Two")
        self.third = self.followup()
        self.refuse_writes_to(self.third)
        _, err = self.create_here("feat/x", self.first, self.second, self.third)
        self.run_undo(err)
        self.assertEqual([self.item(idea)["status"] for idea in (self.first, self.second)], ["open", "open"])


class WhenItemsAreFromTwoRepositories(WithSeveralItems):
    def test_refuses_naming_the_one_from_elsewhere(self):
        web = init_repo(self.path("web/web-main"))
        self.configure(repos=[("api", self.api.path), ("web", web.path)])
        self.first = self.followup()
        web_item = add_followup(web.path, "Web side", "--scope", "new", env=self.env)
        self.assertEqual(self.refused_creating_nothing(self.first, web_item), f"{web_item} not in the same repository's backlog as {self.first}")


class WhenOneItemOfAGroupIsClosed(WithSeveralItems):
    def test_refuses_and_changes_no_item(self):
        self.followups()
        run_ok("backlog", "set", self.api.path, self.second, "dropped", "--ref", "not needed", env=self.env)
        self.assertIn(f"{self.second} is dropped;", self.refused_creating_nothing(self.first, self.second))
        self.assertEqual(self.item(self.first)["scope"], "new")


class WhenAnOwedItemIsScopedToABranchThatStillExists(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.api.git("branch", "feat/z")
        self.first = add_followup(self.api.path, "Moved one", "--scope", "feat/z", env=self.env)

    def test_moves_it_and_reports_where_from(self):
        out = self.create("feat/x", self.first).splitlines()
        self.assertIn(f"backlog: {self.first} scoped to feat/x; moved from feat/z, which still exists", out)

    def test_moves_it_in_a_group_too(self):
        self.second = self.followup()
        out = self.create("feat/x", self.first, self.second).splitlines()
        self.assertEqual(
            [l for l in out if l.startswith("backlog:")],
            [f"backlog: {self.first} scoped to feat/x; moved from feat/z, which still exists", f"backlog: {self.second} scoped to feat/x"],
        )


class WhenSeedingFailsAfterOneBacklogChange(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.followups()
        self.refuse_writes_to(self.second)
        self.out, self.err = self.create_here("feat/x", self.first, self.second)

    def test_prints_the_backlog_command_that_reverses_the_change(self):
        self.assertIn(f"rescope {self.api.path} {self.first} new", self.undo(self.err))

    def test_prints_no_command_for_the_item_not_yet_changed(self):
        self.assertNotIn(self.second, self.undo(self.err))

    def test_the_printed_commands_let_create_run_again(self):
        self.run_undo(self.err)
        self.allow_writes_to(self.second)
        self.create("feat/x", self.first, self.second)
        self.assertEqual([self.item(i, self.wt)["scope"] for i in (self.first, self.second)], ["feat/x", "feat/x"])


class WhenSeedingAnInProgressItemFails(WithSeveralItems):
    def test_the_printed_commands_put_it_back_in_progress(self):
        self.followups()
        run_ok("backlog", "set", self.api.path, self.first, "in-progress", "--ref", "feat/y", env=self.env)
        self.refuse_writes_to(self.second)
        _, err = self.create_here("feat/x", self.first, self.second)
        self.run_undo(err)
        it = self.item(self.first)
        self.assertEqual((it["status"], it["ref"], it["scope"]), ("in-progress", "feat/y", "new"))


class WhenAnAdoptedIdeaMustBeReversed(WithSeveralItems):
    def test_the_printed_commands_reopen_it(self):
        self.first = self.idea()
        self.second = self.followup()
        self.refuse_writes_to(self.second)
        _, err = self.create_here("feat/x", self.first, self.second)
        self.run_undo(err)
        self.assertEqual(self.item(self.first)["status"], "open")
        self.allow_writes_to(self.second)
        self.create("feat/x", self.first, self.second)


class WhenFileSeedingFails(WithSeveralItems):
    def setUp(self):
        super().setUp()
        self.followups()
        self.refuse_replacing(paths.notes(self.wt))
        self.out, self.err = self.create_here("feat/x", self.first, self.second)

    def test_prints_no_backlog_command(self):
        self.assertNotIn("backlog.py", self.retry_line(self.err))

    def test_still_prints_the_worktree_and_branch_commands(self):
        self.assertIn("worktree remove", self.retry_line(self.err))

    def test_leaves_every_item_unchanged(self):
        self.assertEqual([self.item(i)["scope"] for i in (self.first, self.second)], ["new", "new"])


class ForASingleItem(WithSeveralItems):
    def test_prints_the_same_lines_as_before(self):
        self.first = self.followup()
        out = self.create("feat/x", self.first).splitlines()
        self.assertEqual(out[:3], [f"worktree: {self.wt}", "branch: feat/x", "base: main (local; even with origin/main)"])
        self.assertEqual(out[3:], [f"seeded: {self.wt}/.clerk-dev/branch-notes.md", f"backlog: {self.first} scoped to feat/x", "after-create: none"])


class StackedCase(SpinUpCase):
    def setUp(self):
        super().setUp()
        self.wt = self.path("api/feat/x")

    def base_worktree(self, branch="feat/a", directory=None):
        path = self.path(f"api/{directory or branch}")
        self.api.git("worktree", "add", "-q", "-b", branch, path)
        git(path, "commit", "-q", "--allow-empty", "-m", "base work")
        return path

    def push(self, branch="feat/a"):
        self.api.git("push", "-q", "origin", branch)
        self.api.git("fetch", "-q", "origin")

    def only_on_origin(self, branch="feat/a"):
        self.api.git("branch", branch)
        self.push(branch)
        self.api.git("branch", "-q", "-D", branch)

    def stacked(self, *items, base="feat/a", wt=None):
        return run_ok("spin-up", "create", wt or self.api.path, "feat/x", *item_args(items), "--base", base, env=self.env)

    def has_workspace(self, wt):
        return os.path.exists(paths.workspace(wt))


class TheStackOptions(StackedCase):
    def test_refuses_base_and_stack_together(self):
        code, out = self.attempt("where", self.api.path, "feat/x", "--base", "feat/a", "--stack")
        self.assertEqual(code, 2)
        self.assertIn("not allowed with argument", out)

    def test_stack_bases_on_the_branch_checked_out_in_the_worktree(self):
        feature = self.base_worktree()
        self.assertEqual(self.where("feat/x", "--stack", wt=feature)["base"], "feat/a (local; not on origin)")

    def test_stack_refuses_a_worktree_on_no_branch(self):
        feature = self.base_worktree()
        git(feature, "checkout", "-q", "--detach")
        self.assertEqual(self.refused("where", feature, "feat/x", "--stack"), f"{feature} is on no branch, so --stack has no branch to stack on")

    def test_stack_refuses_a_target_in_another_repository_creating_nothing(self):
        web = self.registered_repo("web/web-main", "web")
        before = self.worktrees()
        self.assertEqual(
            self.refused("create", web.path, "feat/x", "--item", self.idea(), "--stack"),
            "--stack stacks on main, a branch of web, but the worktree goes in api; give --base with a branch of api",
        )
        self.assertEqual(self.worktrees(), before)


class TheStackedStartPoint(StackedCase):
    def test_is_the_local_base_branch(self):
        feature = self.base_worktree()
        self.stacked(self.followup())
        self.assertEqual(git(self.wt, "rev-parse", "HEAD"), git(feature, "rev-parse", "HEAD"))

    def test_is_the_origin_branch_when_there_is_no_local_one(self):
        self.only_on_origin()
        self.assertEqual(self.where("feat/x", "--base", "feat/a")["base"], "origin/feat/a (no local feat/a)")

    def test_counts_local_commits_ahead_of_the_origin_branch(self):
        feature = self.base_worktree()
        self.push()
        git(feature, "commit", "-q", "--allow-empty", "-m", "local only")
        self.assertEqual(self.where("feat/x", "--base", "feat/a")["base"], "feat/a (local; 1 ahead of and 0 behind origin/feat/a)")

    def test_refuses_a_branch_that_exists_nowhere_creating_nothing(self):
        before = self.worktrees()
        self.assertEqual(
            self.refused("create", self.api.path, "feat/x", "--item", self.followup(), "--base", "feat/nope"),
            "branch feat/nope exists neither locally nor on origin in api; give a branch that does",
        )
        self.assertEqual(self.worktrees(), before)

    def test_gives_the_new_branch_no_upstream(self):
        self.only_on_origin()
        self.stacked(self.followup())
        self.assertEqual(subprocess.run(["git", "-C", self.wt, "config", "--get", "branch.feat/x.merge"], capture_output=True).returncode, 1)


class WhenTheBaseIsTheMainBranch(StackedCase):
    def test_where_prints_what_it_prints_without_the_option(self):
        self.assertEqual(self.where("feat/x", "--base", "main"), self.where("feat/x"))

    def test_create_seeds_no_base_line_and_no_workspace_file(self):
        self.stacked(self.followup(), base="main")
        self.assertNotIn("Base:", self.notes(self.wt))
        self.assertFalse(self.has_workspace(self.wt))


class WhenTheBaseIsGivenAsAnOriginRef(StackedCase):
    def test_where_names_the_bare_branch(self):
        self.only_on_origin()
        self.assertEqual(self.where("feat/x", "--base", "origin/feat/a")["base"], "origin/feat/a (no local feat/a)")

    def test_create_seeds_the_bare_branch_in_the_base_line(self):
        self.base_worktree()
        self.stacked(self.followup(), base="origin/feat/a")
        self.assertIn("Base: feat/a\n", self.notes(self.wt))

    def test_the_main_branch_takes_the_main_path(self):
        self.assertEqual(self.where("feat/x", "--base", "origin/main"), self.where("feat/x"))

    def test_refuses_a_name_that_names_no_branch(self):
        for name in ("origin/", "origin/HEAD", "HEAD"):
            with self.subTest(name=name):
                self.assertEqual(self.attempt("where", self.api.path, "feat/x", "--base", name), (1, f"{name} names no branch; give the branch by its name"))


class AStackedPlan(StackedCase):
    def test_names_the_base_worktree_as_the_hub_after_the_base(self):
        feature = self.base_worktree()
        lines = run_ok("spin-up", "where", self.api.path, "feat/x", "--base", "feat/a", env=self.env).splitlines()
        self.assertEqual(lines[1:3], ["base: feat/a (local; not on origin)", f"hub: {feature}"])

    def test_says_there_is_no_hub_when_no_worktree_has_the_base_checked_out(self):
        self.api.git("branch", "feat/a")
        self.assertEqual(self.where("feat/x", "--base", "feat/a")["hub"], "none (no worktree has feat/a checked out; the new worktree keeps its own records)")

    def test_says_there_is_no_hub_when_the_base_worktree_directory_is_gone(self):
        shutil.rmtree(self.base_worktree())
        self.assertEqual(self.where("feat/x", "--base", "feat/a")["hub"], "none (no worktree has feat/a checked out; the new worktree keeps its own records)")

    def test_a_plan_that_is_not_stacked_prints_no_hub_line(self):
        self.assertNotIn("hub", self.where("feat/x"))

    def test_refuses_a_hub_that_does_not_exist_creating_nothing(self):
        feature = self.base_worktree()
        write_file(paths.workspace(feature), f"Hub: {self.path('gone')}\n")
        before = self.worktrees()
        self.assertIn("does not exist", self.refused("create", self.api.path, "feat/x", "--item", self.followup(), "--base", "feat/a"))
        self.assertEqual(self.worktrees(), before)

    def test_refuses_a_hub_whose_path_has_whitespace(self):
        feature = self.base_worktree(directory="feat/a b")
        self.assertEqual(
            self.refused("where", self.api.path, "feat/x", "--base", "feat/a"),
            f"the hub {feature} has whitespace in its path, which the Hub line of a workspace file cannot hold",
        )


class WhenAFollowUpIsStackedOnAWorktree(StackedCase):
    def setUp(self):
        super().setUp()
        self.feature = self.base_worktree()
        self.item_id = self.followup()
        self.out = self.stacked(self.item_id).splitlines()

    def test_seeds_the_base_line_under_the_role(self):
        self.assertTrue(self.notes(self.wt).startswith("# Branch notes\n\nRole: author\nBase: feat/a\n\n## Purpose\n"))

    def test_writes_a_workspace_file_naming_the_hub_and_this_worktree(self):
        with open(paths.workspace(self.wt), encoding="utf-8") as f:
            self.assertEqual(
                f.read(),
                f"# Review workspace: feat/x\n\nSet up {TODAY} by spin-up, stacked on feat/a. Edit freely.\n\nHub: {self.feature}\n\n"
                + "\n".join(markdown_text.table(("Repo", "Worktree", "Main"), [("api", self.wt, "")]))
                + "\n",
            )

    def test_the_new_worktree_files_its_records_in_the_hub(self):
        self.assertEqual(record_files.hub(self.wt), self.feature)

    def test_the_hub_counts_the_new_worktree_among_its_builders(self):
        with mock.patch.dict(os.environ, self.env):
            self.assertIn(self.wt, [path for _, _, path in ledgers.builders(self.feature, record_files.workspace_rows(self.feature))])

    def test_prints_the_hub_then_seeds_the_files_before_the_backlog(self):
        self.assertEqual(
            self.out[2:7],
            [
                "base: feat/a (local; not on origin)",
                f"hub: {self.feature}",
                f"seeded: {paths.notes(self.wt)}",
                f"seeded: {paths.workspace(self.wt)}",
                f"backlog: {self.item_id} scoped to feat/x",
            ],
        )

    def test_quotes_the_item_as_today(self):
        self.assertIn("## From the item (quoted, not Purpose)\n\n> Contract: changed: GET /x: now requires exportId", self.notes(self.wt))


class WhenNoWorktreeHasTheBaseCheckedOut(StackedCase):
    def setUp(self):
        super().setUp()
        self.api.git("branch", "feat/a")
        self.other = self.path("api/feat/other")
        self.api.git("worktree", "add", "-q", "-b", "feat/other", self.other)
        self.stacked(self.idea(), wt=self.other)

    def test_seeds_the_base_line(self):
        self.assertIn("Base: feat/a\n", self.notes(self.wt))

    def test_writes_no_workspace_file(self):
        self.assertFalse(self.has_workspace(self.wt))

    def test_keeps_its_own_records_rather_than_those_of_the_worktree_it_ran_from(self):
        self.assertEqual(len(record_files.records(self.wt)), 1)


class WhenAnIdeaIsStackedOnAWorktree(StackedCase):
    def setUp(self):
        super().setUp()
        self.feature = self.base_worktree()
        self.item_id = self.idea()

    def test_writes_the_brainstorm_in_the_hub(self):
        self.stacked(self.item_id)
        self.assertEqual(self.brainstorm(self.feature)[0]["from"], self.item_id)

    def test_starts_the_hubs_feature_named_after_the_idea(self):
        self.stacked(self.item_id)
        self.assertEqual(record_files.feature_name(self.feature), "Phone digits")

    def test_keeps_a_feature_the_hub_already_has(self):
        run_ok("records", "start", self.feature, "Arrival table", "--summary", "Tables.", env=self.env)
        out = self.stacked(self.item_id)
        self.assertEqual((record_files.feature_name(self.feature), record_files.feature_summary(self.feature)), ("Arrival table", "Tables."))
        self.assertNotIn("feature.md", out)


class WhenSeedingAStackedIdeaFails(StackedCase):
    def test_a_rerun_after_the_printed_commands_leaves_one_brainstorm_adopted(self):
        feature = self.base_worktree()
        idea, followup = self.idea(), self.followup()
        self.refuse_writes_to(followup)
        _, _, err = run_in_process("spin-up", "create", self.api.path, "feat/x", *item_args([idea, followup]), "--base", "feat/a", env=self.env)
        self.run_undo(err.splitlines())
        self.allow_writes_to(followup)
        self.stacked(idea, followup)
        [record] = record_files.records(feature)
        self.assertEqual(self.item(idea, self.wt)["outcome"], f"adopted as {record['id']}")


class WhenStackedOnAStackedWorktree(StackedCase):
    def test_gets_the_hub_its_base_worktree_resolves_to(self):
        feature = self.base_worktree()
        self.stacked(self.followup())
        self.assertEqual(self.where("feat/y", "--base", "feat/x")["hub"], feature)


class ThePluginText(unittest.TestCase):
    def test_names_no_users_own_worktree_tooling(self):
        named = []
        for path in plugin_text_files():
            with open(path, encoding="utf-8") as f:
                named += [f"{path}:{n}" for n, line in enumerate(f, 1) if USER_WORKTREE_TOOLING.search(line)]
        self.assertEqual(named, [])


if __name__ == "__main__":
    unittest.main()
