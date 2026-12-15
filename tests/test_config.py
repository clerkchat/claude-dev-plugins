import os
import sys
import unittest

from helpers import SCRIPTS, TempCase, git, init_repo, run_ok, run_script, write_config, write_file

sys.path.insert(0, SCRIPTS)
import config

SAMPLE = """# clerk-dev

## Search roots

- ~/code/work
- {root}/elsewhere
a line that is not a root

## Repositories

| Name | Main checkout | Main branch |
| ---- | ------------- | ----------- |
| api  | {api}         | master      |
| web  | {web}         |             |

## Worktrees

Pattern: <repo parent>/<branch>
After create: make setup
"""


class ConfigFileCase(TempCase):
    def setUp(self):
        super().setUp()
        self.api = init_repo(self.path("api/api-main"), with_origin=False)
        self.web = self.path("web/web-main")
        self.file = self.config_file
        write_file(self.file, SAMPLE.format(root=self.tmp, api=self.api.path, web="~/web/web-main"))
        self.cfg = config.load(self.file)

    def env(self, path):
        return {**os.environ, config.ENV: path}


class LoadTests(ConfigFileCase):
    def test_search_roots_are_expanded(self):
        self.assertEqual(self.cfg.search_roots, [os.path.expanduser("~/code/work"), self.path("elsewhere")])

    def test_repositories_are_read_from_the_table(self):
        self.assertEqual(self.cfg.repos[0], config.Repo("api", self.api.path, "master"))

    def test_a_checkout_is_expanded_and_a_missing_main_is_empty(self):
        self.assertEqual(self.cfg.repos[1], config.Repo("web", os.path.expanduser("~/web/web-main"), ""))

    def test_a_name_may_hold_letters_digits_and_underscore_dot_dash(self):
        write_config(self.file, [("Web_app.v2-prs", "/w", "main")])
        self.assertEqual(config.load(self.file).repos[0].name, "Web_app.v2-prs")

    def test_the_worktree_lines_are_raw(self):
        self.assertEqual(self.cfg.pattern, "<repo parent>/<branch>")
        self.assertEqual(self.cfg.after_create, "make setup")


class MissingPartsTests(ConfigFileCase):
    def test_a_missing_file_is_an_empty_config(self):
        self.assertEqual(config.load(self.path("absent.md")), config.Config([], [], "", ""))

    def test_a_missing_section_is_empty(self):
        write_file(self.file, "# clerk-dev\n\n## Repositories\n\n| Name | Main checkout | Main branch |\n| - | - | - |\n| api | /a | main |\n")
        cfg = config.load(self.file)
        self.assertEqual((cfg.search_roots, cfg.pattern, cfg.after_create), ([], "", ""))
        self.assertEqual([r.name for r in cfg.repos], ["api"])


class NameRefusalTests(ConfigFileCase):
    def refusal(self, *repos):
        write_config(self.file, repos)
        with self.assertRaises(SystemExit) as raised:
            config.load(self.file)
        return raised.exception.code

    def test_a_blank_name_is_refused(self):
        self.assertEqual(self.refusal(("", "/x", "main")), f"the row for /x in {self.file} has no Name; give it one")

    def test_a_name_with_a_colon_is_refused(self):
        self.assertEqual(
            self.refusal(("web:app", "/x", "main")),
            f'Name "web:app" of the row for /x in {self.file} may use only ASCII letters, digits, _, . and -; fix the Name',
        )

    def test_a_name_with_a_space_is_refused(self):
        self.assertIn('Name "web app"', self.refusal(("web app", "/x", "main")))

    def test_a_name_on_two_rows_is_refused(self):
        self.assertEqual(
            self.refusal(("api", "/a", "main"), ("api", "/b", "main")),
            f"Name api is on more than one row (/a, /b) in {self.file}; give each repository its own name",
        )

    def test_the_raw_read_keeps_the_row_for_setup_to_note(self):
        write_config(self.file, [("", "/x", "main")])
        self.assertEqual(config.read_raw(self.file).repos, [config.Repo("", "/x", "main")])

    def test_a_table_without_a_name_column_is_refused_as_a_row_with_no_name(self):
        write_file(self.file, "# clerk-dev\n\n## Repositories\n\n| Repo | Main checkout | Main branch |\n| - | - | - |\n| api | /x | main |\n")
        with self.assertRaises(SystemExit) as raised:
            config.load(self.file)
        self.assertEqual(raised.exception.code, f"the row for /x in {self.file} has no Name; give it one")

    def test_show_refuses_in_one_line(self):
        write_config(self.file, [("web:app", "/x", "main")])
        self.assertEqual(
            run_script("config", "show"), (1, f'Name "web:app" of the row for /x in {self.file} may use only ASCII letters, digits, _, . and -; fix the Name')
        )


