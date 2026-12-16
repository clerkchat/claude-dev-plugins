import datetime
import os
import re
import sys
import unittest
from unittest import mock

from helpers import (
    SCRIPTS,
    StartsFromTemplate,
    TempCase,
    add_backlog_item,
    add_cleanup,
    add_followup,
    add_idea,
    backlog_id,
    backlog_path,
    finding_id,
    git,
    init_repo,
    record_id,
    run_in_process,
    run_ok,
    run_script,
    typed_id,
    write_backlog_item,
    write_file,
    write_finding_rows,
    write_record,
    write_workspace,
)
import paths

sys.path.insert(0, SCRIPTS)
import backlog_ledger
import config
import ids
import stores


class BacklogCase(StartsFromTemplate, TempCase):
    def build_template(self):
        self.api = self.registered_repo("api/api-main", "api", with_origin=False)
        self.api.commit("EXPORT_V2_FLAG = true", "flags.txt")
        self.feat = self.worktree(self.api, "api/feat", "feat/x")

    def worktree(self, repo, name, branch):
        wt = self.path(name)
        git(repo.path, "worktree", "add", "-q", "-b", branch, wt)
        return wt

    def link_workspace(self, hub_wt, hub, rows):
        write_workspace(hub_wt, rows, hub)
        for _, wt in rows:
            if wt != hub_wt:
                os.makedirs(paths.ledger(wt), exist_ok=True)
                os.symlink(paths.workspace(hub_wt), paths.workspace(wt))

    def attempt(self, *args):
        return run_script("backlog", *args)

    def ok(self, *args):
        return run_ok("backlog", *args)

    def refused(self, *args):
        code, out = self.attempt(*args)
        self.assertEqual(code, 1, out)
        self.assertEqual(len(out.splitlines()), 1, out)
        return out

    def streams(self, *args):
        return run_in_process("backlog", *args)

    def stderr_of(self, *args):
        _, _, stderr = self.streams(*args)
        return stderr.splitlines()

    def add(self, kind, title="An item", wt=None, *extra):
        return add_backlog_item(wt or self.feat, kind, title, *extra)

    def idea(self, title="An idea", *extra, wt=None):
        return add_idea(wt or self.feat, title, *extra)

    def cleanup(self, title="Remove EXPORT_V2_FLAG", *extra, wt=None):
        return add_cleanup(wt or self.feat, title, *extra)

    def followup(self, title="Handle exportId", *extra, wt=None):
        return add_followup(wt or self.feat, title, *extra)

    def meta(self, iid, wt=None):
        return stores.read_item(self.ok("path", wt or self.feat, iid))

    def listed(self, *args, wt=None):
        return self.ok("list", wt or self.feat, *args).splitlines()

    def ids_listed(self, *args, wt=None):
        return [line.split()[0] for line in self.listed(*args, wt=wt)]

    def backlog_dir(self, repo):
        return os.path.join(repo.path, ".git", "clerk-dev", "backlog")


class AddTests(BacklogCase):
    def test_an_idea_is_filed_open_in_this_repositorys_backlog(self):
        item = self.idea()
        self.assertEqual(os.path.dirname(self.ok("path", self.feat, item)), self.backlog_dir(self.api))
        self.assertEqual(self.meta(item)["status"], "open")

    def test_the_scope_defaults_to_the_hubs_branch(self):
        item = self.idea()
        self.assertEqual(self.meta(item)["scope"], "feat/x")

    def test_a_cleanup_and_a_follow_up_are_owed(self):
        cleanup = self.cleanup()
        followup = self.followup()
        self.assertEqual([self.meta(cleanup)["status"], self.meta(followup)["status"]], ["owed", "owed"])

    def test_provenance_comes_from_the_worktree(self):
        item = self.idea()
        m = self.meta(item)
        self.assertEqual((m["repo"], m["branch"], m["date"], m["from"]), ("api", "feat/x", datetime.date.today().isoformat(), "this session"))

    def test_the_id_is_the_stores_name_and_a_new_number(self):
        parsed = ids.parse(self.idea())
        self.assertEqual((parsed.repo, parsed.branch, parsed.kind, parsed.parts), ("api", "", ids.BL, ()))

    def test_the_file_is_named_after_the_ids_local_name(self):
        item = self.idea()
        self.assertEqual(os.path.basename(self.ok("path", self.feat, item)), f"{ids.local(item)}.md")

    def test_the_header_holds_the_id_and_its_created_time(self):
        m = self.meta(self.idea())
        self.assertTrue(ids.is_created(m["created"]), m)

    def test_from_is_free_text(self):
        item = self.idea("An idea", "--from", "2026-11-06-review 8")
        self.assertEqual(self.meta(item)["from"], "2026-11-06-review 8")

    def test_why_and_when_become_body_sections_under_the_heading(self):
        item = self.idea("Phone digits", "--why", "faster", "--when", "after launch")
        self.assertEqual(self.meta(item)["body"], f"\n# {item}. Phone digits\n\n## Why\n\nfaster\n\n## When\n\nafter launch\n")

    def test_a_body_file_is_written_under_the_heading(self):
        write_file(self.path("body.md"), "The need, as a paragraph.\n")
        item = self.followup("Handle exportId", "--body", self.path("body.md"))
        self.assertEqual(self.meta(item)["body"], f"\n# {item}. Handle exportId\n\nThe need, as a paragraph.\n")

    def test_sections_with_nothing_to_say_are_left_out(self):
        item = self.idea("Phone digits", "--when", "after launch")
        self.assertNotIn("## Why", self.meta(item)["body"])

    def test_repos_and_area_are_kept(self):
        item = self.idea("An idea", "--repos", "web, worker", "--area", "Delivery Path")
        m = self.meta(item)
        self.assertEqual((m["repos"], m["area"]), ("web, worker", "delivery-path"))

    def test_the_cleanup_fields_are_kept(self):
        item = self.cleanup("Remove EXPORT_V2_FLAG", "--trigger", "flag at 100%")
        m = self.meta(item)
        self.assertEqual((m["removes"], m["trigger"]), ("EXPORT_V2_FLAG", "flag at 100%"))

    def test_a_matched_removes_records_the_head_it_matched_in(self):
        item = self.cleanup()
        self.assertEqual(self.meta(item)["matched"], git(self.feat, "rev-parse", "--short", "HEAD"))

    def test_a_key_only_on_the_branch_still_matches(self):
        write_file(os.path.join(self.feat, "new.txt"), "BRANCH_ONLY_KEY\n")
        git(self.feat, "add", "new.txt")
        git(self.feat, "commit", "-qm", "branch code")
        item = self.cleanup("Remove it", "--removes", "BRANCH_ONLY_KEY")
        self.assertTrue(self.meta(item)["matched"])

    def test_a_trigger_only_cleanup_has_no_matched(self):
        item = self.add("cleanup", "Drop v1", self.feat, "--trigger", "all clients on v2")
        self.assertEqual(self.meta(item).get("matched", ""), "")

    def test_the_follow_up_fields_are_kept(self):
        item = self.followup("Handle exportId", "--contract", "changed: x", "--finding", "web 8")
        m = self.meta(item)
        self.assertEqual((m["origin"], m["contract"], m["finding"]), ("web 7c1e2ab", "changed: x", "web 8"))

    def test_a_scope_of_new_stays_in_this_repository(self):
        item = self.idea("An idea", "--scope", "new")
        self.assertEqual(self.meta(item)["scope"], "new")


class AddFromTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.decision = write_record(self.feat, "k3f9xa2", "decision", "Poll the export", at=1)

    def test_text_naming_one_id_of_the_feature_is_stored_as_that_id(self):
        item = self.idea("An idea", "--from", "dec-k3f9")
        self.assertEqual(self.meta(item)["from"], self.decision)

    def test_text_naming_several_ids_exits_listing_them_and_files_nothing(self):
        other = write_record(self.feat, "k3f9b00", "decision", "Push the export", at=2)
        self.assertEqual(
            self.refused("add", self.feat, "x", "--kind", "idea", "--from", "dec-k3f9"),
            f"dec-k3f9 names more than one id; give one of them: {other} or {self.decision}",
        )
        self.assertFalse(os.path.exists(self.backlog_dir(self.api)))

    def test_plain_text_is_stored_as_typed_when_the_hub_is_gone(self):
        write_workspace(self.feat, [("api", self.feat), ("hub", self.path("gone"))], hub="hub")
        item = self.followup("Handle exportId", "--scope", "new", "--from", "a chat")
        self.assertEqual(stores.read_item(backlog_path(self.feat, item))["from"], "a chat")


class AddFindingTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.finding = finding_id("k3f9xa2")
        write_finding_rows(os.path.join(paths.runs_dir(self.feat), "20261201-1432"), [(self.finding, 7, "fix")])

    def test_text_naming_one_finding_of_the_feature_is_stored_as_its_id(self):
        item = self.followup("Handle exportId", "--finding", "F-k3f9")
        self.assertEqual(self.meta(item)["finding"], self.finding)


class ExclusiveCreateTests(BacklogCase):
    def test_add_never_writes_over_an_existing_file(self):
        taken = write_backlog_item(self.feat, "k3f9xa2", title="Already here")
        path = backlog_path(self.feat, taken)
        with open(path, "rb") as f:
            before = f.read()
        with mock.patch.object(ids, "new_number", return_value="k3f9xa2"):
            code, _, stderr = run_in_process("backlog", "add", self.feat, "Newcomer", "--kind", "idea")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(code, 1)
        self.assertIn("already exists", stderr)


class AddRefusalTests(BacklogCase):
    def test_a_detached_hub_needs_a_scope(self):
        git(self.feat, "checkout", "-q", "--detach")
        self.assertIn("detached", self.refused("add", self.feat, "x", "--kind", "idea"))

    def test_a_detached_head_files_new_work_under_a_repository_id(self):
        git(self.feat, "checkout", "-q", "--detach")
        self.assertEqual(ids.parse(self.idea("x", "--scope", "new")).home, ids.REPOSITORY)

    def test_a_detached_head_files_the_item_without_a_branch(self):
        git(self.feat, "checkout", "-q", "--detach")
        self.assertNotIn("branch", self.meta(self.idea("x", "--scope", "new")))

    def test_another_kinds_fields_are_refused(self):
        out = self.refused("add", self.feat, "x", "--kind", "idea", "--removes", "y", "--origin", "a b")
        self.assertEqual(out, "--removes, --origin: not a field of an idea")

    def test_a_removes_key_missing_from_head_is_refused(self):
        out = self.refused("add", self.feat, "x", "--kind", "cleanup", "--removes", "NO_SUCH_KEY")
        self.assertIn("NO_SUCH_KEY is not in", out)
        self.assertIn("--trigger only", out)

    def test_a_cleanup_needs_a_trigger_or_what_it_removes(self):
        self.assertIn("--trigger or --removes", self.refused("add", self.feat, "x", "--kind", "cleanup"))

    def test_a_follow_up_needs_an_origin(self):
        self.assertIn("--origin", self.refused("add", self.feat, "x", "--kind", "followup"))

    def test_a_title_blank_after_its_dots_is_refused(self):
        self.assertEqual(self.refused("add", self.feat, "...", "--kind", "idea"), "the title is blank; give the item a title")

    def test_repo_without_workspace_or_config_gives_the_setup_line(self):
        self.unconfigure()
        out = self.refused("add", self.feat, "x", "--kind", "followup", "--origin", "a b", "--repo", "web")
        self.assertEqual(out, config.MISSING.format(self.config_file))


class TwoRepositoryCase(BacklogCase):
    def build_template(self):
        super().build_template()
        self.web = self.registered_repo("web/web-main", "web", with_origin=False)
        self.web_feat = self.worktree(self.web, "web/feat", "feat/web-x")


class HubTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])

    def test_a_feature_idea_from_the_other_repository_takes_the_hubs_store_name(self):
        self.assertEqual(ids.parse(self.idea(wt=self.web_feat)).repo, "api")

    def test_a_feature_idea_from_the_other_repository_lands_in_the_hubs_backlog(self):
        item = self.idea(wt=self.web_feat)
        self.assertEqual(os.path.dirname(self.ok("path", self.feat, item)), self.backlog_dir(self.api))

    def test_the_idea_is_scoped_to_the_hubs_branch_with_its_own_provenance(self):
        item = self.idea(wt=self.web_feat)
        m = self.meta(item)
        self.assertEqual((m["scope"], m["repo"], m["branch"]), ("feat/x", "web", "feat/web-x"))

    def test_a_follow_up_from_the_other_repository_stays_in_its_own_backlog(self):
        item = self.followup(wt=self.web_feat)
        self.assertEqual(os.path.dirname(self.ok("path", self.web_feat, item)), self.backlog_dir(self.web))

    def test_repo_files_through_the_workspace_rows(self):
        item = self.followup("Handle exportId", "--repo", "web")
        self.assertEqual(ids.parse(item).repo, "web")
        self.assertEqual(self.meta(item)["repo"], "api")

    def test_the_other_repository_lists_the_hubs_feature_ideas(self):
        item = self.idea("Phone digits", wt=self.web_feat)
        self.assertEqual(self.listed(wt=self.web_feat), [f"{item} idea open feat/x: Phone digits  [0 days old; from this session]"])

    def test_the_whole_id_reaches_the_item_from_the_other_repository(self):
        item = self.idea(wt=self.web_feat)
        self.assertEqual(self.ok("set", self.web_feat, item, "adopted", "--ref", "STORM-m4bq"), f"{item} adopted (adopted as STORM-m4bq)")

    def test_a_typed_id_of_the_hubs_item_reaches_it_from_the_other_repository(self):
        item = self.idea(wt=self.web_feat)
        self.assertEqual(os.path.dirname(self.ok("path", self.web_feat, typed_id(item))), self.backlog_dir(self.api))

    def test_an_item_of_the_other_rows_store_is_found_from_the_hub(self):
        item = self.idea("Web's own", "--scope", "new", wt=self.web_feat)
        self.assertEqual(os.path.dirname(self.ok("path", self.feat, typed_id(item))), self.backlog_dir(self.web))


class SameNumberInBothBacklogsTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])
        self.hub_idea = write_backlog_item(self.feat, "k3f9xa2", title="Hub feature idea")
        self.web_idea = write_backlog_item(self.web_feat, "k3f9xa2", repo="web", title="Web's own idea")

    def test_a_typed_id_is_refused_listing_both_canonical_ids(self):
        self.assertEqual(
            self.refused("set", self.web_feat, "BL-k3f9", "adopted", "--ref", "DEC-x7qa"),
            f"BL-k3f9 names more than one id; give one of them: {self.hub_idea} or {self.web_idea}",
        )

    def test_the_hubs_whole_id_leaves_the_own_item_alone(self):
        self.ok("set", self.web_feat, self.hub_idea, "adopted", "--ref", "DEC-x7qa")
        self.assertEqual(self.meta(self.web_idea, wt=self.web_feat)["status"], "open")


class StaleWorkspaceRowTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.web = init_repo(self.path("web/web-main"), with_origin=False)
        write_workspace(self.feat, [("api", self.feat), ("web", self.path("web/removed"))], hub="api")

    def test_repo_falls_through_to_the_registry(self):
        self.configure(repos=[("web", self.web.path)])
        item = self.followup("Handle exportId", "--repo", "web", "--scope", "new")
        self.assertEqual(os.path.dirname(self.ok("path", self.feat, item)), self.backlog_dir(self.web))

    def test_repo_without_a_registry_is_refused(self):
        out = self.refused("add", self.feat, "x", "--kind", "followup", "--origin", "a b", "--repo", "web")
        self.assertEqual(out, f"repository web is not in the workspace manifest ({paths.workspace(self.feat)}) or {self.config_file}")

    def test_nothing_is_filed_outside_a_checkout(self):
        os.makedirs(self.path("plain"))
        out = self.refused("add", self.path("plain"), "x", "--kind", "idea", "--scope", "new")
        self.assertEqual(out, config.NOT_A_REPOSITORY.format(self.path("plain")))

    def test_a_list_leaves_out_a_row_whose_worktree_is_gone(self):
        item = self.idea()
        self.assertEqual(self.ids_listed("--all"), [item])

    def test_a_list_leaves_out_a_row_that_is_not_a_checkout(self):
        os.makedirs(self.path("plain"))
        write_workspace(self.feat, [("api", self.feat), ("web", self.path("plain"))], hub="api")
        item = self.idea()
        self.assertEqual(self.ids_listed("--all"), [item])

    def test_a_lookup_goes_on_past_a_row_whose_worktree_is_gone(self):
        item = self.idea()
        self.assertEqual(self.ok("path", self.feat, item), backlog_path(self.feat, item))


class WhenTheHubHasNoBacklogDirectoryTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])

    def test_a_list_from_the_other_repository_is_empty(self):
        self.assertFalse(os.path.exists(self.backlog_dir(self.api)))
        self.assertEqual(self.listed("--all", wt=self.web_feat), [])


class NonHubFollowUpTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])
        self.followup_item = self.followup("Handle exportId", "--scope", "feat/web-x", wt=self.web_feat)

    def test_a_follow_up_scoped_to_the_worktrees_own_branch_is_in_the_default_view(self):
        self.assertEqual(self.ids_listed("--kind", "followup", wt=self.web_feat), [self.followup_item])

    def test_it_is_not_marked_orphaned_in_its_own_repository(self):
        self.assertNotIn("branch gone", self.listed("--kind", "followup", wt=self.web_feat)[0])


class ListTests(BacklogCase):
    def setUp(self):
        super().setUp()
        git(self.api.path, "branch", "-q", "feat/other")
        self.feature_idea = self.idea("Feature idea")
        self.new_idea = self.idea("New idea", "--scope", "new")
        self.other_idea = self.idea("Other feature idea", "--scope", "feat/other")
        self.new_cleanup = self.cleanup("Remove flag", "--scope", "new")
        self.owed_here = self.followup("Owed here")
        self.owed_elsewhere = self.followup("Owed to another feature", "--scope", "feat/other")
        self.ok("set", self.feat, self.owed_here, "done", "--ref", "1a2b3c4")

    def test_the_default_list_shows_this_features_and_new_work_open_items(self):
        self.assertEqual(self.ids_listed(), [self.feature_idea, self.new_idea, self.new_cleanup])

    def test_all_shows_everything(self):
        self.assertEqual(self.ids_listed("--all"), [self.feature_idea, self.new_idea, self.other_idea, self.new_cleanup, self.owed_here, self.owed_elsewhere])

    def test_scope_narrows(self):
        self.assertEqual(self.ids_listed("--scope", "new"), [self.new_idea, self.new_cleanup])

    def test_kind_narrows(self):
        self.assertEqual(self.ids_listed("--kind", "idea"), [self.feature_idea, self.new_idea])

    def test_an_item_without_a_title_still_lists(self):
        item = write_backlog_item(self.feat, "k3f9xa2", title="")
        self.assertIn(f"{item} idea open new: ", self.listed("--kind", "idea"))

    def test_the_line_carries_id_kind_status_scope_title_and_age(self):
        self.assertEqual(self.listed("--kind", "cleanup"), [f"{self.new_cleanup} cleanup owed new: Remove flag  [0 days old; from this session]"])

    def test_the_in_process_reader_returns_the_frontmatter_with_path_and_body(self):
        found = backlog_ledger.read(backlog_ledger.Reader(self.feat), kind="followup", include_closed=True)
        self.assertEqual([(it["id"], it["orphaned"]) for it in found], [(self.owed_here, False), (self.owed_elsewhere, False)])
        self.assertIn(f"# {self.owed_here}. Owed here", found[0]["body"])
        self.assertEqual(found[0]["path"], self.ok("path", self.feat, self.owed_here))


class TableCase(BacklogCase):
    def tabled(self, *typed, wt=None):
        return self.ok("table", wt or self.feat, *typed).splitlines()

    def ids_tabled(self, *typed, wt=None):
        return [row.split("|")[1].strip() for row in self.tabled(*typed, wt=wt)[2:]]


class TableTests(TableCase):
    def setUp(self):
        super().setUp()
        self.idea_item = write_backlog_item(self.feat, "aaaa001", at=1, title="Phone digits")
        self.followup_item = write_backlog_item(self.feat, "bbbb002", at=2, kind="followup", status="owed", scope="feat/x", title="Handle exportId")

    def test_prints_a_markdown_table_of_short_id_kind_name_title_and_scope(self):
        self.assertEqual(
            self.tabled(self.idea_item, self.followup_item),
            [
                "| id      | kind      | title           | scope  |",
                "| ------- | --------- | --------------- | ------ |",
                "| BL-aaaa | idea      | Phone digits    | new    |",
                "| BL-bbbb | follow-up | Handle exportId | feat/x |",
            ],
        )

    def test_lists_only_the_items_given(self):
        write_backlog_item(self.feat, "cccc003", at=3, title="Filed by another session")
        later = write_backlog_item(self.feat, "dddd004", at=4)
        self.assertEqual(self.ids_tabled(self.idea_item, later), ["BL-aaaa", "BL-dddd"])

    def test_takes_ids_as_typed(self):
        self.assertEqual(self.ids_tabled(typed_id(self.idea_item)), ["BL-aaaa"])

    def test_an_item_given_twice_is_listed_once(self):
        self.assertEqual(self.ids_tabled(self.idea_item, typed_id(self.idea_item)), ["BL-aaaa"])

    def test_a_pipe_in_a_title_is_escaped(self):
        item = write_backlog_item(self.feat, "cccc003", at=3, title="Read a | b")
        self.assertIn("| BL-cccc | idea | Read a \\| b | new   |", self.tabled(item))

    def test_an_unknown_id_is_refused_with_its_reason(self):
        self.assertIn("bl-zzzz names no id of this feature", self.refused("table", self.feat, "bl-zzzz"))

    def test_no_id_is_refused(self):
        code, _ = self.attempt("table", self.feat)
        self.assertNotEqual(code, 0)


