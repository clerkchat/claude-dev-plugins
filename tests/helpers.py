import collections
import contextlib
import datetime
import glob
import io
import os
import re
import runpy
import shutil
import subprocess
import tempfile
import sys
import traceback
import unittest
import warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugins", "clerk-dev")
SCRIPTS = os.path.join(PLUGIN, "scripts")

sys.path.insert(0, SCRIPTS)
import build
import config
import gh_api
import gitutil
import ids
import paths
import record_files
import records
import run_files


GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}


def referring_files():
    return [
        *glob.glob(os.path.join(PLUGIN, "skills", "**", "*.md"), recursive=True),
        *glob.glob(os.path.join(PLUGIN, "agents", "*.md")),
        os.path.join(ROOT, "README.md"),
    ]


def plugin_text_files():
    return [*referring_files(), *glob.glob(os.path.join(SCRIPTS, "*.py"))]


FEATURE_MD = "# Feature: test\n\n## Summary\n\nA test feature.\n"


def run_python(*args, env=None, cwd=None, input=None):
    done = subprocess.run(["python3", *map(str, args)], capture_output=True, text=True, env=env, cwd=cwd, input=input)
    return done.returncode, done.stdout, done.stderr


def script_path(name):
    return os.path.join(SCRIPTS, name + ".py")


def run_in_subprocess(name, *args, env=None, input=None):
    return run_python(script_path(name), *args, env=env, input=input)


WARNINGS_A_FRESH_INTERPRETER_HIDES = (ResourceWarning, DeprecationWarning, PendingDeprecationWarning, ImportWarning)


def run_in_process(name, *args, env=None):
    return run_path_in_process(script_path(name), *args, env=env)


def run_path_in_process(path, *args, env=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        mock.patch.dict(os.environ, env or {}, clear=env is not None),
        # argparse wraps to the terminal's width; a subprocess's pipe has none, so it wraps at 80.
        mock.patch.dict(os.environ, {"COLUMNS": "80"}),
        mock.patch.object(sys, "argv", [path, *map(str, args)]),
        mock.patch.object(sys, "path", list(sys.path)),
        mock.patch.object(sys, "stdin", io.StringIO()),
        contextlib.redirect_stdout(stdout),
        contextlib.redirect_stderr(stderr),
        warnings.catch_warnings(),
    ):
        for category in WARNINGS_A_FRESH_INTERPRETER_HIDES:
            warnings.simplefilter("ignore", category)
        code = run_as_main(path)
    return code, stdout.getvalue(), stderr.getvalue()


def run_as_main(path):
    gitutil.forget()
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        print(e.code, file=sys.stderr)
        return 1
    except Exception:
        traceback.print_exc()
        return 1
    return 0


def run_script(name, *args, env=None):
    code, stdout, stderr = run_in_process(name, *args, env=env)
    return code, (stdout + stderr).rstrip("\n")


def run_ok(name, *args, env=None):
    code, out = run_script(name, *args, env=env)
    if code != 0:
        raise AssertionError(f"{name} {args} failed: {out}")
    return out


def add_backlog_item(wt, kind, title, *extra, env=None):
    return run_ok("backlog", "add", wt, title, "--kind", kind, *extra, env=env)


def add_idea(wt, title, *extra, env=None):
    return add_backlog_item(wt, "idea", title, *extra, env=env)


def add_cleanup(wt, title, *extra, env=None):
    return add_backlog_item(wt, "cleanup", title, "--removes", "EXPORT_V2_FLAG", *extra, env=env)


def add_followup(wt, title, *extra, env=None):
    return add_backlog_item(wt, "followup", title, "--origin", "web 7c1e2ab", *extra, env=env)


def drop_backlog_title(wt, iid, env=None):
    path = run_ok("backlog", "path", wt, iid, env=env)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    write_file(path, re.sub(r"^title: .*\n", "", text, count=1, flags=re.M))


def write_config(path, repos=(), pattern="", after_create=""):
    cfg = config.Config([], [config.Repo(*repo) for repo in repos], pattern, after_create)
    write_file(path, config.render(cfg, ""))


def git(path, *args):
    done = subprocess.run(
        ["git", "-C", str(path), *map(str, args)],
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )
    gitutil.forget()
    if done.returncode != 0:
        raise AssertionError(f"git {args} failed: {done.stderr}")
    return done.stdout.strip()


