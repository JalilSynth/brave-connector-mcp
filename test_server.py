"""Tests for tab ownership and pacing (no browser needed). Run: python -m unittest test_server"""

import os
import tempfile
import time
import unittest
from pathlib import Path

_tmp = Path(tempfile.mkdtemp())
(_tmp / "config.yaml").write_text(
    f"db_path: '{(_tmp / 'jobs.db').as_posix()}'\npace:\n  example.com: {{gap_s: 5, loads_per_day: 2}}\n",
    encoding="utf-8")
os.environ["BRAVE_CONNECTOR_CONFIG"] = str(_tmp / "config.yaml")

import server as S  # noqa: E402


class Ownership(unittest.TestCase):
    def test_own_tab_is_free_for_its_owner(self):
        e = {"owner": S._key("a"), "pid": S.PID, "seen": time.time()}
        self.assertFalse(S._taken_by_other(e, S._key("a")))

    def test_other_chat_in_same_process_is_refused(self):
        e = {"owner": S._key("a"), "pid": S.PID, "seen": time.time()}
        self.assertTrue(S._taken_by_other(e, S._key("b")))

    def test_unnamed_calls_in_same_process_still_work(self):
        e = {"owner": S._key("a"), "pid": S.PID, "seen": time.time()}
        self.assertFalse(S._taken_by_other(e, S._key("")))

    def test_idle_tab_is_released(self):
        e = {"owner": S._key("a"), "pid": S.PID, "seen": time.time() - S.RELEASE_TAB_MIN * 60 - 1}
        self.assertFalse(S._taken_by_other(e, S._key("b")))

    def test_dead_owner_releases(self):
        e = {"owner": "999999:x", "pid": 999999, "seen": time.time()}
        self.assertFalse(S._taken_by_other(e, S._key("b")))

    def test_handoff_keeps_tab_reserved(self):
        e = {"owner": "999999:x", "pid": 999999, "seen": 0, "handoff": 1}
        self.assertTrue(S._taken_by_other(e, S._key("b")))

    def test_registry_round_trip(self):
        with S._registry() as r:
            S._touch(r, "ABCDEF123", S._key("a"), own=True)
        with S._registry() as r:
            self.assertEqual(r["tabs"]["ABCDEF123"]["chat"], "a")
            self.assertTrue(r["tabs"]["ABCDEF123"]["own"])


class Pace(unittest.TestCase):
    def test_gap_and_daily_cap(self):
        self.assertEqual(S._reserve_load("https://example.com/a"), 0)
        self.assertGreater(S._reserve_load("https://www.example.com/b"), 4)
        with self.assertRaises(S.Refusal):
            S._reserve_load("https://example.com/c")


if __name__ == "__main__":
    unittest.main()