class TableAcrossRepositoriesTests(TwoRepositoryCase, TableCase):
    def test_items_of_the_features_repositories_share_one_table(self):
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])
        parked = self.idea("Phone digits", wt=self.web_feat)
        owed = self.followup("Handle exportId", wt=self.web_feat)
        self.assertEqual(self.ids_tabled(parked, owed, wt=self.web_feat), [ids.short(parked, [parked, owed]), ids.short(owed, [parked, owed])])

    def test_an_item_outside_the_feature_keeps_its_whole_id(self):
        elsewhere = write_backlog_item(self.web_feat, "aaaa001", repo="web")
        self.assertEqual(self.ids_tabled(elsewhere), [elsewhere])


class OrderTests(BacklogCase):
    def test_a_stores_items_list_in_the_order_they_were_made(self):
        older = write_backlog_item(self.feat, "zzzz001", at=1)
        newer = write_backlog_item(self.feat, "0000002", at=2)
        self.assertEqual(self.ids_listed(), [older, newer])

    def test_items_made_in_the_same_millisecond_list_by_id(self):
        second = write_backlog_item(self.feat, "zzzz001")
        first = write_backlog_item(self.feat, "0000002")
        self.assertEqual(self.ids_listed(), [first, second])


class UnreadFileTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.store = self.backlog_dir(self.api)
        self.item = write_backlog_item(self.feat, "k3f9xa2")

    def write_without_created(self, number):
        item_id = backlog_id(number)
        write_file(backlog_path(self.feat, item_id), f"---\nid: {item_id}\nkind: idea\ntitle: Undated\nstatus: open\nscope: new\n---\n")
        return item_id

    def listing_outcome(self):
        code, _, stderr = self.streams("list", self.feat)
        return code, len(stderr.splitlines()), "Traceback" in stderr

    def test_a_file_named_in_the_old_form_is_named_on_stderr(self):
        write_file(os.path.join(self.store, "004.md"), "---\nid: BL-4\nkind: idea\nstatus: open\nscope: new\n---\n")
        self.assertEqual(
            self.stderr_of("list", self.feat), [f"004.md in {self.store} is not named BL-<number>.md, so it is not an item; it is left out of the backlog"]
        )

    def test_a_file_whose_id_its_name_does_not_give_is_named_on_stderr(self):
        write_backlog_item(self.feat, "m3f9xa2", repo="web")
        self.assertEqual(
            self.stderr_of("list", self.feat),
            [f"BL-m3f9xa2.md in {self.store} has the id web::BL-m3f9xa2, not {backlog_id('m3f9xa2')}, the id its name gives; it is left out of the backlog"],
        )

    def test_a_file_without_a_created_time_is_named_on_stderr(self):
        self.write_without_created("m3f9xa2")
        self.assertEqual(
            self.stderr_of("list", self.feat),
            [
                f"BL-m3f9xa2.md in {self.store} has no created time in the form {ids.CREATED_FORM}, so it has no place in the backlog; it is left out of the backlog"
            ],
        )

    def test_an_unread_file_is_left_out_of_the_listing(self):
        self.write_without_created("m3f9xa2")
        _, stdout, _ = self.streams("list", self.feat)
        self.assertEqual([line.split()[0] for line in stdout.splitlines()], [self.item])

    def test_a_lookup_that_reaches_it_exits_with_that_line(self):
        self.write_without_created("m3f9xa2")
        self.assertEqual(
            self.refused("show", self.feat, "bl-m3f9"),
            f"BL-m3f9xa2.md in {self.store} has no created time in the form {ids.CREATED_FORM}, so it has no place in the backlog; it is left out of the backlog",
        )

    def write_item_file(self, text):
        item_id = backlog_id("m3f9xa2")
        write_file(backlog_path(self.feat, item_id), text)
        return item_id

    def test_a_file_with_no_front_matter_is_named_on_stderr_and_left_out(self):
        self.write_item_file("just prose\n")
        self.assertEqual(
            self.stderr_of("list", self.feat),
            [f"BL-m3f9xa2.md in {self.store} has the id none, not {backlog_id('m3f9xa2')}, the id its name gives; it is left out of the backlog"],
        )

    def test_a_file_with_malformed_header_lines_is_left_out_without_a_traceback(self):
        self.write_item_file("---\nno colon here\n: no key\n---\n")
        self.assertEqual(self.listing_outcome(), (0, 1, False))

    def test_a_lookup_of_a_file_with_no_front_matter_exits_with_that_line(self):
        self.write_item_file("just prose\n")
        self.assertIn("has the id none", self.refused("show", self.feat, "bl-m3f9"))

    def test_a_file_that_is_not_text_is_named_on_stderr_and_left_out(self):
        with open(backlog_path(self.feat, backlog_id("m3f9xa2")), "wb") as f:
            f.write(b"---\nid: \xff\xfe\n---\n")
        self.assertEqual(self.listing_outcome(), (0, 1, False))

    def test_a_lookup_of_a_file_that_is_not_text_exits_with_one_line(self):
        with open(backlog_path(self.feat, backlog_id("m3f9xa2")), "wb") as f:
            f.write(b"---\nid: \xff\xfe\n---\n")
        self.refused("show", self.feat, "bl-m3f9")

    def test_a_directory_named_like_an_item_is_left_out_without_a_traceback(self):
        os.makedirs(backlog_path(self.feat, backlog_id("m3f9xa2")))
        self.assertEqual(self.listing_outcome(), (0, 1, False))


class TypedIdTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.item = write_backlog_item(self.feat, "k3f9xa2")

    def test_every_typed_form_finds_the_item(self):
        for typed in ("k3f9", "bl-k3f9", "BLk3f9xa2", "api::BL-k3f9xa2"):
            with self.subTest(typed=typed):
                self.assertEqual(self.ok("path", self.feat, typed), backlog_path(self.feat, self.item))

    def test_text_naming_no_item_exits_with_the_message_of_ids_only(self):
        self.assertEqual(
            self.refused("show", self.feat, "bl-zzzz"), "bl-zzzz names no id of this feature; type an id outside it whole, with its repository and branch"
        )

    def test_a_whole_id_of_another_kind_is_refused(self):
        decision = record_id("decision", "k3f9xa2")
        self.assertEqual(self.refused("show", self.feat, decision), f"{decision} is not a backlog id; a backlog id is <repo>::BL-<number>")

    def test_a_backlog_id_with_a_branch_is_refused(self):
        self.assertEqual(
            self.refused("show", self.feat, "api:feat/x:BL-k3f9xa2"), "api:feat/x:BL-k3f9xa2 is not a backlog id; a backlog id is <repo>::BL-<number>"
        )

    def test_a_whole_id_whose_file_is_missing_names_the_store(self):
        missing = backlog_id("zzzzzzz")
        self.assertEqual(self.refused("show", self.feat, missing), f"{missing} not found in {self.backlog_dir(self.api)}")


class OldCountedIdTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.item = write_backlog_item(self.feat, "4k9xa2b")

    def test_setting_a_status_by_one_is_refused_naming_the_four_character_minimum(self):
        self.assertEqual(
            self.refused("set", self.feat, "BL-4", "adopted", "--ref", "STORM-1"),
            "BL-4 is too short to name an id: give at least 4 characters of its number, as the plugin prints ids; an old counted id such as DEC-3 names nothing",
        )

    def test_the_item_whose_number_starts_with_it_is_left_open(self):
        self.attempt("set", self.feat, "BL-4", "adopted", "--ref", "STORM-1")
        self.assertEqual(self.meta(self.item)["status"], "open")


class OrphanTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.worktree(self.api, "api/gone", "feat/gone")
        self.orphaned_idea = self.idea("Will be orphaned", "--scope", "feat/gone")
        self.orphaned_followup = self.followup("Owed to the gone branch", "--scope", "feat/gone")

    def test_an_item_whose_branch_exists_is_not_orphaned(self):
        self.assertEqual(self.ids_listed(), [])

    def test_a_branch_checked_out_in_a_worktree_still_counts(self):
        self.assertEqual(self.ids_listed("--scope", "feat/gone"), [self.orphaned_idea, self.orphaned_followup])
        self.assertNotIn("branch gone", self.listed("--scope", "feat/gone")[0])

    def test_items_are_marked_once_the_branch_is_gone(self):
        git(self.api.path, "worktree", "remove", self.path("api/gone"))
        git(self.api.path, "branch", "-q", "-D", "feat/gone")
        self.assertEqual(
            self.listed()[0], f"{self.orphaned_idea} idea open feat/gone: Will be orphaned  [0 days old; from this session; from feat/gone, branch gone]"
        )

    def test_a_failed_git_call_exits_rather_than_reading_as_no_branches(self):
        with self.assertRaisesRegex(SystemExit, "^git worktree list --porcelain failed in "):
            backlog_ledger.branches(self.path("nowhere"))

    def test_orphans_show_whatever_the_scope_filter_says(self):
        git(self.api.path, "worktree", "remove", self.path("api/gone"))
        git(self.api.path, "branch", "-q", "-D", "feat/gone")
        self.assertEqual(self.ids_listed("--scope", "new"), [self.orphaned_idea, self.orphaned_followup])


class OwedTests(BacklogCase):
    def setUp(self):
        super().setUp()
        git(self.api.path, "branch", "-q", "feat/other")
        self.worktree(self.api, "api/gone", "feat/gone")
        self.owed_here = self.followup("Owed here")
        self.followup("New work", "--scope", "new")
        self.followup("Owed to another feature", "--scope", "feat/other")
        self.followup("Owed to the gone branch", "--scope", "feat/gone")
        self.idea("Feature idea")
        self.done_here = self.followup("Done here")
        self.ok("set", self.feat, self.done_here, "done", "--ref", "1a2b3c4")
        git(self.api.path, "worktree", "remove", self.path("api/gone"))
        git(self.api.path, "branch", "-q", "-D", "feat/gone")

    def test_lists_only_the_open_follow_ups_scoped_to_this_branch(self):
        self.assertEqual(self.ids_listed("--owed"), [self.owed_here])

    def test_all_adds_the_closed_ones_scoped_here(self):
        self.assertEqual(self.ids_listed("--owed", "--all"), [self.owed_here, self.done_here])

    def test_the_in_process_read_is_the_same_set(self):
        self.assertEqual([it["id"] for it in backlog_ledger.owed_followups(self.feat)], [self.owed_here])

    def test_a_kind_or_scope_beside_it_is_refused(self):
        self.assertEqual(self.refused("list", self.feat, "--owed", "--scope", "new"), "--owed and --parked take no --kind, --scope, or --repo")


class ParkedTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])
        self.hub_idea = self.idea("Phone digits", wt=self.web_feat)
        self.idea("Web's own new idea", "--scope", "new", wt=self.web_feat)

    def test_lists_the_features_ideas_from_the_hub(self):
        self.assertEqual(self.ids_listed("--parked", wt=self.web_feat), [self.hub_idea])

    def test_matches_the_count_status_gives(self):
        self.assertEqual(len(self.listed("--parked", wt=self.web_feat)), len(backlog_ledger.feature_ideas(self.web_feat)))


class FollowUpLineTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.item = self.followup("Handle exportId", "--contract", "changed: GET /download now requires exportId", "--finding", "api 8")
        self.ok("instruct", self.feat, self.item, "Refine")

    def test_the_line_shows_its_origin_as_where_it_came_from(self):
        self.assertEqual(self.listed("--owed"), [f"{self.item} followup owed feat/x: Handle exportId  [0 days old; from web 7c1e2ab]"])

    def test_full_puts_contract_finding_and_instruction_under_it(self):
        self.assertEqual(
            self.listed("--owed", "--full")[1:], ["  contract: changed: GET /download now requires exportId", "  finding: api 8", "  instruction: Refine"]
        )


class IdeaLineTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.idea("Phone digits", "--why", "Fewer typos.", "--when", "After the card ships.")

    def test_full_puts_why_and_when_under_it(self):
        self.assertEqual(self.listed("--parked", "--full")[1:], ["  why: Fewer typos", "  when: After the card ships"])

    def test_without_full_it_is_one_line(self):
        self.assertEqual(len(self.listed("--parked")), 1)


class SetTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.idea_item = self.idea()
        self.followup_item = self.followup()

    def test_in_progress_writes_the_ref(self):
        self.assertEqual(self.ok("set", self.feat, self.followup_item, "in-progress", "--ref", "BRIEF-4tn8"), f"{self.followup_item} in-progress (BRIEF-4tn8)")
        self.assertEqual(self.meta(self.followup_item)["ref"], "BRIEF-4tn8")

    def test_done_writes_the_outcome_and_clears_the_ref(self):
        self.ok("set", self.feat, self.followup_item, "in-progress", "--ref", "BRIEF-4tn8")
        self.ok("set", self.feat, self.followup_item, "done", "--ref", "1a2b3c4")
        m = self.meta(self.followup_item)
        self.assertEqual((m["status"], m["outcome"], m.get("ref")), ("done", "done in 1a2b3c4", None))

    def test_done_keeps_the_brief_a_grown_follow_up_names(self):
        self.ok("set", self.feat, self.followup_item, "done", "--ref", "1a2b3c4 (BRIEF-62)")
        self.assertEqual(self.meta(self.followup_item)["outcome"], "done in 1a2b3c4 (BRIEF-62)")

    def test_dropped_writes_the_reason(self):
        self.ok("set", self.feat, self.idea_item, "dropped", "--ref", "not worth it")
        self.assertEqual(self.meta(self.idea_item)["outcome"], "dropped: not worth it")

    def test_adopted_writes_the_record(self):
        self.ok("set", self.feat, self.idea_item, "adopted", "--ref", "DEC-x7qa")
        self.assertEqual(self.meta(self.idea_item)["outcome"], "adopted as DEC-x7qa")

    def test_owed_clears_ref_and_outcome(self):
        self.ok("set", self.feat, self.followup_item, "done", "--ref", "1a2b3c4")
        self.ok("set", self.feat, self.followup_item, "owed")
        m = self.meta(self.followup_item)
        self.assertEqual((m["status"], m.get("ref"), m.get("outcome")), ("owed", None, None))

    def test_adopted_stores_the_record_its_ref_names(self):
        decision = write_record(self.feat, "k3f9xa2", "decision", "Poll the export", at=1)
        self.ok("set", self.feat, self.idea_item, "adopted", "--ref", "dec-k3f9")
        self.assertEqual(self.meta(self.idea_item)["outcome"], f"adopted as {decision}")

    def test_in_progress_stores_a_branch_as_typed(self):
        self.ok("set", self.feat, self.followup_item, "in-progress", "--ref", "feat/y")
        self.assertEqual(self.meta(self.followup_item)["ref"], "feat/y")

    def test_done_stores_its_ref_as_typed_even_when_it_reads_as_an_id(self):
        write_record(self.feat, "1a2bc3d", "decision", "Reads like a commit", at=1)
        self.ok("set", self.feat, self.followup_item, "done", "--ref", "dec1a2b")
        self.assertEqual(self.meta(self.followup_item)["outcome"], "done in dec1a2b")

    def test_the_created_time_survives_a_rewrite(self):
        before = self.meta(self.idea_item)["created"]
        self.ok("set", self.feat, self.idea_item, "adopted", "--ref", "DEC-x7qa")
        self.assertEqual(self.meta(self.idea_item)["created"], before)

    def test_the_body_and_provenance_survive_a_rewrite(self):
        before = self.meta(self.idea_item)
        self.ok("set", self.feat, self.idea_item, "adopted", "--ref", "DEC-x7qa")
        after = self.meta(self.idea_item)
        self.assertEqual(after["body"], before["body"])
        self.assertEqual({k: after[k] for k in backlog_ledger.PROVENANCE}, {k: before[k] for k in backlog_ledger.PROVENANCE})

    def test_another_kinds_status_is_refused(self):
        self.assertEqual(self.refused("set", self.feat, self.idea_item, "owed"), f"{self.idea_item} is an idea; its statuses are open, adopted, dropped")
        self.assertIn("owed, in-progress, done, dropped", self.refused("set", self.feat, self.followup_item, "adopted", "--ref", "x"))

    def test_a_closing_status_needs_a_ref(self):
        self.assertEqual(self.refused("set", self.feat, self.followup_item, "done"), "done needs --ref: the commit that did it, as typed")
        self.assertEqual(
            self.refused("set", self.feat, self.followup_item, "in-progress"), "in-progress needs --ref: the record or branch building it, such as BRIEF-4tn8"
        )
        self.assertEqual(self.refused("set", self.feat, self.followup_item, "dropped"), "dropped needs --ref: the reason, as free text")
        self.assertEqual(self.refused("set", self.feat, self.idea_item, "adopted"), "adopted needs --ref: the record it was adopted as, such as DEC-x7qa")

    def test_a_missing_item_is_refused(self):
        self.assertEqual(self.refused("set", self.feat, backlog_id(9), "owed"), f"{backlog_id(9)} not found in {self.backlog_dir(self.api)}")


class InstructTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.idea_item = self.idea()
        self.followup_item = self.followup()

    def test_sets_the_instruction_with_its_note(self):
        self.assertEqual(
            self.ok("instruct", self.feat, self.followup_item, "fix as noted", "--note", "use the banner"),
            f"{self.followup_item}: Fix as noted: use the banner",
        )
        self.assertEqual(self.meta(self.followup_item)["instruction"], "Fix as noted: use the banner")

    def test_the_created_time_survives(self):
        before = self.meta(self.followup_item)["created"]
        self.ok("instruct", self.feat, self.followup_item, "Refine")
        self.assertEqual(self.meta(self.followup_item)["created"], before)

    def test_an_unknown_word_is_refused(self):
        self.assertIn("unknown instruction", self.refused("instruct", self.feat, self.followup_item, "Ponder"))

    def test_only_a_follow_up_takes_one(self):
        self.assertEqual(self.refused("instruct", self.feat, self.idea_item, "Refine"), f"{self.idea_item} is an idea; only a follow-up takes an instruction")


class RescopeTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.item = self.followup()

    def test_changes_the_scope_only(self):
        before = self.meta(self.item)
        self.assertEqual(self.ok("rescope", self.feat, self.item, "new"), f"{self.item} scoped to new")
        after = self.meta(self.item)
        self.assertEqual(after["scope"], "new")
        self.assertEqual({k: v for k, v in after.items() if k != "scope"}, {k: v for k, v in before.items() if k != "scope"})