def clone(source, dest, *args):
    subprocess.run(["git", "clone", "-q", *args, str(source), str(dest)], check=True, env=GIT_ENV)
    return Repo(dest)


def write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def branch_notes(role=None, purpose="Builds X.", base=None):
    """Branch notes text with the given Role line, Base line, and Purpose body; None leaves that part out."""
    role_part = f"\nRole: {role}\n" if role else ""
    if base:
        role_part = (role_part or "\n") + f"Base: {base}\n"
    purpose_part = f"\n## Purpose\n{purpose}\n" if purpose else ""
    return f"# Branch notes\n{role_part}{purpose_part}"


def skill_text(name):
    with open(os.path.join(PLUGIN, "skills", name, "SKILL.md"), encoding="utf-8") as f:
        return f.read()


def skill_words(name):
    return " ".join(skill_text(name).split())


def orphan_idea(repo):
    repo.git("branch", "-q", "spike/gone")
    orphan = add_idea(repo.path, "Will be orphaned", "--scope", "spike/gone")
    repo.git("branch", "-q", "-D", "spike/gone")
    return orphan


def write_finding_rows(run, rows):
    """Writes numbers.tsv from rows of (finding id, merged id, section), in the order given."""
    run_files.write_number_rows(run, {finding: {"merged_id": str(mid), "section": section} for finding, mid, section in rows})


def workspace_md(rows, hub=None):
    table = "".join(f"| {name} | {path} |\n" for name, path in rows)
    return (f"Hub: {hub}\n\n" if hub else "") + f"| Repo | Worktree |\n| --- | --- |\n{table}"


def write_workspace(worktree, rows, hub=None):
    write_file(paths.workspace(worktree), workspace_md(rows, hub))


def exit_message(call, *arguments, **keywords):
    try:
        call(*arguments, **keywords)
    except SystemExit as refused:
        return refused.code
    raise AssertionError(f"{call.__name__}{arguments} did not exit")


CONFIRMED_VERDICT = "verdict: confirmed | confidence: 90 | severity: major"
FIXTURE_REPO, FIXTURE_BRANCH = "api", "feat/x"
FIXTURE_DAY = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)


def id_number(number):
    """A fixture's id number: a handwritten one as given, or a count padded to the length of one."""
    return number if isinstance(number, str) else f"{number:07d}"


def created(at):
    """The created time of the fixture made `at` seconds into the fixture day, so fixtures order by `at`."""
    return ids.created(FIXTURE_DAY + datetime.timedelta(seconds=at))


def finding_id(number):
    return ids.worktree_id(FIXTURE_REPO, FIXTURE_BRANCH, ids.F, id_number(number))


def record_id(record_type, number):
    return ids.feature_id(FIXTURE_BRANCH, ids.KIND_OF_TYPE[record_type], id_number(number))


def ledger_id(kind, number):
    return ids.worktree_id(FIXTURE_REPO, FIXTURE_BRANCH, kind, id_number(number))


def build_id(number):
    return ledger_id(ids.BUILD, number)


def milestone_id(number):
    return ledger_id(ids.MILE, number)


def pass_id(number):
    return ledger_id(ids.PASS, number)


def deferred_id(number):
    return ledger_id(ids.DEFER, number)


def backlog_id(number, repo=FIXTURE_REPO):
    return ids.repository_id(repo, ids.BL, id_number(number))


def backlog_file(item_id):
    return f"{ids.local(item_id)}.md"


def backlog_path(worktree, item_id):
    return os.path.join(paths.repo_dir(worktree), "backlog", backlog_file(item_id))


def write_backlog_item(worktree, number, repo=FIXTURE_REPO, at=0, kind="idea", status="open", scope="new", title="An item", extra=""):
    """Write an item made `at` into the store of worktree's repository, named `repo`; extra holds more header lines."""
    item_id = backlog_id(number, repo)
    write_file(
        backlog_path(worktree, item_id),
        f"---\n{header(item_id, created(at))}kind: {kind}\ntitle: {title}\nstatus: {status}\nscope: {scope}\n{extra}---\n\n# {item_id}. {title}\n",
    )
    return item_id


def check_file(check):
    return ids.check_file(ids.local(check))


def survey_id(number):
    return ids.feature_id(FIXTURE_BRANCH, ids.SURVEY, id_number(number))


