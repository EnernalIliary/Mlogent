#!/usr/bin/env python3
"""Workflow database foundation: paths, migrations, connections and recovery.

This module deliberately creates infrastructure metadata only. Job, Task, Chat,
Artifact and execution records belong to later phases.

Configuration: ``MLOG_WORKFLOW_DB`` (one process-wide source), otherwise
``<repo>/out/workflow.sqlite3``. Pass an explicit path only in tests and the
backup/restore maintenance API.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, replace
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import uuid


ROOT = Path(__file__).resolve().parent.parent
DB_ENV = "MLOG_WORKFLOW_DB"
DB_PATH = Path(os.environ.get(DB_ENV) or ROOT / "out" / "workflow.sqlite3").expanduser().resolve()
BUSY_TIMEOUT_MS = 5000
APPLICATION_ID = 0x4D4C5746  # "MLWF"
LOCAL_FILESYSTEMS = frozenset({
    "apfs", "btrfs", "ext2", "ext3", "ext4", "exfat", "fat", "f2fs",
    "hfs", "msdos", "ntfs", "overlay", "tmpfs", "ufs", "vfat", "xfs", "zfs",
})
REMOTE_FILESYSTEMS = frozenset({
    "9p", "afs", "cifs", "davfs", "ceph", "glusterfs", "nfs", "nfs4",
    "smb3", "sshfs", "fuse.sshfs",
})


class WorkflowDBError(RuntimeError):
    """A configuration, schema or storage condition that prevents safe use."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        canonical = "\n".join(statement.strip() for statement in self.statements)
        canonical = canonical.replace("\r\n", "\n").replace("\r", "\n")
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


MIGRATIONS = (
    Migration(1, "workflow_database_identity", (
        "CREATE TABLE workflow_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        "INSERT INTO workflow_meta(key,value) VALUES('db_id',lower(hex(randomblob(16))))",
        "INSERT INTO workflow_meta(key,value) VALUES('db_kind','workflow')",
        "INSERT INTO workflow_meta(key,value) VALUES('created_at',strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
        "PRAGMA application_id = %d" % APPLICATION_ID,
    )),
    Migration(2, "task_state_cas", (
        """CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            revision INTEGER NOT NULL CHECK(revision > 0),
            schema TEXT NOT NULL,
            source_version TEXT,
            source_sha256 TEXT,
            created TEXT NOT NULL,
            updated TEXT NOT NULL,
            archived_at TEXT,
            payload_json TEXT NOT NULL
        )""",
        """CREATE TABLE task_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL REFERENCES tasks(task_id),
            revision INTEGER NOT NULL CHECK(revision > 0),
            event_type TEXT NOT NULL,
            created_at TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            UNIQUE(task_id, revision)
        )""",
        "CREATE INDEX tasks_active_updated_idx ON tasks(archived_at, updated DESC)",
        "CREATE INDEX task_events_task_revision_idx ON task_events(task_id, revision)",
        "CREATE TRIGGER task_events_no_update BEFORE UPDATE ON task_events "
        "BEGIN SELECT RAISE(ABORT,'task_events are append-only'); END",
        "CREATE TRIGGER task_events_no_delete BEFORE DELETE ON task_events "
        "BEGIN SELECT RAISE(ABORT,'task_events are append-only'); END",
        """CREATE TABLE task_imports (
            source_path TEXT PRIMARY KEY,
            snapshot_path TEXT NOT NULL,
            snapshot_sha256 TEXT NOT NULL,
            task_count INTEGER NOT NULL CHECK(task_count >= 0),
            imported_at TEXT NOT NULL
        )""",
    )),
)


def database_path() -> Path:
    """Return the single configured application path captured at process start."""
    return DB_PATH


def _existing_path(path: str | os.PathLike) -> Path:
    return Path(path).expanduser().resolve()