class RescopeOntoABranchTests(BacklogCase):
    def setUp(self):
        super().setUp()
        self.item = self.followup()
        self.other = self.worktree(self.api, "api/fix", "fix/other")
        self.notes = paths.notes(self.other)

    def write_notes(self, purpose):
        write_file(self.notes, f"# Branch notes\n\n## Purpose\n{purpose}\n\n## From the item\n\nA quoted line.\n")

    def read_notes(self):
        with open(self.notes, encoding="utf-8") as f:
            return f.read()

    def rescope(self, scope="fix/other"):
        _, stdout, stderr = self.streams("rescope", self.feat, self.item, scope)
        return stdout.splitlines(), stderr.splitlines()

    def short(self):
        return "BL-" + ids.parse(self.item).number[:4]

    def added_line(self):
        return f"- {datetime.date.today().isoformat()}. Also takes up {self.item}: Handle exportId (rescoped onto this branch)."

    def assert_added(self, purpose):
        self.write_notes(purpose)
        self.rescope()
        self.assertIn(self.added_line(), self.read_notes())

    def test_adds_a_dated_line_naming_the_item_to_the_end_of_purpose(self):
        self.write_notes("What this branch builds: something else.")
        stdout, _ = self.rescope()
        self.assertEqual(stdout, [f"{self.item} scoped to fix/other", f"Purpose: added {self.item} to {self.notes}"])
        today = datetime.date.today().isoformat()
        self.assertEqual(
            self.read_notes(),
            "# Branch notes\n\n## Purpose\nWhat this branch builds: something else.\n"
            f"- {today}. Also takes up {self.item}: Handle exportId (rescoped onto this branch).\n\n"
            "## From the item\n\nA quoted line.\n",
        )

    def test_leaves_a_purpose_that_names_the_item_by_a_short_id(self):
        self.write_notes(f"What this branch builds: {self.short()}.")
        before = self.read_notes()
        stdout, stderr = self.rescope()
        self.assertEqual((stdout, stderr), ([f"{self.item} scoped to fix/other"], []))
        self.assertEqual(self.read_notes(), before)

    def test_leaves_a_purpose_that_names_the_item_by_its_full_id(self):
        self.write_notes(f"What this branch builds: {self.item}.")
        before = self.read_notes()
        self.rescope()
        self.assertEqual(self.read_notes(), before)

    def test_a_second_rescope_adds_no_second_line(self):
        self.write_notes("What this branch builds: something else.")
        self.rescope()
        self.rescope()
        self.assertEqual(self.read_notes().count("Also takes up"), 1)

    def test_an_out_of_scope_mention_does_not_count_as_taking_it_up(self):
        self.assert_added(f"What this branch builds: something else.\nOut of scope: {self.short()} (filed for later).")

    def test_another_repositorys_item_with_the_same_number_does_not_count(self):
        self.assert_added(f"What this branch builds: web::BL-{ids.parse(self.item).number}.")

    def test_a_short_id_inside_a_path_does_not_count(self):
        self.assert_added(f"What this branch builds: notes/{self.short()}.md.")

    def test_moving_the_item_off_the_branch_removes_its_line(self):
        purpose = "What this branch builds: something else."
        self.write_notes(purpose)
        self.rescope()
        stdout, _ = self.rescope("new")
        self.assertEqual(stdout, [f"{self.item} scoped to new", f"Purpose: removed {self.item} from {self.notes}"])
        self.assertNotIn("Also takes up", self.read_notes())

    def test_moving_the_item_off_leaves_a_line_the_user_wrote(self):
        self.write_notes(f"What this branch builds: {self.item}.")
        self.rescope()
        before = self.read_notes()
        stdout, _ = self.rescope("new")
        self.assertEqual((stdout, self.read_notes()), ([f"{self.item} scoped to new"], before))

    def test_a_purpose_heading_that_ends_the_file_gets_the_line(self):
        write_file(self.notes, "# Branch notes\n\n## Purpose")
        self.rescope()
        self.assertEqual(self.read_notes(), f"# Branch notes\n\n## Purpose\n{self.added_line()}\n")

    def test_warns_when_the_branch_notes_have_no_purpose(self):
        _, stderr = self.rescope()
        self.assertEqual(stderr, [f"warning: {self.notes} has no Purpose section, so it does not name {self.item}; draft one that does"])

    def test_warns_when_no_worktree_has_the_branch(self):
        _, _, stderr = self.streams("rescope", self.feat, self.item, "feat/gone")
        self.assertEqual(
            stderr.splitlines(), [f"warning: no worktree has feat/gone checked out, so no Purpose names {self.item}; add it to the branch notes when one does"]
        )

    def test_rescoping_to_new_work_touches_no_branch_notes(self):
        _, stdout, stderr = self.streams("rescope", self.feat, self.item, "new")
        self.assertEqual((stdout.splitlines(), stderr.splitlines()), ([f"{self.item} scoped to new"], []))


class RegistryTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.configure(repos=[("api", self.api.path), ("web", self.web.path)])

    def test_repo_files_through_the_registry_under_that_stores_name(self):
        item = self.followup("Handle exportId", "--repo", "web", "--scope", "new")
        self.assertEqual(ids.parse(item).repo, "web")
        self.assertEqual(self.meta(item)["scope"], "new")

    def test_items_elsewhere_naming_this_repository_are_cross_repo_rows(self):
        item = self.idea("Shared idea", "--scope", "new", "--repos", "api, worker", wt=self.web_feat)
        self.assertEqual(self.listed(), [f"{item} idea open new: Shared idea  [0 days old; from this session; owned by web, also touches api]"])

    def test_items_elsewhere_not_naming_this_repository_are_not_shown(self):
        self.idea("Web only", "--scope", "new", wt=self.web_feat)
        self.assertEqual(self.listed(), [])

    def test_kind_followup_reads_this_repository_only(self):
        self.followup("Shared", "--scope", "new", "--repos", "api", wt=self.web_feat)
        self.assertEqual(self.listed("--kind", "followup"), [])
        self.assertEqual(self.ids_listed("--kind", "cleanup"), [])

    def test_a_whole_id_of_a_store_outside_the_feature_is_found_through_the_config(self):
        item = self.idea("Web only", "--scope", "new", wt=self.web_feat)
        self.assertEqual(os.path.dirname(self.ok("path", self.feat, item)), self.backlog_dir(self.web))

    def test_repo_lists_that_repositorys_backlog(self):
        item = self.idea("Web only", "--scope", "new", wt=self.web_feat)
        self.assertEqual(self.ids_listed("--repo", "web"), [item])

    def test_an_unregistered_name_is_refused(self):
        self.assertIn("worker", self.refused("list", self.feat, "--repo", "worker"))

    def test_a_registered_checkout_that_is_not_a_git_checkout_is_refused(self):
        os.makedirs(self.path("plain"))
        self.configure(repos=[("worker", self.path("plain"))])
        out = self.refused("add", self.feat, "x", "--kind", "followup", "--origin", "a b", "--repo", "worker")
        self.assertEqual(out, f"{self.path('plain')}, the main checkout of worker in {self.config_file}, is not a git checkout")


class HubWithRegistryTests(TwoRepositoryCase):
    def setUp(self):
        super().setUp()
        self.configure(repos=[("api", self.api.path), ("web", self.web.path)])
        self.link_workspace(self.feat, "api", [("api", self.feat), ("web", self.web_feat)])

    def test_a_hub_idea_naming_this_repository_is_listed_once(self):
        item = self.idea("Contact card shows number", "--repos", "web", wt=self.web_feat)
        self.assertEqual(
            self.listed("--kind", "idea", wt=self.web_feat), [f"{item} idea open feat/x: Contact card shows number  [0 days old; from this session]"]
        )


class CheckCase(StartsFromTemplate, TempCase):
    def build_template(self):
        self.api = self.registered_repo("api/api-main", "api")
        self.feat = self.path("api/feat")
        self.api.commit("EXPORT_V2_FLAG = true", "flags.txt")
        self.api.git("push", "-q", "origin", "main")
        git(self.api.path, "worktree", "add", "-q", "-b", "feat/x", self.feat)
        self.iid = run_ok("backlog", "add", self.feat, "Remove EXPORT_V2_FLAG", "--kind", "cleanup", "--scope", "new", "--removes", "EXPORT_V2_FLAG")

    def check(self, *args):
        return run_ok("backlog", "check", self.feat, *args).splitlines()

    def remove_the_flag(self):
        write_file(os.path.join(self.api.path, "flags.txt"), "nothing here\n")
        self.api.git("commit", "-qam", "remove the flag")
        self.api.git("push", "-q", "origin", "main")