def check_id(parent_id, number):
    return ids.part(parent_id, number, ids.CHECK)


def question_id(check, number):
    return ids.part(check, number, ids.Q)


def ref_id(parent_id, number):
    return ids.part(parent_id, number)


def typed_id(canonical_id):
    return ids.local(canonical_id).replace("-", "").lower()


def printed_id(out):
    return out.split()[0]


def short_id(worktree, canonical):
    """The form status prints a canonical id in: short among the ids of worktree's feature as the fixture holds them now."""
    return ids.short(canonical, records.feature_ids(worktree))


def record_file(number, record_type, title):
    return ids.record_file(ids.local(record_id(record_type, number)), record_type, records.slug(title))


def header(written_id, created_at):
    return f"id: {written_id}\ncreated: {created_at}\n"


def write_record_file(root, written_id, filename, record_type, title, status, extra, body, created_at):
    records_path = paths.records_dir(root)
    os.makedirs(records_path, exist_ok=True)
    text = f"---\n{header(written_id, created_at)}type: {record_type}\ntitle: {title}\nstatus: {status}\n{extra}---\n\n# {written_id}. {title}\n\n{body}\n"
    with open(os.path.join(records_path, filename), "w") as f:
        f.write(text)


def write_record(root, number, record_type, title, status="active", extra="", body="", at=None):
    """Write a record made `at`, which defaults to its number, so records numbered by count order by it."""
    new_id = record_id(record_type, number)
    write_record_file(root, new_id, record_file(number, record_type, title), record_type, title, status, extra, body, created(number if at is None else at))
    return new_id


def check_path(root, check):
    return os.path.join(paths.checks_dir(root), check_file(check))


def write_check(root, check, text):
    write_file(check_path(root, check), text)


def write_survey(root, number, text, at=None):
    survey = survey_id(number)
    write_check(root, survey, f"---\n{header(survey, created(number if at is None else at))}---\n{text}")
    return survey


def ledger_entry(entry_id, title, at, box=" ", **fields):
    """An entry of a build log, pass log, or deferred list made `at`; a field's label is its keyword, with _ for a space."""
    lines = "".join(f"  - {label.replace('_', ' ')}: {value}\n" for label, value in fields.items())
    return f"- [{box}] {entry_id}. {title}\n{lines}  - Created: {created(at)}\n\n"


def record_path(root, target_id):
    return record_files.find(root, target_id)["path"]


def write_feature_md(root):
    write_file(paths.feature_meta(root), FEATURE_MD)


def read_feature_md(root):
    with open(paths.feature_md(root)) as f:
        return f.read()


def feature_md_link(root, path):
    return os.path.relpath(path, os.path.dirname(paths.feature_md(root)))


def read_log(root):
    with open(paths.build_log(root)) as f:
        return f.read()


def write_log(root, text):
    with open(paths.build_log(root), "w") as f:
        f.write(text)


def log_field(root, entry_id, key):
    on = False
    for line in read_log(root).split("\n"):
        if re.match(rf"^- \[.\] {re.escape(entry_id)}\. ", line):
            on = True
        elif line.startswith("- ["):
            on = False
        elif on and line.startswith(f"  - {key}: "):
            return line[len(f"  - {key}: ") :]
    return ""


def log_state(root):
    found = build.log(str(root))
    return found.relinked, [entry["id"] for entry in found.unlinked]


def log_unlinked_commit(root, entry_id):
    return next(entry["f"]["Commit"] for entry in build.log(str(root)).unlinked if entry["id"] == entry_id)


def log_error(root):
    try:
        build.log(str(root))
    except SystemExit as e:
        return str(e)
    return "no error"


def init_repo(path, with_origin=True):
    os.makedirs(path, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "commit.gpgsign", "false")
    repo = Repo(path)
    repo.base = repo.commit("base")
    if with_origin:
        repo.add_origin()
    return repo


