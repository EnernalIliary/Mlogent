#!/usr/bin/env python3
"""Phase 2.2-B0 Workflow DB infrastructure acceptance tests.

Every database and backup lives inside a TemporaryDirectory. No repository
default DB or existing state file is opened by this test suite.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import workflow_db as db


class WorkflowDBTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mlog-workflow-b0-")
        self.root = Path(self.temp.name)
        self.path = self.root / "workflow.sqlite3"

    def tearDown(self):
        self.temp.cleanup()

    def test_empty_database_initializes_current_workflow_schema(self):
        report = db.initialize(self.path)
        self.assertTrue(report["healthy"], report)
        summary = db.database_summary(self.path)
        schema = db.inspect_database(self.path)
        self.assertEqual(summary["schema_version"], max(m.version for m in db.MIGRATIONS))
        self.assertEqual(summary["migration_count"], len(db.MIGRATIONS))
        self.assertEqual(summary["row_counts"]["schema_migrations"], len(db.MIGRATIONS))
        self.assertEqual(summary["row_counts"]["workflow_meta"], 3)
        self.assertTrue({"tasks", "task_events", "task_imports"} <= set(schema["tables"]))
        self.assertFalse({"jobs", "chats", "artifacts"} & set(schema["tables"]))
        self.assertEqual(summary["row_counts"]["tasks"], 0)
        self.assertEqual(summary["row_counts"]["task_events"], 0)

    def test_wal_enable_retries_concurrent_journal_mode_transition(self):
        class Cursor:
            def fetchone(self):
                return ("wal",)

        class LockedThenWal:
            calls = 0

            def execute(self, statement):
                self.calls += 1
                if self.calls < 3:
                    raise sqlite3.OperationalError("database is locked")
                return Cursor()

        connection = LockedThenWal()
        with patch.object(db, "BUSY_TIMEOUT_MS", 1000):
            self.assertEqual(db.require_wal(connection), "wal")
        self.assertEqual(connection.calls, 3)

    def test_repeating_migrations_is_idempotent(self):
        first = db.initialize(self.path)
        summary_first = db.database_summary(self.path)
        second = db.initialize(self.path)
        summary_second = db.database_summary(self.path)
        self.assertTrue(first["healthy"] and second["healthy"])
        self.assertEqual(summary_first, summary_second)

    def test_changed_applied_migration_checksum_is_rejected(self):
        db.initialize(self.path)
        changed = replace(db.MIGRATIONS[0], statements=(
            db.MIGRATIONS[0].statements[0],
            "INSERT INTO workflow_meta(key,value) VALUES('changed','yes')",
        ))
        with self.assertRaisesRegex(db.WorkflowDBError, "checksum/name mismatch"):
            db.validate_schema(self.path, migrations=(changed,))
        with self.assertRaisesRegex(db.WorkflowDBError, "checksum/name mismatch"):
            db.initialize(self.path, migrations=(changed,))

    def test_two_processes_initialize_same_database_once(self):
        env = os.environ.copy()
        env[db.DB_ENV] = str(self.path)
        command = [sys.executable, str(ROOT / "tools" / "workflow_db.py"), "init"]
        first = subprocess.Popen(command, cwd=str(ROOT), env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        second = subprocess.Popen(command, cwd=str(ROOT), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out1, err1 = first.communicate(timeout=20)
        out2, err2 = second.communicate(timeout=20)
        self.assertEqual(first.returncode, 0, err1 or out1)
        self.assertEqual(second.returncode, 0, err2 or out2)
        summary = db.database_summary(self.path)
        self.assertEqual(summary["schema_version"], max(m.version for m in db.MIGRATIONS))
        self.assertEqual(summary["migration_count"], len(db.MIGRATIONS))
        self.assertEqual(summary["row_counts"]["schema_migrations"], len(db.MIGRATIONS))

    def test_foreign_key_constraint_is_enabled_and_enforced(self):
        db.initialize(self.path)
        with closing(db.connect(self.path)) as cx:
            cx.execute("CREATE TABLE parent(id INTEGER PRIMARY KEY)")
            cx.execute("CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))")
            self.assertEqual(cx.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                cx.execute("INSERT INTO child(parent_id) VALUES(9)")

    def test_backup_and_restore_preserve_schema_and_data_summary(self):
        db.initialize(self.path)
        with closing(db.connect(self.path)) as cx:
            cx.execute("INSERT INTO workflow_meta(key,value) VALUES('b0-test-marker','retained')")
        backup = self.root / "snapshot.sqlite3"
        restored = self.root / "restored.sqlite3"
        result = db.backup_database(backup, source=self.path)
        restore = db.restore_database(backup, restored)
        self.assertTrue(backup.is_file() and restored.is_file())
        for key in ("db_id", "schema_version", "migration_count", "schema_sha256", "row_counts"):
            self.assertEqual(result["summary"][key], restore["summary"][key])
        self.assertEqual(
            {key: value for key, value in db.database_summary(self.path).items() if key != "path"},
            {key: value for key, value in db.database_summary(restored).items() if key != "path"})

    def test_readonly_inspect_does_not_create_or_write(self):
        db.initialize(self.path)
        before = self.path.stat().st_mtime_ns
        info = db.inspect_database(self.path)
        self.assertEqual(info["journal_mode"], "wal")
        self.assertEqual(info["migration_version"], max(m.version for m in db.MIGRATIONS))
        self.assertIn("schema_migrations", info["tables"])
        self.assertEqual(self.path.stat().st_mtime_ns, before)

    def test_health_detects_wrong_configured_path(self):
        db.initialize(self.path)
        other = self.root / "wrong.sqlite3"
        report = db.health_check(self.path, expected_path=other)
        self.assertFalse(report["healthy"])
        self.assertIn("configured_path_mismatch", report["errors"])
        self.assertEqual(report["identity"]["db_id"], db.database_summary(self.path)["db_id"])

    def test_health_detects_user_version_mismatch(self):
        db.initialize(self.path)
        with closing(db.connect(self.path)) as cx:
            cx.execute("PRAGMA user_version=99")
        report = db.health_check(self.path)
        self.assertFalse(report["healthy"])
        self.assertTrue(any(error.startswith("schema_invalid:") for error in report["errors"]))
        with self.assertRaisesRegex(db.WorkflowDBError, "schema version mismatch"):
            db.initialize(self.path)

    def test_database_refuses_filesystems_where_wal_is_unavailable(self):
        memory_db = sqlite3.connect(":memory:")
        try:
            with self.assertRaisesRegex(db.WorkflowDBError, "WAL is required"):
                db.require_wal(memory_db)
        finally:
            memory_db.close()

    def test_health_never_reports_unverified_filesystem_as_healthy(self):
        db.initialize(self.path)
        with patch.object(db, "filesystem_info", return_value={
                "type": "unknown-mount", "local": False, "verified": False}):
            report = db.health_check(self.path)
        self.assertFalse(report["healthy"])
        self.assertIn("wal_filesystem_not_verified_local", report["errors"])

    def test_database_refuses_explicit_network_paths(self):
        with self.assertRaisesRegex(db.WorkflowDBError, "requires a verified local filesystem"):
            db._require_local_filesystem(Path("\\\\server\\share\\workflow.sqlite3"))


if __name__ == "__main__":
    result = unittest.main(verbosity=2)
