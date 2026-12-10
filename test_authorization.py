"""Tests for the one time code authorizer. Run: python -m unittest test_authorization"""

import re
import tempfile
import unittest
from pathlib import Path

from authorization import Authorizer, domain_of


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.clock = Clock()
        self.log = Path(tempfile.mkdtemp()) / "auth.log"
        self.auth = Authorizer(blocked=["paypal.com"], log_path=self.log,
                               send=lambda t: self.sent.append(t) or True, clock=self.clock)

    def code(self):
        return re.search(r"Code: (\d{6})", self.sent[-1]).group(1)

    def test_code_never_reaches_the_model_or_log(self):
        msg = self.auth.request("https://www.example.com/x", "read a posting")
        self.assertNotIn(self.code(), msg)
        self.assertNotIn(self.code(), self.log.read_text(encoding="utf-8"))

    def test_happy_path_and_subdomains(self):
        self.auth.request("https://example.com", "test")
        self.auth.authorize("example.com", self.code(), 30)
        self.assertTrue(self.auth.is_granted("example.com"))
        self.assertTrue(self.auth.is_granted("app.example.com"))
        self.assertFalse(self.auth.is_granted("otherexample.com"))

    def test_grant_expires(self):
        self.auth.request("example.com", "test")
        self.auth.authorize("example.com", self.code(), 10)
        self.clock.t += 11 * 60
        self.assertFalse(self.auth.is_granted("example.com"))

    def test_code_expires(self):
        self.auth.request("example.com", "test")
        self.clock.t += 6 * 60
        with self.assertRaises(ValueError):
            self.auth.authorize("example.com", self.code())

    def test_three_attempts(self):
        self.auth.request("example.com", "test")
        good = self.code()
        bad = "000000" if good != "000000" else "111111"
        for _ in range(3):
            with self.assertRaises(ValueError):
                self.auth.authorize("example.com", bad)
        with self.assertRaises(ValueError):  # request was cancelled
            self.auth.authorize("example.com", good)

    def test_blocked_domains_are_never_requested(self):
        with self.assertRaises(ValueError):
            self.auth.request("https://www.paypal.com", "pay")
        self.assertEqual(self.sent, [])

    def test_revoke(self):
        self.auth.request("example.com", "test")
        self.auth.authorize("example.com", self.code())
        self.auth.revoke()
        self.assertFalse(self.auth.is_granted("example.com"))

    def test_undelivered_code_leaves_nothing_pending(self):
        auth = Authorizer(send=lambda t: False, clock=self.clock)
        with self.assertRaises(RuntimeError):
            auth.request("example.com", "test")
        with self.assertRaises(ValueError):
            auth.authorize("example.com", "123456")

    def test_domain_of(self):
        self.assertEqual(domain_of("https://WWW.Example.com:8080/a?b=1"), "example.com")
        self.assertEqual(domain_of("user@evil.com"), "evil.com")
        self.assertEqual(domain_of("jobs.example.org"), "jobs.example.org")


if __name__ == "__main__":
    unittest.main()