class CheckTests(CheckCase):
    def test_a_key_on_origin_main_is_still_present(self):
        self.assertEqual(self.check()[0], f"{self.iid} Remove EXPORT_V2_FLAG: EXPORT_V2_FLAG still present on origin/main")

    def test_a_removed_key_is_gone(self):
        self.remove_the_flag()
        self.assertEqual(self.check()[0], f"{self.iid} Remove EXPORT_V2_FLAG: EXPORT_V2_FLAG gone from origin/main")

    def file_cleanup_from_the_feature(self, key, line=None):
        write_file(os.path.join(self.feat, "feature.txt"), f"{line or key}\n")
        git(self.feat, "add", "feature.txt")
        git(self.feat, "commit", "-qm", f"add {key}")
        return run_ok("backlog", "add", self.feat, f"Remove {key}", "--kind", "cleanup", "--scope", "new", "--removes", key)

    def test_a_key_absent_from_main_whose_code_never_reached_it_is_not_landed(self):
        unmerged = self.file_cleanup_from_the_feature("UNMERGED_FLAG")
        self.assertEqual(self.check()[1], f"{unmerged} Remove UNMERGED_FLAG: UNMERGED_FLAG absent from origin/main, but its code has not landed on origin/main")

    def squash_merge_and_remove(self, key):
        self.api.commit(key, "squashed.txt")
        write_file(os.path.join(self.api.path, "squashed.txt"), "nothing here\n")
        self.api.git("commit", "-qam", f"remove {key}")
        self.api.git("push", "-q", "origin", "main")

    def test_a_squash_merged_then_removed_key_is_gone_though_matched_is_not_an_ancestor(self):
        squashed = self.file_cleanup_from_the_feature("SQUASHED_FLAG")
        self.squash_merge_and_remove("SQUASHED_FLAG")
        self.assertEqual(self.check()[1], f"{squashed} Remove SQUASHED_FLAG: SQUASHED_FLAG gone from origin/main")

    def test_a_squash_merged_then_removed_key_is_gone_though_matched_was_pruned(self):
        squashed = self.file_cleanup_from_the_feature("SQUASHED_FLAG")
        path = run_ok("backlog", "path", self.feat, squashed)
        write_file(path, re.sub(r"(?m)^matched: .*$", "matched: 0123456789abcdef0123456789abcdef01234567", open(path).read()))
        self.squash_merge_and_remove("SQUASHED_FLAG")
        self.assertEqual(self.check()[1], f"{squashed} Remove SQUASHED_FLAG: SQUASHED_FLAG gone from origin/main")

    def test_a_key_main_removed_before_filing_does_not_make_a_cleanup_with_a_pruned_matched_gone(self):
        self.remove_the_flag()
        git(self.feat, "reset", "-q", "--hard", "origin/main")
        unmerged = self.file_cleanup_from_the_feature("EXPORT_V2_FLAG")
        path = run_ok("backlog", "path", self.feat, unmerged)
        later = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        text = re.sub(r"(?m)^matched: .*$", "matched: 0123456789abcdef0123456789abcdef01234567", open(path).read())
        write_file(path, re.sub(r"(?m)^created: .*$", f"created: {later}", text))
        self.assertEqual(
            self.check()[1], f"{unmerged} Remove EXPORT_V2_FLAG: EXPORT_V2_FLAG absent from origin/main, but its code has not landed on origin/main"
        )

    def test_a_key_main_once_held_inside_a_longer_one_does_not_make_an_unmerged_cleanup_gone(self):
        self.remove_the_flag()
        git(self.feat, "reset", "-q", "--hard", "origin/main")
        unmerged = self.file_cleanup_from_the_feature("V2_FLAG")
        self.assertEqual(self.check()[1], f"{unmerged} Remove V2_FLAG: V2_FLAG absent from origin/main, but its code has not landed on origin/main")

    def test_a_key_main_removed_after_the_fork_inside_a_longer_one_does_not_make_an_unmerged_cleanup_gone(self):
        self.remove_the_flag()
        unmerged = self.file_cleanup_from_the_feature("V2_FLAG")
        self.assertEqual(self.check()[1], f"{unmerged} Remove V2_FLAG: V2_FLAG absent from origin/main, but its code has not landed on origin/main")

    def test_a_key_with_regex_characters_and_a_non_word_edge_matches_literally_inside_a_line(self):
        unmerged = self.file_cleanup_from_the_feature("v2.export(", line="run(v2.export(flag))")
        self.assertIn(f"{unmerged} Remove v2.export(: v2.export( absent from origin/main", self.check()[1])

    def test_a_local_removal_not_on_origin_does_not_count(self):
        write_file(os.path.join(self.api.path, "flags.txt"), "nothing here\n")
        self.api.git("commit", "-qam", "remove the flag")
        self.assertIn("still present", self.check()[0])

    def test_an_in_progress_cleanup_shows_its_ref(self):
        run_ok("backlog", "set", self.feat, self.iid, "in-progress", "--ref", "BRIEF-4tn8")
        self.assertTrue(self.check()[0].endswith("(in progress: BRIEF-4tn8)"))

    def test_a_done_cleanup_is_not_checked(self):
        run_ok("backlog", "set", self.feat, self.iid, "done", "--ref", "1a2b3c4")
        self.assertEqual(len(self.check()), 1)

    def test_an_unmatched_removes_is_not_checkable_and_never_gone(self):
        unmatched = run_ok("backlog", "add", self.feat, "Remove it again", "--kind", "cleanup", "--scope", "new", "--removes", "EXPORT_V2_FLAG")
        path = run_ok("backlog", "path", self.feat, unmatched)
        write_file(path, open(path).read().replace("matched:", "unused:"))
        self.remove_the_flag()
        self.assertEqual(self.check()[1], f"{unmatched} Remove it again: trigger: none, 0 days old, EXPORT_V2_FLAG not checkable")

    def test_a_trigger_only_cleanup_shows_its_trigger_and_age(self):
        second = run_ok("backlog", "add", self.feat, "Drop v1", "--kind", "cleanup", "--scope", "new", "--trigger", "all clients on v2")
        self.assertEqual(self.check()[1], f"{second} Drop v1: trigger: all clients on v2, 0 days old")

    def test_the_last_line_is_the_fetch_time(self):
        self.assertRegex(self.check()[-1], r"^last fetch: \d{4}-\d{2}-\d{2} \d{2}:\d{2} \(.* ago\)$")

    def test_one_item_checks_that_item(self):
        self.assertEqual(len(self.check(self.iid)), 2)

    def test_the_registrys_main_branch_wins(self):
        self.configure(repos=[("api", self.api.path)], main="master")
        code, out = run_script("backlog", "check", self.feat)
        self.assertEqual(code, 1)
        self.assertIn("origin/master", out)

    def test_without_a_remote_main_it_refuses_in_one_line(self):
        self.configure(repos=[("api", self.api.path)], main="")
        self.api.git("remote", "remove", "origin")
        code, out = run_script("backlog", "check", self.feat)
        self.assertEqual((code, len(out.splitlines())), (1, 1))
        self.assertIn("no remote main", out)

    def test_a_non_cleanup_is_refused(self):
        idea = run_ok("backlog", "add", self.feat, "An idea", "--kind", "idea")
        code, out = run_script("backlog", "check", self.feat, idea)
        self.assertEqual((code, out), (1, f"{idea} is an idea; check looks at cleanups"))


if __name__ == "__main__":
    unittest.main()
