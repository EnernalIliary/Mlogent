#!/usr/bin/env python3
"""Authentication digest format and legacy migration regression tests."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import mlog_acl


class PasswordTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "users.json"
        self.env = patch.object(mlog_acl, "USERS_FILE", str(self.path))
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def write_users(self, users):
        self.path.write_text(json.dumps({"profiles": {"staff": {"tools": ["*"]}},
                                         "users": users,
                                         "other": {"kept": True}}), encoding="utf-8")

    def test_digest_has_random_salt_and_verifies(self):
        first = mlog_acl._password_digest("secret")
        second = mlog_acl._password_digest("secret")
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("pbkdf2_sha256$v=1$"))
        self.assertTrue(mlog_acl._verify_password("secret", first))
        self.assertFalse(mlog_acl._verify_password("wrong", first))

    def test_legacy_login_migrates_without_changing_access(self):
        digest = hashlib.sha256(b"old secret").hexdigest()
        self.write_users([{"name": "alice", "profile": "staff",
                           "password_sha256": digest}])
        self.assertEqual(mlog_acl.match_password("old secret"),
                         {"name": "alice", "profile": "staff"})
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        user = saved["users"][0]
        self.assertNotIn("password_sha256", user)
        self.assertTrue(mlog_acl._verify_password("old secret", user["password_hash"]))
        self.assertEqual(saved["other"], {"kept": True})
        self.assertEqual(saved["profiles"], {"staff": {"tools": ["*"]}})

    def test_wrong_password_does_not_migrate(self):
        digest = hashlib.sha256(b"correct").hexdigest()
        self.write_users([{"name": "alice", "password_sha256": digest}])
        self.assertIsNone(mlog_acl.match_password("wrong"))
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn("password_sha256", saved["users"][0])

    def test_new_digest_login_keeps_profile(self):
        digest = mlog_acl._password_digest("secret")
        self.write_users([{"name": "alice", "profile": "staff",
                           "password_hash": digest}])
        self.assertEqual(mlog_acl.match_password("secret"),
                         {"name": "alice", "profile": "staff"})

    def test_repo_code_access_is_explicit_and_defaults_to_runner_only(self):
        self.write_users([])
        self.assertFalse(mlog_acl.repo_code_access("reader"))
        self.assertTrue(mlog_acl.repo_code_access("runner"))
        self.assertFalse(mlog_acl.repo_code_access("staff"))

        self.path.write_text(json.dumps({"profiles": {
            "staff": {"tools": ["mlog_kb"], "repo_code": True}}}), encoding="utf-8")
        self.assertTrue(mlog_acl.repo_code_access("staff"))

        self.path.write_text(json.dumps({"profiles": {
            "reader": {"tools": ["mlog_kb"], "repo_code": True}}}), encoding="utf-8")
        self.assertTrue(mlog_acl.repo_code_access("reader"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
