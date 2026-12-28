"""Lazy subfolder creation: no empty local dirs, and no library-root program folders inside a course."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sp_sync.sharepoint.sync_engine import (
    _is_program_root_folder_name,
    _sync_folder_recursive,
)

ROOT_PROGRAM_FOLDERS = [
    "الدكتوراه المهنية في إدارة الاعمال انجليزى (PDBA-EN)",
    "الدكتوراه المهنية في إدارة الاعمال عربى (PDBA-AR)",
    "الدكتوراه المهنية في التأمين عربي( INSD)",
    "الدكتوراه المهنية في المحاسبة عربى (DACC-AR)",
    "الماجستير المهنى في المحاسبة (انجليزى) (MACC-EN)",
    "الماجستير المهنى في المحاسبة (عربى) (MACC-AR)",
    "تأهيلى دكتوراة إدارة اعمال DBUS",
    "تأهيلى دكتوراة في المحاسبة DBUC",
    "ماجستير مهنى تأمين (عربى) (MIIN-AR)",
    "ماجستير مهنى في إدارة الاعمال عربى MBA",
    "ماجستير مهنى في إدارة انجليزى ENMBA",
]


def _video_bytes():
    return b"\x00\x00\x00\x18ftypmp42" + b"2" * (1024 * 1024)


class TestEmptySubfoldersAndRootGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("SP_SYNC_DB_PATH")
        os.environ["SP_SYNC_DB_PATH"] = os.path.join(self.tmp.name, "empty_dirs.sqlite")
        from sp_sync.config.settings import clear_settings_cache
        import sp_sync.db.store as store_mod

        clear_settings_cache()
        store_mod._store_singleton = None
        self.course = os.path.join(self.tmp.name, "SEM03", "أساسيات الاقتصاد MBA-05")
        os.makedirs(self.course)
        self.logs = []

    def tearDown(self):
        import sp_sync.db.store as store_mod
        from sp_sync.config.settings import clear_settings_cache

        if self._old_db is None:
            os.environ.pop("SP_SYNC_DB_PATH", None)
        else:
            os.environ["SP_SYNC_DB_PATH"] = self._old_db
        store_mod._store_singleton = None
        clear_settings_cache()
        self.tmp.cleanup()

    def _run(self, listings, download=True):
        def fake_list(_session, _base, folder_rel_url, **_kw):
            return listings.get(folder_rel_url, {"ok": True, "method": "rest", "files": [], "folders": []})

        def fake_dl(_s, _p, _site, _rel, local_path, _log, **_kw):
            if not download:
                return 0
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            with open(local_path, "wb") as fh:
                fh.write(_video_bytes())
            return 1

        with patch("sp_sync.sharepoint.rest_folder_list.list_folder_children_rest", side_effect=fake_list), patch(
            "sp_sync.sharepoint.sync_engine._download_one_file", side_effect=fake_dl
        ), patch("sp_sync.sharepoint.sync_engine.load_guest_link", return_value=""):
            return _sync_folder_recursive(
                session=None,
                page=None,
                sp_site_url="https://t.sharepoint.com/personal/u",
                folder_rel_url="/personal/u/Documents/Course",
                download_dir=self.course,
                log=self.logs.append,
            )

    def test_program_root_folder_names_detected(self):
        for name in ROOT_PROGRAM_FOLDERS:
            self.assertTrue(_is_program_root_folder_name(name), name)
        for name in ("تسجيلات", "محاضرات", "Week 1", "أساسيات الاقتصاد MBA-05", ""):
            self.assertFalse(_is_program_root_folder_name(name), name)

    def test_empty_subfolders_are_not_left_behind(self):
        listings = {
            "/personal/u/Documents/Course": {
                "ok": True,
                "method": "rest",
                "files": [],
                "folders": [
                    {"name": "EmptyA", "rel_url": "/personal/u/Documents/Course/EmptyA"},
                    {"name": "Nested", "rel_url": "/personal/u/Documents/Course/Nested"},
                ],
            },
            "/personal/u/Documents/Course/Nested": {
                "ok": True,
                "method": "rest",
                "files": [],
                "folders": [{"name": "Deeper", "rel_url": "/personal/u/Documents/Course/Nested/Deeper"}],
            },
        }
        self._run(listings)
        self.assertEqual(os.listdir(self.course), [])
        self.assertFalse(os.path.exists(os.path.join(self.course, "EmptyA")))
        self.assertFalse(os.path.exists(os.path.join(self.course, "Nested")))

    def test_subfolder_with_failed_download_is_not_left_behind(self):
        listings = {
            "/personal/u/Documents/Course": {
                "ok": True,
                "method": "rest",
                "files": [],
                "folders": [{"name": "Week1", "rel_url": "/personal/u/Documents/Course/Week1"}],
            },
            "/personal/u/Documents/Course/Week1": {
                "ok": True,
                "method": "rest",
                "files": [
                    {"name": "Lec.mp4", "rel_url": "/personal/u/Documents/Course/Week1/Lec.mp4", "item_id": "L1", "size": 10}
                ],
                "folders": [],
            },
        }
        self._run(listings, download=False)
        self.assertFalse(os.path.exists(os.path.join(self.course, "Week1")))

    def test_subfolder_with_saved_file_is_kept(self):
        listings = {
            "/personal/u/Documents/Course": {
                "ok": True,
                "method": "rest",
                "files": [],
                "folders": [
                    {"name": "Week1", "rel_url": "/personal/u/Documents/Course/Week1"},
                    {"name": "EmptyA", "rel_url": "/personal/u/Documents/Course/EmptyA"},
                ],
            },
            "/personal/u/Documents/Course/Week1": {
                "ok": True,
                "method": "rest",
                "files": [
                    {"name": "Lec.mp4", "rel_url": "/personal/u/Documents/Course/Week1/Lec.mp4", "item_id": "L1", "size": 10}
                ],
                "folders": [],
            },
        }
        got = self._run(listings)
        self.assertEqual(got, 1)
        saved = []
        for dp, _dn, fn in os.walk(self.course):
            saved += [f for f in fn if f.endswith(".mp4")]
        self.assertEqual(len(saved), 1)
        self.assertFalse(os.path.exists(os.path.join(self.course, "EmptyA")))

    def test_preexisting_empty_subfolder_is_kept(self):
        pre = os.path.join(self.course, "ملخصات")
        os.makedirs(pre)
        listings = {
            "/personal/u/Documents/Course": {
                "ok": True,
                "method": "rest",
                "files": [],
                "folders": [{"name": "ملخصات", "rel_url": "/personal/u/Documents/Course/ملخصات"}],
            },
        }
        self._run(listings)
        self.assertTrue(os.path.isdir(pre))

    def test_root_program_folders_not_created_inside_course(self):
        listings = {
            "/personal/u/Documents/Course": {
                "ok": True,
                "method": "rest",
                "files": [],
                "folders": [
                    {"name": n, "rel_url": "/personal/u/Documents/" + n} for n in ROOT_PROGRAM_FOLDERS
                ],
            },
        }
        # Even if those program folders contain files, they must not be mirrored into the course.
        for n in ROOT_PROGRAM_FOLDERS:
            listings["/personal/u/Documents/" + n] = {
                "ok": True,
                "method": "rest",
                "files": [{"name": "x.mp4", "rel_url": "/personal/u/Documents/" + n + "/x.mp4", "item_id": n, "size": 5}],
                "folders": [],
            }
        self._run(listings)
        self.assertEqual(os.listdir(self.course), [])
        self.assertEqual(sum("Skipped top-level program folder" in m for m in self.logs), len(ROOT_PROGRAM_FOLDERS))


if __name__ == "__main__":
    unittest.main()
