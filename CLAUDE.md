# claude-dev-plugins

## Versioning

Every merge into `main` bumps the plugin version. Before merging a branch, run
`scripts/bump-version.py <patch|minor|major>` on it and commit the result:
patch for fixes, minor for new behavior, major for a change that breaks run
directories, record formats, or what a skill expects from another. The
checked-in `.githooks/pre-merge-commit` hook refuses a merge on `main` that
does not raise the version, and `.githooks/pre-commit` does the same when a
conflicted merge is finished with `git commit`; enable them once per clone with
`git config core.hooksPath .githooks`.

## The live plugin

The main checkout is the installed plugin. Build features in worktrees; nothing
is live until it is merged into `main`.
`python3 plugins/clerk-dev/scripts/config.py main .` prints the main checkout's
path from the per-user config; read it there rather than guess it from the
directory layout, since the checkout's directory name is not `main`.

## Tests

The full suite takes over ten minutes, so run it less often than the tests a
change touches. While building and before each commit, run the affected modules
with `scripts/affected-tests.py --run`, which runs the test modules that cover
the changes since the merge base with `main` (the command works unchanged in
fish and zsh because it needs no shell substitution). Pass a revision to narrow
it: `scripts/affected-tests.py --run HEAD` covers only what is uncommitted.
Without `--run` it prints the module names, or `FULL` when a change cannot be
mapped (`tests/helpers.py`, `plugin.json`, `ruff.toml`, a new kind of file),
and `--run` then runs the whole suite itself.

A run through `--run` records which plugin scripts each test module executed
in-process, in a map in the worktree's git directory, and later runs map a
script change to the modules that executed it or name it in their own text. A
module the map has no entry for falls back to the scripts its imports reach.

Run the full suite with `scripts/affected-tests.py --run --all` from the
repository root when a milestone's draft is whole and before a merge, because
it records every module and so keeps the map whole. The
scripts and tests use the Python standard library only. A single module needs
`PYTHONPATH=tests`, for example
`PYTHONPATH=tests python3 -m unittest tests.test_post_review -q`. Tests never
write to the repository's own files; copy what they change into a temporary
directory.

## Lint and format

Ruff runs through `uvx`, so it is a development tool and never a dependency of
the installed plugin. Run `uvx ruff check .` and `uvx ruff format .` from the
repository root; `ruff.toml` selects only the pyflakes rules, syntax errors,
and the import placement rule, since layout is the formatter's job. The
`.githooks/pre-commit` hook runs both checks on the staged Python files and
skips them with a warning when `uvx` is not installed.
`.git-blame-ignore-revs` lists commits that only changed layout; run
`git config blame.ignoreRevsFile .git-blame-ignore-revs` once per clone so
`git blame` skips them.

## Code style

The scripts are Python using the standard library only, so the installed
plugin needs nothing beyond `python3`.

- Name variables and parameters for what they hold, in the domain's words
  (`worktree`, `record`, `finding`, `run_dir`, `match`), and use the same name
  for the same concept in every script. Single letters are kept only where they
  are conventional: `i` and `j` as indices, `e` for a caught exception, `f` for
  a file handle in a short `with` block, `_` for a discarded value, and `k`
  and `v` in a one-line dict comprehension.
- A module that other scripts import by attribute (`run_files`, `records`)
  keeps its public names stable, because tests and other scripts reach them by
  name. That includes the short module aliases they reach (`rf`, `mf`, `pc`).
- Every import sits at the top of its file, and a hyphenated script is loaded
  there with `load_script`, so a missing dependency fails when the module
  loads rather than on one untested path. Ruff's `PLC0415` enforces it for
  `import` statements but not for `load_script` calls. A cycle of top-level
  imports loads without error and a `load_script` call inside a function hides
  one, so `tests/test_import_cycles.py` detects a cycle of the scripts'
  imports, imports inside functions, and `load_script` calls. Tests that patch
  a module attribute still work because callers read the name off the module
  at call time (`post.rf`, `post.pc`).
- Write a comment only for a non-obvious why, a constraint, or a gotcha. Names
  and small functions carry the rest, and the reason for a change goes in its
  commit message.

## Skills and scripts

Skills, agents, and lens files are prompts: change a skill's behavior by
editing its text. File formats under a run or `.clerk-dev/` are read and
written only through `plugins/clerk-dev/scripts/`, which are their single
source.