class Repo:
    def __init__(self, path):
        self.path = str(path)
        self.counter = 0

    def git(self, *args):
        return git(self.path, *args)

    def commit(self, subject, filename="file.txt"):
        self.counter += 1
        with open(os.path.join(self.path, filename), "a") as f:
            f.write(f"{subject} {self.counter}\n")
        self.git("add", filename)
        self.git("commit", "-qm", subject)
        return self.git("rev-parse", "--short", "HEAD")

    def add_origin(self):
        bare = os.path.join(self.path + ".remote", "origin.git")
        os.makedirs(os.path.dirname(bare))
        self.origin = bare
        subprocess.run(["git", "clone", "-q", "--bare", self.path, bare], check=True, env=GIT_ENV)
        self.git("remote", "add", "origin", bare)
        self.git("fetch", "-q", "origin")
        self.git("remote", "set-head", "origin", "main")

    def head(self):
        return self.git("rev-parse", "--short", "HEAD")

    def find(self, subject):
        return self.git("log", "--format=%h", f"--grep=^{subject}$", "-1")

    def main_moves(self, subject="main moves on", back_to="feat", rebase=True):
        self.git("checkout", "-q", "main")
        self.commit(subject, "main.txt")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", back_to)
        if rebase:
            self.git("rebase", "-q", "origin/main")

    def squash_merge(self, branch="feat"):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--squash", branch)
        self.git("commit", "-qm", "squashed " + branch)
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", branch)

    def reset_to_origin(self):
        self.git("reset", "-q", "--hard", "origin/main")

    def build(self, *args):
        return run_script("build", *args[:1], self.path, *args[1:])

    def build_ok(self, *args):
        return run_ok("build", args[0], self.path, *args[1:])

    def logged(self, *args):
        return printed_id(self.build_ok(*args))

    def record_subsumption(self, milestone, kept=0, removed=0, simplified=0):
        return self.build_ok("subsumption", milestone, "--kept", str(kept), "--removed", str(removed), "--simplified", str(simplified))

    def status(self, *args):
        return run_script("status", self.path, *args, "--no-mark")

    def status_ok(self, *args):
        return run_ok("status", self.path, *args, "--no-mark")

    def digest(self):
        return run_ok("records", "digest", self.path)

    def field(self, entry_id, key):
        return log_field(self.path, entry_id, key)

    def log_text(self):
        return read_log(self.path)

    def state(self):
        return log_state(self.path)

    def error(self):
        return log_error(self.path)


def content(path):
    if os.path.islink(path):
        return os.fsencode(os.readlink(path))
    if os.path.isfile(path):
        with open(path, "rb") as f:
            return f.read()
    return b""


def paths_under(tree):
    return sorted(os.path.join(parent, name) for parent, directories, files in os.walk(tree) for name in directories + files)


def naming(tree, directory):
    needle = os.fsencode(directory)
    return [os.path.relpath(path, tree) for path in paths_under(tree) if needle in content(path)]


def is_text(data):
    try:
        data.decode()
    except UnicodeDecodeError:
        return False
    return b"\0" not in data


def files_to_rewrite(build_directory):
    found = naming(build_directory, build_directory)
    for relative in found:
        path = os.path.join(build_directory, relative)
        if os.path.islink(path):
            raise AssertionError(f"build_template made the symlink {relative}, whose target {os.readlink(path)} names the build directory")
        if not is_text(content(path)):
            raise AssertionError(f"build_template made {relative}, which names the build directory and is not text")
    return found


def replace_in_file(path, old, new):
    data = content(path)
    with open(path, "wb") as f:
        f.write(data.replace(os.fsencode(old), os.fsencode(new)))


def relocated(value, built_in, tmp):
    def moved(part):
        return relocated(part, built_in, tmp)

    kind = type(value)
    if kind in (type(None), bool, int, float):
        return value
    if kind is str:
        return value.replace(built_in, tmp)
    if kind in (list, tuple):
        return kind(map(moved, value))
    if kind is dict:
        return {moved(key): moved(item) for key, item in value.items()}
    if isinstance(value, tuple) and hasattr(kind, "_fields"):
        return kind(*map(moved, value))
    if kind is Repo:
        repo = Repo(value.path)
        vars(repo).update(moved(vars(value)))
        return repo
    raise TypeError(f"a {kind.__name__} cannot be relocated")


def relocated_attributes(attributes, built_in, tmp):
    moved = {}
    for name, value in attributes.items():
        try:
            moved[name] = relocated(value, built_in, tmp)
        except TypeError as e:
            raise AssertionError(f"build_template set self.{name}, which a template cannot hold: {e}") from None
    return moved


Template = collections.namedtuple("Template", "tree built_in files_naming_it attributes")