class LookupTests(ConfigFileCase):
    def test_by_name(self):
        self.assertEqual(config.by_name(self.cfg, "web").checkout, os.path.expanduser("~/web/web-main"))

    def test_by_name_misses(self):
        self.assertIsNone(config.by_name(self.cfg, "worker"))

    def test_by_common_dir_finds_the_main_checkouts_row_from_a_worktree(self):
        wt = self.path("api/feat")
        git(self.api.path, "worktree", "add", "-q", wt, "-b", "feat")
        common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        self.assertEqual(config.by_common_dir(self.cfg, common).name, "api")

    def test_by_common_dir_misses_an_unregistered_repository(self):
        other = init_repo(self.path("other"), with_origin=False)
        self.assertIsNone(config.by_common_dir(self.cfg, os.path.join(other.path, ".git")))

    def test_a_checkout_that_does_not_exist_never_matches(self):
        cwd_common = os.path.realpath(os.getcwd())
        self.assertIsNone(config.by_common_dir(self.cfg, cwd_common))


class RepoOfTests(ConfigFileCase):
    def stop(self, worktree):
        with self.assertRaises(SystemExit) as raised:
            config.repo_of(worktree)
        return raised.exception.code

    def test_the_main_checkout_is_named_by_its_row(self):
        self.assertEqual(config.repo_of(self.api.path), config.Repo("api", self.api.path, "master"))

    def test_a_worktree_is_named_by_its_main_checkouts_row(self):
        wt = self.path("api/feat")
        git(self.api.path, "worktree", "add", "-q", wt, "-b", "feat")
        self.assertEqual(config.repo_of(wt).name, "api")

    def test_without_a_config_file_it_exits_naming_the_path_and_the_setup_skill(self):
        os.environ[config.ENV] = self.path("absent.md")
        self.assertEqual(self.stop(self.api.path), f"No clerk-dev config at {self.path('absent.md')}; run the clerk-dev:setup skill to create it")

    def test_without_a_row_it_exits_naming_the_worktree_the_path_and_the_setup_skill(self):
        other = init_repo(self.path("other"), with_origin=False)
        self.assertEqual(
            self.stop(other.path), f"{other.path} has no row in the clerk-dev config at {self.file}; run the clerk-dev:setup skill to add its repository"
        )

    def test_outside_git_it_exits_saying_so(self):
        plain = self.path("plain")
        os.makedirs(plain)
        self.assertEqual(self.stop(plain), f"{plain} is not in a git repository")

    def test_a_path_that_does_not_exist_is_reported_as_missing(self):
        self.assertEqual(self.stop(self.path("nowhere")), f"{self.path('nowhere')} does not exist")


class TwoClonesOfOneRemoteTests(TempCase):
    def setUp(self):
        super().setUp()
        self.clones = {name: self.clone(name) for name in ("web-app", "web-app-prs")}
        self.configure(self.clones.items())

    def clone(self, name):
        repo = init_repo(self.path(f"{name}/main"), with_origin=False)
        repo.git("remote", "add", "origin", "git@example.com:org/web-app.git")
        return repo.path

    def worktree_of(self, name):
        wt = self.path(f"{name}/feat")
        git(self.clones[name], "worktree", "add", "-q", wt, "-b", "feat")
        return wt

    def test_each_clones_worktree_is_named_by_its_own_row(self):
        self.assertEqual([config.repo_of(self.worktree_of(name)).name for name in self.clones], ["web-app", "web-app-prs"])

    def test_the_name_command_prints_each_clones_own_row(self):
        self.assertEqual([run_ok("config", "name", self.worktree_of(name)) for name in self.clones], ["web-app", "web-app-prs"])


class RepoOrProblemTests(ConfigFileCase):
    def test_returns_the_row_and_no_problem(self):
        self.assertEqual(config.repo_or_problem(self.api.path), (config.Repo("api", self.api.path, "master"), ""))

    def test_returns_the_line_instead_of_exiting_without_a_config_file(self):
        os.environ[config.ENV] = self.path("absent.md")
        self.assertEqual(config.repo_or_problem(self.api.path), (None, config.MISSING.format(self.path("absent.md"))))

    def test_returns_the_line_instead_of_exiting_without_a_row(self):
        other = init_repo(self.path("other"), with_origin=False)
        self.assertEqual(config.repo_or_problem(other.path), (None, config.UNLISTED.format(worktree=other.path, config=self.file)))

    def test_returns_a_one_line_problem_for_a_path_that_does_not_exist(self):
        gone = self.path("gone")
        self.assertEqual(config.repo_or_problem(gone), (None, config.DOES_NOT_EXIST.format(gone)))

    def test_returns_a_problem_naming_both_rows_when_two_checkouts_share_a_repository(self):
        wt = self.path("api/feat")
        git(self.api.path, "worktree", "add", "-q", wt, "-b", "feat")
        write_config(self.file, [("api", self.api.path, "master"), ("api-feat", wt, "master")])
        problem = config.SHARED_CHECKOUT.format(first="api", first_checkout=self.api.path, second="api-feat", second_checkout=wt, config=self.file)
        self.assertEqual(config.repo_or_problem(wt), (None, problem))
        self.assertNotIn("\n", problem)


