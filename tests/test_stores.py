import functools
import os
import sys
import tempfile
import unittest
from unittest import mock

from helpers import SCRIPTS, write_file

sys.path.insert(0, SCRIPTS)
import ids
import records
import stores

RULE = "api::GUIDE-k3f9xa2"
FIELDS = ("id", "created", "title")


class StoreCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = stores.Store(ids.GUIDE, os.path.join(tmp.name, "guidance"), functools.partial(ids.repository_id, "api", ids.GUIDE), "the rules")

    def write(self, canonical=RULE, header_id=None, created="2026-12-01T14:32:05.123Z"):
        write_file(stores.item_path(self.store, canonical), f"---\nid: {header_id or canonical}\ncreated: {created}\n---\n")

    def write_named(self, filename):
        write_file(os.path.join(self.store.dir, filename), f"---\nid: {RULE}\n---\n")


class FileIdsTests(StoreCase):
    def test_gives_the_id_each_file_of_the_stores_kind_is_named_for(self):
        self.write()
        self.write_named("notes.md")
        self.assertEqual(stores.file_ids(self.store), [RULE])

    def test_a_store_whose_directory_is_missing_has_none(self):
        self.assertEqual(stores.file_ids(self.store), [])


class ReadTests(StoreCase):
    def test_lists_items_in_the_order_they_were_made(self):
        later = "api::GUIDE-0000002"
        self.write(later, created="2026-12-02T00:00:00.000Z")
        self.write()
        self.assertEqual([item["id"] for item in stores.read(self.store).items], [RULE, later])

    def test_a_file_not_named_for_the_stores_kind_is_a_problem_in_its_words(self):
        self.write_named("BL-k3f9xa2.md")
        self.assertEqual(
            stores.read(self.store).problems,
            [f"BL-k3f9xa2.md in {self.store.dir} is not named GUIDE-<number>.md, so it is not an item; it is left out of the rules"],
        )

    def test_a_file_whose_header_names_another_id_is_left_out(self):
        self.write(header_id="web::GUIDE-k3f9xa2")
        self.assertEqual(stores.read(self.store).items, [])


class WithAHomeTests(StoreCase):
    def setUp(self):
        super().setUp()
        self.store = self.store._replace(home=ids.REPOSITORY, id_of=self.fail)

    def test_reads_an_id_of_its_home_whatever_repository_it_names_without_building_one(self):
        self.write(header_id="web::GUIDE-k3f9xa2")
        self.assertEqual([item["id"] for item in stores.read(self.store).items], ["web::GUIDE-k3f9xa2"])

    def test_an_id_of_another_home_is_a_problem_in_its_words(self):
        self.write(header_id="api:feat/x:GUIDE-k3f9xa2")
        self.assertEqual(
            stores.read(self.store).problems,
            [
                f"GUIDE-k3f9xa2.md in {self.store.dir} has the id api:feat/x:GUIDE-k3f9xa2, not a repository id that ends in GUIDE-k3f9xa2,"
                " the id its name gives; it is left out of the rules"
            ],
        )

    def test_an_id_with_another_number_than_its_files_is_left_out(self):
        self.write(header_id="api::GUIDE-0000002")
        self.assertEqual(stores.read(self.store).items, [])


class CreateTests(StoreCase):
    def create(self):
        with mock.patch.object(ids, "new_number", return_value="k3f9xa2"):
            return stores.create(self.store, {"title": "A rule"}, "\nThe body.\n", FIELDS)

    def test_writes_the_header_and_heading_under_the_id_the_store_builds(self):
        self.create()
        meta, body = records.parse(stores.item_path(self.store, RULE))
        self.assertEqual((meta["id"], body), (RULE, f"\n# {RULE}. A rule\n\nThe body.\n"))

    def test_refuses_a_number_whose_file_exists_without_writing_over_it(self):
        self.write(created="2020-01-01T00:00:00.000Z")
        with self.assertRaises(FileExistsError):
            self.create()
        self.assertEqual(stores.read(self.store).items[0]["created"], "2020-01-01T00:00:00.000Z")

    def test_an_id_that_cannot_be_built_leaves_no_directory_behind(self):
        self.store = self.store._replace(id_of=sys.exit)
        with self.assertRaises(SystemExit):
            self.create()
        self.assertFalse(os.path.exists(self.store.dir))


if __name__ == "__main__":
    unittest.main()