def filesystem_info(path: str | os.PathLike) -> dict:
    """Classify the filesystem containing *path* without creating the file.

    Unknown filesystems are reported as unverified and are not accepted for
    normal Workflow DB use. This avoids presenting an unclassified mount as a
    proven-safe WAL deployment.
    """
    candidate = Path(path).expanduser()
    raw = str(candidate)
    if raw.startswith(("\\\\", "//")):
        return {"type": "network_path", "local": False, "verified": True}
    resolved = candidate.resolve()
    parent = resolved if resolved.exists() and resolved.is_dir() else resolved.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent

    if os.name == "nt":
        drive_root = parent.anchor
        if not drive_root:
            return {"type": "unknown", "local": False, "verified": False}
        try:
            drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive_root)
        except Exception:
            return {"type": "unknown", "local": False, "verified": False}
        # DRIVE_FIXED = 3. Removable and unknown devices are not assumed WAL-safe.
        if drive_type == 3:
            return {"type": "windows_fixed", "local": True, "verified": True}
        if drive_type == 4:
            return {"type": "windows_remote", "local": False, "verified": True}
        return {"type": "windows_drive_%s" % drive_type, "local": False, "verified": False}

    mountinfo = Path("/proc/self/mountinfo")
    if mountinfo.is_file():
        selected = None
        try:
            for line in mountinfo.read_text(encoding="utf-8", errors="replace").splitlines():
                left, sep, right = line.partition(" - ")
                if not sep:
                    continue
                fields = left.split()
                tail = right.split()
                if len(fields) < 5 or not tail:
                    continue
                mountpoint = Path(fields[4].replace("\\040", " ")).resolve()
                try:
                    resolved.relative_to(mountpoint)
                except ValueError:
                    continue
                if selected is None or len(str(mountpoint)) > len(str(selected[0])):
                    selected = (mountpoint, tail[0].lower())
        except OSError:
            selected = None
        if selected:
            fs_type = selected[1]
            if fs_type in REMOTE_FILESYSTEMS or fs_type.startswith("fuse."):
                return {"type": fs_type, "local": False, "verified": True}
            if fs_type in LOCAL_FILESYSTEMS:
                return {"type": fs_type, "local": True, "verified": True}
            return {"type": fs_type, "local": False, "verified": False}

    return {"type": "unknown", "local": False, "verified": False}


def _require_local_filesystem(path: Path) -> dict:
    info = filesystem_info(path)
    if not info["local"]:
        raise WorkflowDBError(
            "Workflow DB requires a verified local filesystem for WAL; %s is %s (%s)"
            % (path, info["type"], "unverified" if not info["verified"] else "not local"))
    return info


def require_wal(connection: sqlite3.Connection) -> str:
    """Enable WAL and reject connections where SQLite did not enable it.

    Simultaneous first opens can contend while SQLite changes the journal mode.
    Some SQLite builds return SQLITE_BUSY from this PRAGMA before the
    connection's busy timeout is applied, so retry this bounded transition.
    """
    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    last_error = None
    mode = ""
    while True:
        try:
            row = connection.execute("PRAGMA journal_mode=WAL").fetchone()
            mode = str(row[0] if row else "").lower()
            last_error = None
            if mode == "wal":
                return mode
            raise WorkflowDBError("SQLite WAL is required, but journal_mode is %r" % mode)
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            last_error = exc
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if last_error is not None:
                raise last_error
            raise WorkflowDBError("SQLite WAL is required, but journal_mode is %r" % mode)
        time.sleep(min(0.05, remaining))