def built_template(test, tree):
    before = dict(vars(test))
    test.build_template()
    attributes = {name: value for name, value in vars(test).items() if name not in before or before[name] is not value}
    # Relocating in place changes nothing; it refuses, before anything is stored, an attribute no test could take.
    relocated_attributes(attributes, test.tmp, test.tmp)
    files_naming_it = files_to_rewrite(test.tmp)
    shutil.copytree(test.tmp, tree, symlinks=True)
    return Template(tree, test.tmp, files_naming_it, attributes)


def start_from(test, template):
    # The test that built the template takes a copy too, so a test run alone starts from what it gets in a full run.
    shutil.rmtree(test.tmp)
    # Files take the test's own time, as a fresh build gives them: status reads FETCH_HEAD's age.
    shutil.copytree(template.tree, test.tmp, symlinks=True, copy_function=shutil.copy)
    for relative in template.files_naming_it:
        replace_in_file(os.path.join(test.tmp, relative), template.built_in, test.tmp)
    for name, value in relocated_attributes(template.attributes, template.built_in, test.tmp).items():
        setattr(test, name, value)


class TemplateStore:
    def __init__(self):
        self.templates = {}
        self.directory = None

    def template(self, test):
        builder = type(test).build_template
        if builder not in self.templates:
            self.templates[builder] = built_template(test, self.new_tree())
        return self.templates[builder]

    def new_tree(self):
        if self.directory is None:
            self.directory = tempfile.TemporaryDirectory()
            # unittest runs module cleanups at the end of a module even when it has no tearDownModule.
            unittest.addModuleCleanup(self.drop)
        return os.path.join(self.directory.name, str(len(self.templates)))

    def drop(self):
        self.templates.clear()
        self.directory.cleanup()
        self.directory = None


TEMPLATES = TemplateStore()


def count_git_runs(case):
    patcher = mock.patch.object(gitutil, "spawn_git", wraps=gitutil.spawn_git)
    spawn_git = patcher.start()
    case.addCleanup(patcher.stop)
    return spawn_git


class TempCase(unittest.TestCase):
    def setUp(self):
        gitutil.forget()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.config_file = self.path("clerk-dev-config/local.md")
        patcher = mock.patch.dict(os.environ, {config.ENV: self.config_file})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.configured = config.EMPTY

    def path(self, name):
        return os.path.join(self.tmp, name)

    def build_template(self):
        pass

    def start_from_template(self):
        start_from(self, TEMPLATES.template(self))

    def configure(self, repos=(), pattern=None, after_create=None, main="main"):
        rows = {repo.name: repo for repo in self.configured.repos} | {name: config.Repo(name, path, main) for name, path in repos}
        lines = {key: value for key, value in (("pattern", pattern), ("after_create", after_create)) if value is not None}
        self.configured = self.configured._replace(repos=list(rows.values()), **lines)
        write_config(self.config_file, self.configured.repos, self.configured.pattern, self.configured.after_create)

    def registered_repo(self, directory, name=None, with_origin=True):
        repo = init_repo(self.path(directory), with_origin)
        self.configure(repos=[(name or os.path.basename(directory), repo.path)])
        return repo

    def unconfigure(self):
        os.remove(self.config_file)
        self.configured = config.EMPTY


class StartsFromTemplate:
    # Listed before the TempCase base, so every setUp above has run when the builder reads what they set.
    def setUp(self):
        super().setUp()
        self.start_from_template()


FeatureRecords = collections.namedtuple("FeatureRecords", "decision old_decision new_decision plan brief_five brief_six brainstorm old_plan")


