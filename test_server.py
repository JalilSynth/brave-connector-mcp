"""Tests for tab ownership, pacing and submit detection (no browser needed). Run: python -m unittest test_server"""

import asyncio
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

_tmp = Path(tempfile.mkdtemp())
(_tmp / "config.yaml").write_text(
    f"db_path: '{(_tmp / 'jobs.db').as_posix()}'\npace:\n  example.com: {{gap_s: 5, loads_per_day: 2}}\n",
    encoding="utf-8")
os.environ["BRAVE_CONNECTOR_CONFIG"] = str(_tmp / "config.yaml")

import server as S  # noqa: E402


class Ownership(unittest.TestCase):
    def entry(self, chat, pid=S.PID, **extra):
        return {"owner": f"{pid}:{chat}", "chat": chat, "pid": pid, "seen": time.time(), **extra}

    def test_own_tab_is_free_for_its_owner(self):
        e = self.entry("a")
        self.assertFalse(S._taken_by_other(e, S._key("a")))

    def test_other_chat_in_same_process_is_refused(self):
        e = self.entry("a")
        self.assertTrue(S._taken_by_other(e, S._key("b")))

    def test_unnamed_call_only_owns_unnamed_tabs(self):
        self.assertTrue(S._taken_by_other(self.entry("a"), S._key("")))
        self.assertFalse(S._taken_by_other(self.entry(""), S._key("")))

    def test_named_chat_keeps_its_tabs_after_a_restart(self):
        e = self.entry("a", 999999)
        self.assertFalse(S._taken_by_other(e, S._key("a")))
        self.assertTrue(S._taken_by_other(e, S._key("b")))

    def test_idle_tab_is_released(self):
        e = self.entry("a", seen=time.time() - S.RELEASE_TAB_MIN * 60 - 1)
        self.assertFalse(S._taken_by_other(e, S._key("b")))

    def test_dead_unnamed_owner_releases(self):
        self.assertFalse(S._taken_by_other(self.entry("", 999999), S._key("b")))

    def test_handoff_keeps_tab_reserved(self):
        e = self.entry("x", 999999, seen=0, handoff=1)
        self.assertTrue(S._taken_by_other(e, S._key("b")))

    def test_registry_round_trip(self):
        with S._registry() as r:
            S._touch(r, "ABCDEF123", S._key("a"), own=True)
        with S._registry() as r:
            self.assertEqual(r["tabs"]["ABCDEF123"]["chat"], "a")
            self.assertTrue(r["tabs"]["ABCDEF123"]["own"])


    def test_sweep_keeps_a_tab_another_process_just_opened(self):
        with S._registry() as r:
            r["tabs"] = {"NEW": self.entry("a", own=True), "GONE": self.entry("a", own=True, seen=0)}
        asyncio.run(S._sweep(SimpleNamespace(pages=[])))   # this process does not see either tab
        with S._registry() as r:
            self.assertEqual(list(r["tabs"]), ["NEW"])


class Pace(unittest.TestCase):
    def test_gap_and_daily_cap(self):
        self.assertEqual(S._reserve_load("https://example.com/a"), 0)
        self.assertGreater(S._reserve_load("https://www.example.com/b"), 4)
        with self.assertRaises(S.Refusal):
            S._reserve_load("https://example.com/c")


class Submit(unittest.TestCase):
    LINKEDIN, INDEED = "https://www.linkedin.com/jobs/view/1", "https://www.indeed.com/viewjob?jk=1"

    def check(self, text, url=LINKEDIN, tag="BUTTON", submit=False, lines=1, length=10):
        return S._is_submit({"tag": tag, "submit": submit, "lines": lines, "length": length}, text, url)

    def test_needs_approval(self):
        for t in ("Submit application", "Apply", "Send", "Withdraw application", "Delete", "Enviar solicitud",
                  "Postularme", "Acepto los términos", "Pagar"):
            self.assertTrue(self.check(t), t)
        self.assertTrue(self.check("Continue", self.INDEED, submit=True))
        self.assertTrue(self.check("Easy Apply", "https://example.com/x"))

    def test_does_not_need_approval(self):
        for t in ("Next", "Review", "Yes", "No", "Easy Apply", "Upload resume", "Posted 2 days ago", "Siguiente"):
            self.assertFalse(self.check(t), t)
        self.assertFalse(self.check("Apply with Indeed", self.INDEED))
        self.assertFalse(self.check("Search", self.INDEED, submit=True))
        self.assertFalse(self.check("Payment Engineer Remote Easy Apply", tag="DIV", lines=4, length=90))


class Options(unittest.TestCase):
    def test_best_option(self):
        self.assertEqual(S._best_option(["Data (Python)", "Python"], "python"), 1)
        self.assertEqual(S._best_option(["Ciudad de México", "México"], "mexico"), 1)
        self.assertIsNone(S._best_option(["Data (Python)", "Dev (Python)"], "python"))


if __name__ == "__main__":
    unittest.main()
