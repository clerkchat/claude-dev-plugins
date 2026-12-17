#!/usr/bin/env python3
"""Every path the plugin owns under a worktree's .clerk-dev/.

Usage:
  paths.py WORKTREE NAME [LABEL] [--feature]   print a path: NAME is a function below with - for _;
                                               run takes the run's LABEL, latest and review-link take --feature;
                                               latest exits non-zero when its link is missing or dangling
  paths.py ensure WORKTREE                     create .clerk-dev/, its ledger, and its .git/info/exclude entry

The top of .clerk-dev/ holds only the files the user opens; everything the
plugin keeps for itself is under .clerk-dev/.ledger/. Anything else under
.clerk-dev/ is the user's.

Feature paths (feature-dir and below) take the hub worktree (records.py hub).
"""

import argparse, os, sys
from gitutil import common_dir, git_run

CLERK_DEV = ".clerk-dev"
LEDGER = os.path.join(CLERK_DEV, ".ledger")
FEATURE = os.path.join(LEDGER, "feature")


def clerk_dev(worktree):
    return os.path.join(worktree, CLERK_DEV)


def ledger(worktree):
    return os.path.join(worktree, LEDGER)


def runs_dir(worktree):
    return os.path.join(ledger(worktree), "runs")


def run(worktree, label):
    return os.path.join(runs_dir(worktree), label)


def run_worktree(run):
    """The worktree whose runs directory holds run, or None."""
    runs, suffix = os.path.dirname(os.path.abspath(run)), os.sep + runs_dir("")
    return runs[: -len(suffix)] if runs.endswith(suffix) else None


def latest(worktree, feature=False):
    return os.path.join(ledger(worktree), "latest-feature" if feature else "latest")


def review_link(worktree, feature=False):
    return os.path.join(clerk_dev(worktree), "review-feature.md" if feature else "review.md")


def notes(worktree):
    return os.path.join(clerk_dev(worktree), "branch-notes.md")


def pr_description(worktree):
    return os.path.join(clerk_dev(worktree), "pr-description.md")


def pr_generated(worktree):
    return os.path.join(ledger(worktree), "pr-description.generated.md")


def pr_body(worktree):
    return os.path.join(ledger(worktree), "pr-body.md")


def pr_notes(worktree):
    return os.path.join(ledger(worktree), "pr-draft-notes.md")


def pr_proposals(worktree):
    return os.path.join(ledger(worktree), "pr-draft-proposals.md")


def pr_held_back(worktree):
    return os.path.join(ledger(worktree), "pr-draft-held-back.md")


def pr_posted(worktree):
    return os.path.join(ledger(worktree), "pr-posted.tsv")


def pr_discussion(worktree):
    return os.path.join(clerk_dev(worktree), "pr-discussion")


def pr_discussion_posted(worktree):
    return os.path.join(ledger(worktree), "pr-discussion-posted.tsv")


def build_log(worktree):
    return os.path.join(ledger(worktree), "build.md")


def passes(worktree):
    return os.path.join(ledger(worktree), "passes.md")


def deferred(worktree):
    return os.path.join(ledger(worktree), "deferred.md")


def workspace(worktree):
    return os.path.join(ledger(worktree), "workspace.md")


def seen_backlog(worktree):
    return os.path.join(ledger(worktree), "status-seen-backlog")


def guidance_dir(worktree):
    return os.path.join(ledger(worktree), "guidance")


def repo_dir(worktree):
    return os.path.join(common_dir(worktree), "clerk-dev")


def repo_context_path(worktree):
    return os.path.join(repo_dir(worktree), "repo-context.md")


def repo_guidance_dir(worktree):
    """The directory of the repository's rules, or "" outside a git repository."""
    return os.path.join(repo_dir(worktree), "guidance") if common_dir(worktree) else ""


def setup_path(worktree):
    return os.path.join(repo_dir(worktree), "setup")


def feature_dir(hub):
    return os.path.join(hub, FEATURE)


def feature_meta(hub):
    return os.path.join(feature_dir(hub), "feature.md")


def records_dir(hub):
    return os.path.join(feature_dir(hub), "records")


def checks_dir(hub):
    return os.path.join(feature_dir(hub), "checks")


def feature_md(hub):
    return os.path.join(clerk_dev(hub), "feature.md")


def overview(hub):
    return os.path.join(clerk_dev(hub), "overview.md")


def run_name(worktree, run, feature=False):
    """A run as named to the user: the top-level review link when it resolves to the run's report, else the report, else the run."""
    report = os.path.realpath(os.path.join(run, "report.md"))
    if not os.path.exists(report):
        return os.path.relpath(os.path.realpath(run), os.path.realpath(worktree))
    link = review_link(worktree, feature)
    return os.path.relpath(link if os.path.realpath(link) == report else report, os.path.realpath(worktree))


def ensure(worktree):
    os.makedirs(runs_dir(worktree), exist_ok=True)
    if git_run(worktree, "check-ignore", "-q", CLERK_DEV).returncode == 0:
        return
    common = common_dir(worktree)
    if not common:
        return
    exclude_path = os.path.join(common, "info", "exclude")
    os.makedirs(os.path.dirname(exclude_path), exist_ok=True)
    with open(exclude_path, "a") as f:
        f.write(f"{CLERK_DEV}/\n")


PRINTABLE = {
    function.__name__.replace("_", "-"): function
    for function in (
        clerk_dev,
        ledger,
        runs_dir,
        run,
        latest,
        review_link,
        notes,
        pr_description,
        pr_generated,
        pr_body,
        pr_notes,
        pr_proposals,
        pr_held_back,
        pr_posted,
        pr_discussion,
        pr_discussion_posted,
        build_log,
        passes,
        deferred,
        workspace,
        seen_backlog,
        guidance_dir,
        feature_dir,
        feature_meta,
        records_dir,
        checks_dir,
        feature_md,
        overview,
    )
}


def main(argv):
    if argv[:1] == ["ensure"]:
        if len(argv) != 2:
            sys.exit("usage: paths.py ensure WORKTREE")
        ensure(argv[1])
        return
    parser = argparse.ArgumentParser(prog="paths.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wt")
    parser.add_argument("name", choices=PRINTABLE)
    parser.add_argument("label", nargs="?")
    parser.add_argument("--feature", action="store_true")
    args = parser.parse_args(argv)
    if (args.name == "run") != bool(args.label):
        parser.error("run takes a LABEL, and only run does")
    if args.feature and args.name not in ("latest", "review-link"):
        parser.error("--feature goes with latest or review-link")
    worktree = os.path.abspath(args.wt)
    if args.name == "run":
        print(run(worktree, args.label))
    else:
        path = PRINTABLE[args.name](worktree, feature=True) if args.feature else PRINTABLE[args.name](worktree)
        if args.name == "latest" and not os.path.exists(path):
            sys.exit(f"no {os.path.basename(path)} run: {path} is missing or points at nothing")
        print(path)


if __name__ == "__main__":
    main(sys.argv[1:])