class FeatureRepoCase(StartsFromTemplate, TempCase):
    def build_template(self):
        self.repo = self.registered_repo("work")
        self.base = self.repo.base
        self.repo.git("checkout", "-q", "-b", "feat")
        self.c1 = self.repo.commit("feat: decision one")
        self.c2 = self.repo.commit("feat: plan step two")
        self.c3 = self.repo.commit("feat: spec six")
        self.c4 = self.repo.commit("feat: spec five piece")
        self.feature = self.write_records(self.repo.path)

    def write_records(self, root):
        write_feature_md(root)
        decision = write_record(root, 1, "decision", "Decision one", body="## Decision\n\nOne.")
        old_decision = record_id("decision", 2)
        new_decision = record_id("decision", 3)
        plan = record_id("plan", 4)
        brief_five = record_id("brief", 5)
        write_record(root, 2, "decision", "Old decision", "superseded", f"superseded_by: {new_decision}\n", "## Decision\n\nOld.")
        write_record(root, 3, "decision", "New decision", "active", f"supersedes: {old_decision}\n", "## Decision\n\nNew.")
        write_record(
            root,
            4,
            "plan",
            "Active plan",
            body=f"1. Piece one, spec {brief_five}. Done: when five is built.\n2. Piece two, the second thing. Done: when it is.",
        )
        write_record(root, 5, "brief", "Spec five", body="## Requirements\n\n1. Five one.\n2. Five two.")
        brief_six = write_record(root, 6, "brief", "Spec six", body="## Requirements\n\n1. Six one.\n2. Six two.")
        brainstorm = write_record(root, 7, "brainstorm", "A brainstorm", body="Ideas.")
        old_plan = write_record(root, 8, "plan", "Old plan", "superseded", f"superseded_by: {plan}\n", "1. Old step. Done when old.")
        return FeatureRecords(decision, old_decision, new_decision, plan, brief_five, brief_six, brainstorm, old_plan)


PLAN = """# Plan

## Instances
| # | lens | scope | patch | model | raw file |
| --- | --- | --- | --- | --- | --- |
| 1 | security | entities | patch/entities.patch | opus | raw/security-entities.md |
| 2 | rollout | all | patch/whole.patch | opus | raw/rollout.md |
"""


def plan_md(instances, not_run=None):
    rows = "".join(f"| {n} | {lens} | {scope} | patch/{scope}.patch | opus | raw/{lens}-{scope}.md |\n" for n, (lens, scope) in enumerate(instances, 1))
    cut = "" if not_run is None else "\n## Not run\n| lens | cause |\n| --- | --- |\n" + "".join(f"| {lens} | {cause} |\n" for lens, cause in not_run)
    return "# Plan\n\n## Instances\n| # | lens | scope | patch | model | raw file |\n| --- | --- | --- | --- | --- | --- |\n" + rows + cut


SLICES = """## Slices
- name: webhook-schema
  label: Webhook schema
  summary: new delivery-attempts table
    and its migration
  layer: schema
  files:
    - db/migrations/1.sql
- name: delivery
  summary: webhook intake retried through the queue
## Seams
- webhook-schema -> delivery: the delivery-attempts row
## Order
delivery, webhook-schema
"""


def merged_md(*entries):
    return "```findings\n" + "".join(entries) + "```\n"


def match_row(prev_id, how="line", prev_finding="", prev_status="open", prev_ref=""):
    return {"prev_id": str(prev_id), "how": how, "prev_finding": prev_finding, "prev_status": prev_status, "prev_ref": prev_ref}


class RunCase(TempCase):
    def setUp(self):
        super().setUp()
        self.run_dir = self.path("run")

    def write(self, name, text):
        write_file(os.path.join(self.run_dir, name), text)

    def read(self, name):
        with open(os.path.join(self.run_dir, name), encoding="utf-8") as f:
            return f.read()

    def confirm(self, *mids):
        for mid in mids:
            self.write(f"verify/{mid}.md", CONFIRMED_VERDICT)

    def write_matches(self, matches, run_dir=None):
        run_files.write_matches(run_dir or self.run_dir, matches)

    def write_merged(self, *entries):
        self.write("merged.md", merged_md(*entries))

    def write_numbers(self, sections):
        return self.write_number_rows((mid, mid, section) for mid, section in sections.items())

    def write_numbers_backwards(self, sections):
        return self.write_number_rows((number, mid, sections[mid]) for number, mid in enumerate(reversed(sections), 1))

    def write_number_rows(self, rows):
        """Rows of (id number, merged id, section) in the order given; returns {merged id: finding id}."""
        written = {mid: (finding_id(number), section) for number, mid, section in rows}
        write_finding_rows(self.run_dir, ((finding, mid, section) for mid, (finding, section) in written.items()))
        return {mid: finding for mid, (finding, _) in written.items()}

    def finding_of(self, mid):
        return str(run_files.read_numbers(self.run_dir)[mid])

    def findings_of(self, *mids):
        return ",".join(self.finding_of(mid) for mid in mids)

    def finding_name(self, mid):
        return run_files.numbered(mid, run_files.read_numbers(self.run_dir))

    def in_report_order(self, *mids):
        report_order = list(run_files.read_numbers(self.run_dir))
        return sorted(mids, key=report_order.index)

    def listed(self, *mids):
        return ", ".join(self.finding_of(mid) for mid in self.in_report_order(*mids))

    def write_instructions(self, rows):
        self.write(
            "instructions.tsv",
            "merged_id\tchoice\tnote\tdate\talso\toption\n" + "".join(f"{m}\t{choice}\t{note}\t\t\t\n" for m, (choice, note) in sorted(rows.items())),
        )

    def write_status(self, rows):
        self.write("status.tsv", "merged_id\tstatus\tref\tdate\n" + "".join(f"{m}\t{status}\t{ref}\t\n" for m, (status, ref) in sorted(rows.items())))

    def write_plan(self, text=PLAN):
        self.write("plan.md", text)

    def write_target(self, *lines):
        self.write("target.txt", "".join(l + "\n" for l in lines))

    def write_files(self, included, excluded=()):
        self.write(
            "files.tsv",
            "file\tbytes\tadded\tremoved\ttokens\texcluded\n"
            + "".join(f"{name}\t10\t1\t0\t5\t{reason}\n" for name, reason in [*((f, "") for f in included), *((f, "generated") for f in excluded)]),
        )