def connect(path: str | os.PathLike | None = None, *, readonly: bool = False,
            require_wal_mode: bool = True) -> sqlite3.Connection:
    """Open a short-lived configured connection with explicit SQLite policy."""
    target = _existing_path(path or DB_PATH)
    if readonly:
        if not target.is_file():
            raise WorkflowDBError("Workflow DB does not exist: %s" % target)
        if require_wal_mode:
            _require_local_filesystem(target)
        uri = target.as_uri() + "?mode=ro"
        cx = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_MS / 1000,
                             isolation_level=None)
    else:
        _require_local_filesystem(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        cx = sqlite3.connect(str(target), timeout=BUSY_TIMEOUT_MS / 1000,
                             isolation_level=None)
    try:
        cx.row_factory = sqlite3.Row
        cx.execute("PRAGMA busy_timeout=%d" % BUSY_TIMEOUT_MS)
        cx.execute("PRAGMA foreign_keys=ON")
        if cx.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise WorkflowDBError("SQLite foreign_keys could not be enabled")
        if readonly:
            mode = str(cx.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            if require_wal_mode and mode != "wal":
                raise WorkflowDBError("SQLite WAL is required, but journal_mode is %r" % mode)
        else:
            if require_wal_mode:
                require_wal(cx)
            cx.execute("PRAGMA synchronous=NORMAL")
        return cx
    except Exception:
        cx.close()
        raise


def _user_tables(cx: sqlite3.Connection) -> set[str]:
    return {row[0] for row in cx.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def _migration_rows(cx: sqlite3.Connection) -> list[sqlite3.Row]:
    if "schema_migrations" not in _user_tables(cx):
        return []
    return cx.execute(
        "SELECT version,name,checksum,applied_at FROM schema_migrations ORDER BY version").fetchall()


def _validate_migration_state(cx: sqlite3.Connection,
                              migrations: tuple[Migration, ...] = MIGRATIONS) -> tuple[int, list]:
    versions = [migration.version for migration in migrations]
    if versions != sorted(set(versions)) or any(version <= 0 for version in versions):
        raise WorkflowDBError("migration registry must have unique, ascending positive versions")
    tables = _user_tables(cx)
    ledger_exists = "schema_migrations" in tables
    rows = _migration_rows(cx) if ledger_exists else []
    user_version = int(cx.execute("PRAGMA user_version").fetchone()[0])
    applied_version = int(rows[-1]["version"]) if rows else 0
    if user_version != applied_version:
        raise WorkflowDBError(
            "schema version mismatch: PRAGMA user_version=%d, migration ledger=%d"
            % (user_version, applied_version))
    if not ledger_exists and tables:
        raise WorkflowDBError("refusing to initialize a non-empty database without a migration ledger")
    applied_versions = [int(row["version"]) for row in rows]
    if applied_versions != list(range(1, applied_version + 1)):
        raise WorkflowDBError("migration ledger has a missing or non-contiguous version")
    known = {m.version: m for m in migrations}
    seen = set()
    for row in rows:
        version = int(row["version"])
        if version in seen:
            raise WorkflowDBError("duplicate migration version %d" % version)
        seen.add(version)
        migration = known.get(version)
        if migration is None:
            raise WorkflowDBError("database contains unknown migration version %d" % version)
        if row["checksum"] != migration.checksum or row["name"] != migration.name:
            raise WorkflowDBError(
                "migration checksum/name mismatch at version %d; refusing startup" % version)
    if applied_version > max(known, default=0):
        raise WorkflowDBError("database schema is newer than this Mlogent version")
    return applied_version, rows


def initialize(path: str | os.PathLike | None = None,
               migrations: tuple[Migration, ...] = MIGRATIONS) -> dict:
    """Apply pending infrastructure migrations under one cross-process writer lock."""
    target = _existing_path(path or DB_PATH)
    with closing(connect(target)) as cx:
        # The ledger bootstrap itself is serialized. Concurrent first starts
        # either create it once or observe the winner after BEGIN IMMEDIATE.
        cx.execute("BEGIN IMMEDIATE")
        try:
            tables = _user_tables(cx)
            app_id = int(cx.execute("PRAGMA application_id").fetchone()[0])
            if tables and app_id != APPLICATION_ID:
                raise WorkflowDBError("refusing to initialize a database with a foreign application_id")
            if not tables and app_id not in (0, APPLICATION_ID):
                raise WorkflowDBError("SQLite application_id belongs to a different database")
            if "schema_migrations" not in tables:
                if tables:
                    raise WorkflowDBError(
                        "refusing to adopt a non-empty database without schema_migrations")
                cx.execute("""CREATE TABLE schema_migrations(
                    version INTEGER PRIMARY KEY CHECK(version > 0),
                    name TEXT NOT NULL,
                    checksum TEXT NOT NULL,
                    applied_at TEXT NOT NULL)""")
            current, _rows = _validate_migration_state(cx, migrations)
            expected = current + 1
            for migration in migrations:
                if migration.version <= current:
                    continue
                if migration.version != expected:
                    raise WorkflowDBError("migration sequence gap before version %d" % migration.version)
                for statement in migration.statements:
                    cx.execute(statement)
                cx.execute("INSERT INTO schema_migrations(version,name,checksum,applied_at) VALUES(?,?,?,?)",
                           (migration.version, migration.name, migration.checksum,
                            time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
                cx.execute("PRAGMA user_version=%d" % migration.version)
                expected += 1
            app_id = int(cx.execute("PRAGMA application_id").fetchone()[0])
            if app_id != APPLICATION_ID:
                raise WorkflowDBError("SQLite application_id was not set by the workflow migration")
            kind = cx.execute("SELECT value FROM workflow_meta WHERE key='db_kind'").fetchone()
            if kind is None or kind[0] != "workflow":
                raise WorkflowDBError("database identity is not a Workflow DB")
            cx.execute("COMMIT")
        except Exception:
            if cx.in_transaction:
                cx.execute("ROLLBACK")
            raise
    return health_check(target, expected_path=target)


def _schema_rows(cx: sqlite3.Connection) -> list[tuple]:
    return [tuple(row) for row in cx.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")]


def _identity(cx: sqlite3.Connection) -> dict:
    tables = _user_tables(cx)
    if "workflow_meta" not in tables:
        return {"db_id": None, "db_kind": None}
    values = dict(cx.execute("SELECT key,value FROM workflow_meta"))
    return {"db_id": values.get("db_id"), "db_kind": values.get("db_kind")}


def inspect_database(path: str | os.PathLike | None = None) -> dict:
    """Read-only schema and migration inspection; never creates or modifies a DB."""
    target = _existing_path(path or DB_PATH)
    with closing(connect(target, readonly=True, require_wal_mode=False)) as cx:
        rows = _schema_rows(cx)
        tables = _user_tables(cx)
        migrations = _migration_rows(cx)
        version = int(cx.execute("PRAGMA user_version").fetchone()[0])
        columns = {}
        indexes = {}
        for table in sorted(tables):
            columns[table] = [dict(row) for row in cx.execute(
                "PRAGMA table_info(%s)" % _quote_ident(table))]
            indexes[table] = [dict(row) for row in cx.execute(
                "PRAGMA index_list(%s)" % _quote_ident(table))]
        schema_bytes = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return {
            "path": str(target),
            "application_id": int(cx.execute("PRAGMA application_id").fetchone()[0]),
            "journal_mode": str(cx.execute("PRAGMA journal_mode").fetchone()[0]).lower(),
            "user_version": version,
            "migration_version": int(migrations[-1]["version"]) if migrations else 0,
            "migrations": [dict(row) for row in migrations],
            "identity": _identity(cx),
            "schema_sha256": hashlib.sha256(schema_bytes).hexdigest(),
            "tables": sorted(tables),
            "indexes": indexes,
            "columns": columns,
        }


def _quote_ident(value: str) -> str:
    if not value or any(not (char.isalnum() or char == "_") for char in value):
        raise WorkflowDBError("invalid SQLite identifier")
    return '"%s"' % value


def _validate_readonly(cx: sqlite3.Connection,
                       migrations: tuple[Migration, ...] = MIGRATIONS) -> dict:
    application_id = int(cx.execute("PRAGMA application_id").fetchone()[0])
    if application_id != APPLICATION_ID:
        raise WorkflowDBError("SQLite application_id does not identify a Workflow DB")
    version, rows = _validate_migration_state(cx, migrations)
    ident = _identity(cx)
    if ident.get("db_kind") != "workflow" or not ident.get("db_id"):
        raise WorkflowDBError("Workflow DB identity metadata is missing or invalid")
    if version != max((m.version for m in migrations), default=0):
        raise WorkflowDBError("Workflow DB has unapplied migrations")
    return {"schema_version": version, "db_id": ident["db_id"], "migration_count": len(rows)}


def validate_schema(path: str | os.PathLike | None = None,
                    migrations: tuple[Migration, ...] = MIGRATIONS) -> dict:
    target = _existing_path(path or DB_PATH)
    with closing(connect(target, readonly=True, require_wal_mode=False)) as cx:
        return _validate_readonly(cx, migrations)


def database_summary(path: str | os.PathLike | None = None) -> dict:
    """Logical schema/data summary used to verify backup and restore results."""
    target = _existing_path(path or DB_PATH)
    with closing(connect(target, readonly=True, require_wal_mode=False)) as cx:
        validation = _validate_readonly(cx)
        counts = {}
        for table in sorted(_user_tables(cx)):
            counts[table] = int(cx.execute(
                "SELECT count(*) FROM %s" % _quote_ident(table)).fetchone()[0])
        return {**validation, "path": str(target), "schema_sha256":
                inspect_database(target)["schema_sha256"], "row_counts": counts}


def health_check(path: str | os.PathLike | None = None, *,
                 expected_path: str | os.PathLike | None = None) -> dict:
    """Read-only deployment health report; invalid configuration is unhealthy."""
    target = _existing_path(path or DB_PATH)
    expected = _existing_path(expected_path or DB_PATH)
    errors = []
    info = filesystem_info(target)
    if target != expected:
        errors.append("configured_path_mismatch")
    if not info["local"]:
        errors.append("wal_filesystem_not_verified_local")
    if not target.is_file():
        errors.append("database_file_missing")
        return {"healthy": False, "path": str(target), "expected_path": str(expected),
                "filesystem": info, "errors": errors}
    try:
        with closing(connect(target, readonly=True, require_wal_mode=False)) as cx:
            journal = str(cx.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            busy_timeout = int(cx.execute("PRAGMA busy_timeout").fetchone()[0])
            foreign_keys = int(cx.execute("PRAGMA foreign_keys").fetchone()[0])
            quick = [row[0] for row in cx.execute("PRAGMA quick_check")]
            fk_errors = [tuple(row) for row in cx.execute("PRAGMA foreign_key_check")]
            try:
                identity = _validate_readonly(cx)
            except WorkflowDBError as exc:
                identity = {"db_id": None, "schema_version": None}
                errors.append("schema_invalid: %s" % exc)
            if journal != "wal":
                errors.append("journal_mode_not_wal")
            if busy_timeout != BUSY_TIMEOUT_MS:
                errors.append("busy_timeout_mismatch")
            if foreign_keys != 1:
                errors.append("foreign_keys_disabled")
            if quick != ["ok"]:
                errors.append("integrity_check_failed")
            if fk_errors:
                errors.append("foreign_key_check_failed")
            return {"healthy": not errors, "path": str(target), "expected_path": str(expected),
                    "identity": identity, "filesystem": info, "journal_mode": journal,
                    "busy_timeout_ms": busy_timeout, "foreign_keys": bool(foreign_keys),
                    "quick_check": quick, "foreign_key_errors": fk_errors,
                    "errors": errors}
    except (OSError, sqlite3.Error, WorkflowDBError) as exc:
        errors.append("open_or_check_failed: %s" % exc)
        return {"healthy": False, "path": str(target), "expected_path": str(expected),
                "filesystem": info, "errors": errors}


def _fsync_file(path: Path) -> None:
    with path.open("r+b") as stream:
        os.fsync(stream.fileno())


def backup_database(destination: str | os.PathLike, *,
                    source: str | os.PathLike | None = None,
                    overwrite: bool = False) -> dict:
    """Create and verify a consistent backup using SQLite's online Backup API."""
    source_path = _existing_path(source or DB_PATH)
    destination_path = _existing_path(destination)
    if source_path == destination_path:
        raise WorkflowDBError("backup destination must differ from source")
    if destination_path.exists() and not overwrite:
        raise WorkflowDBError("backup destination already exists: %s" % destination_path)
    _require_local_filesystem(destination_path)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    source_summary = database_summary(source_path)
    fd, tmp_name = tempfile.mkstemp(prefix=".%s." % destination_path.name,
                                    suffix=".backup.tmp", dir=str(destination_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with closing(connect(source_path, readonly=True)) as src:
            with closing(sqlite3.connect(str(tmp_path), timeout=BUSY_TIMEOUT_MS / 1000,
                                         isolation_level=None)) as dst:
                src.backup(dst)
                dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        _fsync_file(tmp_path)
        backup_summary = database_summary(tmp_path)
        _assert_same_summary(source_summary, backup_summary)
        if destination_path.exists() and not overwrite:
            raise WorkflowDBError("backup destination appeared during backup")
        os.replace(tmp_path, destination_path)
        backup_summary["path"] = str(destination_path)
        return {"path": str(destination_path), "summary": backup_summary}
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def restore_database(backup: str | os.PathLike, target: str | os.PathLike, *,
                     replace_existing: bool = False) -> dict:
    """Restore a validated backup to a target path through SQLite Backup API.

    The target must be offline. By default it must not exist; replacing an
    existing target is explicit. This API does not run automatically at startup.
    """
    source_path = _existing_path(backup)
    target_path = _existing_path(target)
    if source_path == target_path:
        raise WorkflowDBError("restore source and target must differ")
    if target_path.exists() and not replace_existing:
        raise WorkflowDBError("restore target already exists; explicit replacement is required")
    _require_local_filesystem(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    source_summary = database_summary(source_path)
    fd, tmp_name = tempfile.mkstemp(prefix=".%s." % target_path.name,
                                    suffix=".restore.tmp", dir=str(target_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with closing(connect(source_path, readonly=True)) as src:
            with closing(sqlite3.connect(str(tmp_path), timeout=BUSY_TIMEOUT_MS / 1000,
                                         isolation_level=None)) as dst:
                src.backup(dst)
                require_wal(dst)
                dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        _fsync_file(tmp_path)
        restored = database_summary(tmp_path)
        _assert_same_summary(source_summary, restored)
        if target_path.exists() and not replace_existing:
            raise WorkflowDBError("restore target appeared during restore")
        os.replace(tmp_path, target_path)
        final = database_summary(target_path)
        _assert_same_summary(source_summary, final)
        return {"path": str(target_path), "summary": final}
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _assert_same_summary(expected: dict, actual: dict) -> None:
    keys = ("db_id", "schema_version", "migration_count", "schema_sha256", "row_counts")
    differences = [key for key in keys if expected.get(key) != actual.get(key)]
    if differences:
        raise WorkflowDBError("database summary mismatch: %s" % ", ".join(differences))


def _emit(value: dict) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="initialize or validate the configured Workflow DB")
    sub.add_parser("health", help="read-only health check for the configured path")
    sub.add_parser("inspect", help="read-only schema and migration inspection")
    backup_parser = sub.add_parser("backup", help="verified SQLite Backup API snapshot")
    backup_parser.add_argument("destination")
    backup_parser.add_argument("--overwrite", action="store_true")
    restore_parser = sub.add_parser("restore", help="restore a backup to the configured path")
    restore_parser.add_argument("source")
    restore_parser.add_argument("--replace-existing", action="store_true",
                                help="replace configured DB; stop all users first")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = initialize()
        elif args.command == "health":
            result = health_check()
        elif args.command == "inspect":
            result = inspect_database()
        elif args.command == "backup":
            result = backup_database(args.destination, overwrite=args.overwrite)
        else:
            result = restore_database(args.source, DB_PATH,
                                      replace_existing=args.replace_existing)
        _emit(result)
        if args.command == "health" and not result.get("healthy"):
            return 1
        if args.command == "init" and not result.get("healthy"):
            return 1
        return 0
    except (OSError, sqlite3.Error, WorkflowDBError) as exc:
        print("workflow-db: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