class RegisteredOrExitTests(ConfigFileCase):
    def test_returns_the_row(self):
        self.assertEqual(config.registered_or_exit("api").name, "api")

    def test_exits_when_the_repository_has_no_row(self):
        with self.assertRaises(SystemExit) as raised:
            config.registered_or_exit("worker")
        self.assertEqual(raised.exception.code, f"repository worker is not in {self.file}")

    def test_names_where_else_it_looked(self):
        with self.assertRaises(SystemExit) as raised:
            config.registered_or_exit("worker", "the manifest or the config")
        self.assertEqual(raised.exception.code, "repository worker is not in the manifest or the config")

    def test_exits_when_the_main_checkout_is_not_a_git_checkout(self):
        with self.assertRaises(SystemExit) as raised:
            config.registered_or_exit("web")
        self.assertEqual(raised.exception.code, f"{os.path.expanduser('~/web/web-main')}, the main checkout of web in {self.file}, is not a git checkout")

    def test_exits_when_there_is_no_config_file(self):
        os.environ[config.ENV] = self.path("absent.md")
        with self.assertRaises(SystemExit) as raised:
            config.registered_or_exit("api")
        self.assertEqual(raised.exception.code, config.MISSING.format(self.path("absent.md")))


class RequiredTests(ConfigFileCase):
    def test_returns_the_loaded_config(self):
        self.assertEqual(config.required(), self.cfg)

    def test_exits_when_there_is_no_config_file(self):
        os.environ[config.ENV] = self.path("absent.md")
        with self.assertRaises(SystemExit) as raised:
            config.required()
        self.assertEqual(raised.exception.code, config.MISSING.format(self.path("absent.md")))


class RenderTests(ConfigFileCase):
    def setUp(self):
        super().setUp()
        self.raw = config.read_raw(self.file)
        self.text = config.render(self.raw, "Proposed today. Edit freely.")

    def test_what_is_rendered_parses_back_unchanged(self):
        self.assertEqual(config.parse(self.text), self.raw)

    def test_paths_are_written_as_given(self):
        self.assertIn("- ~/code/work", self.text.splitlines())

    def test_it_has_every_section(self):
        self.assertEqual(config.missing_sections(self.text), [])

    def test_an_empty_after_create_line_is_kept(self):
        self.assertIn("After create:", config.render(self.raw._replace(after_create=""), "").splitlines())


class CommandTests(ConfigFileCase):
    def test_path_is_the_environment_variable(self):
        self.assertEqual(run_ok("config", "path"), self.file)

    def test_path_defaults_under_the_claude_directory(self):
        env = {k: v for k, v in os.environ.items() if k != config.ENV}
        self.assertEqual(run_ok("config", "path", env=env), os.path.expanduser("~/.claude/clerk-dev/local.md"))

    def test_show_prints_one_line_per_part(self):
        lines = run_ok("config", "show").splitlines()
        self.assertEqual(
            lines,
            [
                f"search root: {os.path.expanduser('~/code/work')}",
                f"search root: {self.path('elsewhere')}",
                f"repository: api {self.api.path} (main branch master)",
                f"repository: web {os.path.expanduser('~/web/web-main')}",
                "pattern: <repo parent>/<branch>",
                "after create: make setup",
            ],
        )

    def test_name_prints_the_worktrees_name(self):
        self.assertEqual(run_ok("config", "name", self.api.path), "api")

    def test_main_prints_the_worktrees_main_checkout(self):
        wt = self.path("api/feat")
        git(self.api.path, "worktree", "add", "-q", wt, "-b", "feat")
        self.assertEqual(run_ok("config", "main", wt), self.api.path)

    def test_main_of_an_unregistered_worktree_fails_like_name(self):
        other = init_repo(self.path("other"), with_origin=False)
        self.assertEqual(run_script("config", "main", other.path), (1, config.UNLISTED.format(worktree=other.path, config=self.file)))

    def test_name_of_an_unregistered_worktree_fails_in_one_line(self):
        other = init_repo(self.path("other"), with_origin=False)
        self.assertEqual(run_script("config", "name", other.path), (1, config.UNLISTED.format(worktree=other.path, config=self.file)))

    def test_name_outside_git_fails_in_one_line(self):
        self.assertEqual(run_script("config", "name", self.tmp), (1, f"{self.tmp} is not in a git repository"))

    def test_name_without_a_config_file_fails_naming_the_setup_skill(self):
        os.environ[config.ENV] = self.path("absent.md")
        self.assertEqual(run_script("config", "name", self.api.path), (1, config.MISSING.format(self.path("absent.md"))))

    def test_name_of_a_path_that_does_not_exist_fails_in_one_line(self):
        gone = self.path("gone")
        self.assertEqual(run_script("config", "name", gone), (1, config.DOES_NOT_EXIST.format(gone)))

    def test_show_of_a_missing_file_prints_nothing_and_succeeds(self):
        code, out = run_script("config", "show", env=self.env(self.path("absent.md")))
        self.assertEqual((code, out), (0, ""))


if __name__ == "__main__":
    unittest.main()