def defect(mid, path, line=3, lens="correctness", extra="", severity="major", confidence=90):
    return (
        f"- id: {mid}\n  lens: {lens}\n  severity: {severity}\n  confidence: {confidence}\n"
        f"  file: {path}\n  line: {line}\n  claim: Finding {mid} breaks.\n  impact: It matters.\n  fix: Repair finding {mid}.\n{extra}"
    )


class GhRunCase(RunCase):
    def setUp(self):
        super().setUp()
        self.unstubbed_gh_calls = []
        self.stub("gh", side_effect=self.refuse_gh)
        self.addCleanup(self.assertNoUnstubbedGh)

    def refuse_gh(self, args, cwd, stdin=None):
        self.unstubbed_gh_calls.append(list(args))
        raise AssertionError(f"unstubbed gh call: gh {' '.join(map(str, args))}")

    def assertNoUnstubbedGh(self):
        self.assertEqual(self.unstubbed_gh_calls, [])

    def stub(self, name, **kw):
        patcher = mock.patch.object(gh_api, name, **kw)
        self.addCleanup(patcher.stop)
        return patcher.start()


class RenderRunCase(StartsFromTemplate, RunCase):
    """Renders with --repo a registered repository on the fixture's branch, only read."""

    DATE = "2026-11-05"

    def build_template(self):
        self.fixture_repo = init_repo(self.path(FIXTURE_REPO), with_origin=False)
        self.fixture_repo.git("checkout", "-q", "-b", FIXTURE_BRANCH)
        self.configure(repos=[(FIXTURE_REPO, self.fixture_repo.path)])

    def args(self, *extra):
        return (self.run_dir, "--target", "t", "--repo", self.fixture_repo.path, "--date", self.DATE, "--wrap", "0", *extra)

    def render(self, *extra):
        return run_ok("render-report", *self.args(*extra))

    def render_fails(self, *extra):
        code, out = run_script("render-report", *self.args(*extra))
        self.assertEqual(code, 1)
        return out

    def report(self):
        return self.read("report.md")

    def edit_report(self, old, new):
        text = self.report()
        self.assertIn(old, text)
        self.write("report.md", text.replace(old, new, 1))

    def shown_id(self, finding):
        """A finding id as the report shows it: short among the feature's ids and the run's own."""
        return ids.short(finding, [*records.feature_ids(self.fixture_repo.path), *run_files.read_numbers(self.run_dir).values()])

    def report_id(self, mid):
        return self.shown_id(run_files.read_numbers(self.run_dir)[mid])

    def card(self, mid):
        lines = self.report().split("\n")
        heading = run_files.card_headings(lines)[mid]
        title = lines[heading - 1].split(". ", 1)[1]
        return "\n".join([title, *lines[heading:]]).split("\n#### ", 1)[0].split("\n## ", 1)[0]

    def instruction(self, mid):
        return run_files.read_instructions(self.run_dir).get(mid, {})

    def status(self, mid):
        return run_files.read_status(self.run_dir).get(mid)
