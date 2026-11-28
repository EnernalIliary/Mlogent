#!/usr/bin/env python3
"""taskstate -- the progress a run keeps between turns (实施记录 §5 P1).

An agent that validates the same program three times pays for the compile, the
static pass and the simulation every time, and when it comes back after a failed
attempt it has no record of *where* it failed. This module keeps the existing
Task API. Before explicit import it uses the legacy JSON files. Import creates a
verified, application-read-only snapshot and copies rows into Workflow DB in one
transaction; afterward SQLite writes use revision CAS and an append-only event
row in that same transaction.

Legacy file backend
-------------------
Before import, the file backend continues using ``jobqueue.Store`` so existing
callers and explicit test paths retain the original JSON contract. A successful
import is recorded in Workflow DB; default calls then use SQLite, and this
module no longer writes to the original JSON source directory.

Why ``source_version`` is a content hash, not a counter
------------------------------------------------------
Progress is only meaningful for the source it was measured on.  A counter would
have to be incremented by every writer and would still not survive a shallow
clone or a file copied by hand; the hash of the text *is* the version, so
``record()`` can tell by itself that the program changed and the earlier
``completed_stages`` no longer describe it.  They move to ``stale_stages``
rather than disappearing: "we verified static on some other program" is a fact
worth keeping, just not one worth skipping work for.

Why the stage vocabulary is closed
----------------------------------
``mlog_eval._STAGE_ORDER`` is the same tuple.  A free-form stage name would let
two callers describe the same work differently and make ``resume()`` silently
skip nothing; a closed vocabulary turns that into a ValueError.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import functools
import inspect
import sqlite3
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SCHEMA = "mlog-task/v1"
#: Same order as ``mlog_eval._STAGE_ORDER``: the pipeline walks it forwards.
STAGES = ("compilation", "static", "simulation", "assertion", "scenario")


def default_dir() -> str:
    """Where task files live: ``$MLOG_TASK_DIR`` or ``out/tasks``.

    The override exists for tests and for a caller that sandboxes a run; the
    default stays under ``out/`` because a task is state, not source.
    """
    return os.environ.get("MLOG_TASK_DIR") or os.path.join(ROOT, "out", "tasks")
HISTORY_MAX = 24


class TaskConflict(RuntimeError):
    """A Task changed after the caller read the revision it is submitting."""

    def __init__(self, task_id: str, expected: int | None, actual: int | None):
        self.task_id, self.expected, self.actual = task_id, expected, actual
        super().__init__("task %s revision conflict: expected %s, found %s" %
                         (task_id, expected, actual))


TASKS_MAX = 64


class WorkflowTaskStore:
    """Task repository backed by Workflow DB with revision CAS and event rows."""

    def __init__(self, *, initialize: bool = False, allow_legacy: bool = False):
        import workflow_db as _db
        self.db = _db
        if initialize:
            if not _db.database_path().is_file():
                _db.initialize()
            else:
                try:
                    _db.validate_schema()
                except _db.WorkflowDBError:
                    _db.initialize()
        else:
            _db.validate_schema()
        self.path = str(_db.database_path())
        if not allow_legacy:
            self._require_legacy_import()

    def _require_legacy_import(self) -> None:
        source = str(Path(default_dir()).expanduser().resolve())
        with closing(self.db.connect(self.path, readonly=True, require_wal_mode=False)) as cx:
            row = cx.execute("SELECT 1 FROM task_imports WHERE source_path=? OR snapshot_path=?",
                             (source, source)).fetchone()
        if row is not None:
            return
        legacy = Path(source)
        if legacy.is_dir() and any(legacy.glob("*.json")):
            raise RuntimeError("legacy Task JSON exists but has not been imported; "
                               "run `python tools/taskstate.py migrate-json` first")

    def _connect(self):
        return self.db.connect(self.path)

    def _row_task(self, row):
        task = json.loads(row["payload_json"])
        task["revision"] = int(row["revision"])
        return task

    def load(self, task_id: str, *, include_archived: bool = False) -> dict | None:
        where = "task_id=?" if include_archived else "task_id=? AND archived_at IS NULL"
        with closing(self.db.connect(self.path, readonly=True, require_wal_mode=False)) as cx:
            row = cx.execute("SELECT revision,payload_json FROM tasks WHERE " + where,
                             (task_id,)).fetchone()
        return self._row_task(row) if row else None

    def ids(self, *, include_archived: bool = False) -> list[str]:
        where = "" if include_archived else "WHERE archived_at IS NULL"
        with closing(self.db.connect(self.path, readonly=True, require_wal_mode=False)) as cx:
            return [row[0] for row in cx.execute(
                "SELECT task_id FROM tasks " + where + " ORDER BY task_id")]

    def save(self, task: dict, *, expected_revision: int | None = None,
             event_type: str = "update") -> int:
        task_id = str(task.get("task_id") or task.get("id") or "")
        if not task_id:
            raise ValueError("task_id is required")
        if expected_revision is None and task.get("revision") is not None:
            expected_revision = int(task["revision"])
        with closing(self._connect()) as cx:
            cx.execute("BEGIN IMMEDIATE")
            try:
                row = cx.execute("SELECT revision,archived_at FROM tasks WHERE task_id=?",
                                 (task_id,)).fetchone()
                if row is None:
                    if expected_revision is not None:
                        raise TaskConflict(task_id, expected_revision, None)
                    revision = 1
                    self._insert(cx, task_id, task, revision, event_type)
                else:
                    actual, archived_at = int(row[0]), row[1]
                    if expected_revision is None:
                        if archived_at is None:
                            raise TaskConflict(task_id, None, actual)
                    elif actual != expected_revision or archived_at is not None:
                        raise TaskConflict(task_id, expected_revision, actual)
                    revision = actual + 1
                    self._update(cx, task_id, task, revision, actual, event_type)
                cx.execute("COMMIT")
            except BaseException:
                if cx.in_transaction:
                    cx.execute("ROLLBACK")
                raise
        task["revision"] = revision
        return revision

    @staticmethod
    def _payload(task: dict, revision: int) -> str:
        payload = dict(task)
        payload["revision"] = revision
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def _insert(self, cx, task_id: str, task: dict, revision: int, event_type: str) -> None:
        payload = self._payload(task, revision)
        cx.execute("""INSERT INTO tasks(task_id,revision,schema,source_version,source_sha256,
            created,updated,archived_at,payload_json) VALUES(?,?,?,?,?,?,?,NULL,?)""",
            (task_id, revision, task.get("schema") or SCHEMA, task.get("source_version"),
             task.get("source_sha256"), task.get("created") or _now(),
             task.get("updated") or _now(), payload))
        self._event(cx, task_id, revision, event_type, payload)

    def _update(self, cx, task_id: str, task: dict, revision: int,
                expected_revision: int, event_type: str) -> None:
        payload = self._payload(task, revision)
        changed = cx.execute("""UPDATE tasks SET revision=?,schema=?,source_version=?,source_sha256=?,
            created=?,updated=?,archived_at=NULL,payload_json=? WHERE task_id=? AND revision=?""",
            (revision, task.get("schema") or SCHEMA, task.get("source_version"),
             task.get("source_sha256"), task.get("created") or _now(),
             task.get("updated") or _now(), payload, task_id, expected_revision)).rowcount
        if changed != 1:
            actual = cx.execute("SELECT revision FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            raise TaskConflict(task_id, expected_revision, int(actual[0]) if actual else None)
        self._event(cx, task_id, revision, event_type, payload)

    @staticmethod
    def _event(cx, task_id: str, revision: int, event_type: str, payload: str) -> None:
        cx.execute("INSERT INTO task_events(task_id,revision,event_type,created_at,payload_json) "
                   "VALUES(?,?,?,?,?)", (task_id, revision, event_type, _now(), payload))

    def archive(self, task_ids: list[str]) -> list[str]:
        archived = []
        with closing(self._connect()) as cx:
            cx.execute("BEGIN IMMEDIATE")
            try:
                now = _now()
                for task_id in task_ids:
                    row = cx.execute("SELECT revision,payload_json FROM tasks "
                                     "WHERE task_id=? AND archived_at IS NULL", (task_id,)).fetchone()
                    if row is None:
                        continue
                    revision = int(row[0]) + 1
                    task = json.loads(row[1])
                    task["updated"] = now
                    payload = self._payload(task, revision)
                    cx.execute("UPDATE tasks SET revision=?,updated=?,archived_at=?,payload_json=? "
                               "WHERE task_id=? AND revision=? AND archived_at IS NULL",
                               (revision, now, now, payload, task_id, revision - 1))
                    self._event(cx, task_id, revision, "archive", payload)
                    archived.append(task_id)
                cx.execute("COMMIT")
            except BaseException:
                if cx.in_transaction:
                    cx.execute("ROLLBACK")
                raise
        return archived

    def prune(self, keep: int = TASKS_MAX) -> None:
        with closing(self.db.connect(self.path, readonly=True, require_wal_mode=False)) as cx:
            rows = cx.execute("SELECT task_id FROM tasks WHERE archived_at IS NULL "
                              "ORDER BY updated DESC,task_id DESC LIMIT -1 OFFSET ?",
                              (keep,)).fetchall()
        self.archive([row[0] for row in rows])


def _legacy_source_imported(path: str | os.PathLike) -> bool:
    import workflow_db as _db
    if not _db.database_path().is_file():
        return False
    try:
        with closing(_db.connect(readonly=True, require_wal_mode=False)) as cx:
            user_version = int(cx.execute("PRAGMA user_version").fetchone()[0])
            has_ledger = cx.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                    "AND name='schema_migrations'").fetchone() is not None
            max_version = (int(cx.execute("SELECT coalesce(max(version),0) FROM schema_migrations")
                               .fetchone()[0]) if has_ledger else 0)
            if max(user_version, max_version) < 2:
                return False
        _db.validate_schema()
        with closing(_db.connect(readonly=True, require_wal_mode=False)) as cx:
            normalized = str(Path(path).expanduser().resolve())
            return cx.execute("SELECT 1 FROM task_imports WHERE source_path=? OR snapshot_path=?",
                              (normalized, normalized)).fetchone() is not None
    except (OSError, sqlite3.Error, _db.WorkflowDBError) as exc:
        raise RuntimeError("Workflow DB cannot safely determine Task State backend") from exc


def _legacy_imported() -> bool:
    return _legacy_source_imported(default_dir())


def _sqlite_selected(path: str | None = None) -> bool:
    if path is not None:
        return False
    setting = os.environ.get("MLOG_TASK_BACKEND", "").strip().lower()
    if setting in ("json", "file"):
        if _legacy_imported():
            raise RuntimeError("Task JSON was already imported and is now a read-only snapshot; "
                               "remove MLOG_TASK_BACKEND=json")
        return False
    if setting == "sqlite":
        return True
    if setting:
        raise ValueError("MLOG_TASK_BACKEND must be 'json' or 'sqlite'")
    return _legacy_imported()


def _store(path: str | None = None):
    """Use JSON for explicit legacy paths; opt into DB after import or config."""
    if _sqlite_selected(path):
        return WorkflowTaskStore(initialize=os.environ.get("MLOG_TASK_BACKEND", "").lower()
                                 == "sqlite")
    import jobqueue as _q
    return _q.Store(path or default_dir())


def _ver(source: str | None) -> str | None:
    if source is None:
        return None
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:12]


def _source_sha256(source: str | None) -> str | None:
    if source is None:
        return None
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def new_id(source: str = "", target: str = "") -> str:
    """Content-addressed, like a job id: the same program gets the same task."""
    seed = "%s\0%s" % (source, target)
    return "ts-" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _validate_legacy_task(task: dict, task_id: str, filename: str) -> None:
    if task.get("task_id") != task_id or task.get("id") != task_id:
        raise ValueError("legacy task id does not match filename: %s" % filename)
    if task.get("schema") != SCHEMA:
        raise ValueError("unsupported legacy Task schema in %s" % filename)
    for key in ("completed_stages", "failed_stages", "stale_stages"):
        values = task.get(key, [])
        if not isinstance(values, list) or any(value not in STAGES for value in values):
            raise ValueError("invalid %s in legacy task %s" % (key, filename))
    if not isinstance(task.get("history", []), list):
        raise ValueError("invalid history in legacy task %s" % filename)
    digest = task.get("source_sha256")
    if digest is not None and (not isinstance(digest, str) or len(digest) != 64 or
                               any(ch not in "0123456789abcdef" for ch in digest.lower())):
        raise ValueError("invalid source_sha256 in legacy task %s" % filename)
    version = task.get("source_version")
    if digest and version and version != digest[:12]:
        raise ValueError("source hash fields disagree in legacy task %s" % filename)


def load(task_id: str, path: str | None = None, *, include_archived: bool = False) -> dict | None:
    st = _store(path)
    if isinstance(st, WorkflowTaskStore):
        return st.load(task_id, include_archived=include_archived)
    return st.load(task_id)


def ids(path: str | None = None, *, include_archived: bool = False) -> list:
    st = _store(path)
    if isinstance(st, WorkflowTaskStore):
        return st.ids(include_archived=include_archived)
    return st.ids()


def _prune(st, keep: int = TASKS_MAX) -> None:
    """Keep the newest *keep* task files.

    A task is state, not a record: an agent that names every run after its
    program would otherwise leave a directory that grows forever, and the old
    ones are the ones nobody is resuming.
    """
    if isinstance(st, WorkflowTaskStore):
        st.prune(keep)
        return
    rows = []
    for tid in st.ids():
        try:
            task = st.load(tid)
        except Exception:                    # noqa: BLE001 -- half-written file
            continue
        if task:
            rows.append((task.get("updated") or "", tid))
    if len(rows) <= keep:
        return
    rows.sort()
    for _updated, tid in rows[:-keep]:
        try:
            os.remove(st.file(tid))
        except OSError:
            pass


def _blank(task_id: str, target: str) -> dict:
    return {
        "schema": SCHEMA,
        # jobqueue.Store addresses a record by "id"; it always equals task_id,
        # which is the name 实施记录 §5 gives the field.
        "id": task_id,
        "task_id": task_id,
        "created": _now(),
        "updated": _now(),
        "target": target,
        "source_version": None,
        "source_sha256": None,
        "completed_stages": [],
        "failed_stages": [],
        "stale_stages": [],
        "current_hypothesis": "",
        "next_step": "",
        "last": None,
        "history": [],
    }


def begin(*, task_id: str | None = None, source: str | None = None,
          target: str = "7.0", hypothesis: str = "", next_step: str = "",
          path: str | None = None) -> dict:
    """Create the task, or open the existing one and (maybe) attach the source."""
    st = _store(path)
    tid = task_id or new_id(source or "", target)
    task = st.load(tid) or _blank(tid, target)
    if source is not None:
        _set_source(task, source)
    if hypothesis:
        task["current_hypothesis"] = hypothesis
    if next_step:
        task["next_step"] = next_step
    task["updated"] = _now()
    _save(st, task, "begin")
    _prune(st)
    return task


def _set_source(task: dict, source: str) -> bool:
    """Point the record at *source*; returns True when it actually changed.

    ``completed_stages`` belongs to ``source_version``: when the program is no
    longer the one those stages were measured on, the stages are kept but
    demoted to ``stale_stages``.  ``failed_stages`` stays -- a failure still
    says where the last attempt stopped -- but ``resume()`` reports it as
    something to re-check, not as a known-good skip.
    """
    ver = _ver(source)
    digest = _source_sha256(source)
    if task.get("source_version") == ver and task.get("source_sha256") in (None, digest):
        task["source_sha256"] = digest
        return False
    if task.get("completed_stages"):
        moved = list(task["completed_stages"])
        task["stale_stages"] = sorted(set(task.get("stale_stages") or []) | set(moved),
                                      key=STAGES.index)
        task["completed_stages"] = []
    task["source_version"] = ver
    task["source_sha256"] = digest
    return True


def _save(st, task: dict, event_type: str) -> None:
    if isinstance(st, WorkflowTaskStore):
        st.save(task, event_type=event_type)
    else:
        if _legacy_source_imported(st.path):
            raise RuntimeError("Task JSON was already imported and is now a read-only snapshot")
        st.save(task)


def record(task: dict, *, stage: str, ok: bool, failure_type: str | None = None,
           notes: str = "", source: str | None = None,
           hypothesis: str | None = None, next_step: str | None = None,
           path: str | None = None) -> dict:
    """Write one stage's outcome into *task* and save it.

    The write happens before the caller reports anything, for the same reason a
    job transition is written first: a run that dies between the result and the
    save would otherwise leave the next turn believing the stage never ran.
    """
    if stage not in STAGES:
        raise ValueError("stage must be one of %s, got %r" % (STAGES, stage))
    if source is not None:
        _set_source(task, source)
    hist = task.setdefault("history", [])
    hist.append({"at": _now(), "stage": stage, "ok": bool(ok),
                 "failure_type": failure_type, "source_version": task.get("source_version"),
                 "notes": (notes or "")[:300]})
    del hist[:-HISTORY_MAX]
    done = [s for s in task.get("completed_stages") or [] if s != stage]
    failed = [s for s in task.get("failed_stages") or [] if s != stage]
    if ok:
        done = [s for s in STAGES if s in (set(done) | {stage})]
        task["completed_stages"] = done
        task["failed_stages"] = failed
    else:
        task["completed_stages"] = done
        task["failed_stages"] = [s for s in STAGES if s in (set(failed) | {stage})]
    task["last"] = {"stage": stage, "ok": bool(ok), "failure_type": failure_type,
                    "notes": (notes or "")[:300], "at": _now()}
    if hypothesis is not None:
        task["current_hypothesis"] = hypothesis
    if next_step is not None:
        task["next_step"] = next_step
    task["updated"] = _now()
    _save(_store(path), task, "record")
    return task


def note(task_id: str, *, hypothesis: str | None = None, next_step: str | None = None,
         path: str | None = None) -> dict:
    """Record the two free-text fields without claiming a stage ran."""
    st = _store(path)
    task = st.load(task_id)
    if task is None:
        raise KeyError("no such task: %s" % task_id)
    if hypothesis is not None:
        task["current_hypothesis"] = hypothesis
    if next_step is not None:
        task["next_step"] = next_step
    task["updated"] = _now()
    _save(st, task, "note")
    return task


def resume(task_id: str, *, source: str | None = None, path: str | None = None) -> dict:
    """What this task already established and what it still has to do.

    ``next_stage`` is the first stage of the pipeline that is neither completed
    nor stale; ``recheck`` lists the stages that failed last time (a failure is
    never a skip).  ``stale`` is non-empty exactly when ``resume(source=...)``
    was given a program other than the one the record was measured on.
    """
    st = _store(path)
    task = st.load(task_id)
    if task is None:
        raise KeyError("no such task: %s" % task_id)
    changed = False
    if source is not None:
        old_sha256 = task.get("source_sha256")
        changed = _set_source(task, source)
        if changed or old_sha256 != task.get("source_sha256"):
            task["updated"] = _now()
            _save(st, task, "resume_source")
    done = set(task.get("completed_stages") or [])
    stale = set(task.get("stale_stages") or [])
    recheck = list(task.get("failed_stages") or [])
    # Continue from where the run stopped, not from the first gap: a task that
    # went static -> simulation has no reason to redo compilation, and a caller
    # that never compiles anything must not be told "compilation is next"
    # forever.  A failure outranks the frontier -- that is the stage to revisit.
    # Only *completed* stages advance the frontier: a stale stage was measured
    # on another program, so it is work to redo, not ground already covered.
    marks = [STAGES.index(s) for s in done if s in STAGES]
    frontier = (max(marks) + 1) if marks else 0
    after = STAGES[frontier] if frontier < len(STAGES) else None
    nxt = recheck[0] if recheck else after
    return {
        "task_id": task_id,
        "schema": task.get("schema"),
        "source_version": task.get("source_version"),
        "completed_stages": list(task.get("completed_stages") or []),
        "failed_stages": recheck,
        "stale_stages": [s for s in STAGES if s in stale],
        "next_stage": nxt,
        "recheck": recheck,
        "source_changed": changed,
        "current_hypothesis": task.get("current_hypothesis") or "",
        "next_step": task.get("next_step") or "",
        "last": task.get("last"),
        "hint": ("source changed since the completed stages were measured: "
                 "re-run them" if changed and stale else ""),
    }


def summary_of(task: dict | None) -> dict | None:
    """The small block an evaluation envelope carries (never the whole history)."""
    if not task:
        return None
    return {
        "task_id": task.get("task_id"),
        "source_version": task.get("source_version"),
        "completed_stages": list(task.get("completed_stages") or []),
        "failed_stages": list(task.get("failed_stages") or []),
        "stale_stages": list(task.get("stale_stages") or []),
        "next_step": task.get("next_step") or "",
    }


def clear(task_id: str | None = None, path: str | None = None) -> list:
    """Archive one task (or all of them); preserve the audit history."""
    st = _store(path)
    targets = [task_id] if task_id else st.ids()
    if isinstance(st, WorkflowTaskStore):
        return st.archive(targets)
    if _legacy_source_imported(st.path):
        raise RuntimeError("Task JSON was already imported and is now a read-only snapshot")
    gone = []
    for tid in targets:
        dest = st.file(tid)
        try:
            os.remove(dest)
            gone.append(tid)
        except FileNotFoundError:
            pass
    return gone


def migrate_json(path: str | None = None, snapshot_path: str | None = None) -> dict:
    """Import legacy JSON into Workflow DB while retaining a verified snapshot.

    Source files are read only. The import and its initial event rows commit in
    one Workflow DB transaction; on failure the JSON source remains untouched
    and the verified snapshot is retained for recovery/audit.
    """
    source = Path(path or default_dir()).expanduser().resolve()
    source_key = str(source)
    configured_source = Path(default_dir()).expanduser().resolve()
    if source != configured_source:
        raise ValueError("migration source must match configured MLOG_TASK_DIR (%s)" % configured_source)
    from mlog_resource_scheduler import ResourceRequest, SCHEDULER
    request = ResourceRequest(task_id="taskstate-json-import",
                              principal=os.environ.get("MLOG_PRINCIPAL", "local"),
                              resource_type="task_state", resource_id=source_key,
                              operation="write", timeout=90, queue_limit=64)
    with SCHEDULER.hold(request):
        st = WorkflowTaskStore(initialize=True, allow_legacy=True)
        with closing(st.db.connect(st.path, readonly=True, require_wal_mode=False)) as cx:
            existing = cx.execute("SELECT snapshot_path,snapshot_sha256,task_count "
                                  "FROM task_imports WHERE source_path=?",
                                  (source_key,)).fetchone()
        if existing:
            return {"source_path": source_key, "snapshot_path": existing[0],
                    "snapshot_sha256": existing[1], "task_count": int(existing[2]),
                    "already_imported": True}

        files = sorted(source.glob("*.json")) if source.is_dir() else []
        snapshot = Path(snapshot_path).expanduser().resolve() if snapshot_path else None
        if snapshot is None:
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            snapshot = source.parent / (source.name + ".snapshot-" + stamp + "-" + uuid.uuid4().hex[:8])
        try:
            snapshot.relative_to(source)
        except ValueError:
            pass
        else:
            raise ValueError("snapshot must be outside the legacy Task directory")
        if snapshot.exists():
            raise FileExistsError("snapshot target already exists: %s" % snapshot)
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        stage_dir = Path(tempfile.mkdtemp(prefix=".%s.snapshot-" % source.name,
                                          dir=str(snapshot.parent)))
        entries = []
        tasks = []
        try:
            for file_path in files:
                raw = file_path.read_bytes()
                task = json.loads(raw.decode("utf-8"))
                if not isinstance(task, dict):
                    raise ValueError("legacy task must be a JSON object: %s" % file_path.name)
                task_id = file_path.stem
                _validate_legacy_task(task, task_id, file_path.name)
                digest = hashlib.sha256(raw).hexdigest()
                snapshot_file = stage_dir / file_path.name
                shutil.copy2(file_path, snapshot_file)
                copied = snapshot_file.read_bytes()
                current = file_path.read_bytes()
                if hashlib.sha256(copied).hexdigest() != digest or hashlib.sha256(current).hexdigest() != digest:
                    raise RuntimeError("legacy task changed while creating snapshot: %s" % file_path.name)
                entries.append({"name": file_path.name, "sha256": digest, "size": len(raw)})
                tasks.append((task_id, task))
            latest_files = sorted(source.glob("*.json")) if source.is_dir() else []
            if [p.name for p in latest_files] != [p.name for p in files]:
                raise RuntimeError("legacy Task directory changed while creating snapshot")
            for file_path, entry in zip(latest_files, entries):
                if hashlib.sha256(file_path.read_bytes()).hexdigest() != entry["sha256"]:
                    raise RuntimeError("legacy task changed while creating snapshot: %s" % file_path.name)
            snapshot_digest = hashlib.sha256(json.dumps(
                entries, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            manifest = {"format": "mlog-task-snapshot/v1", "source_path": source_key,
                        "snapshot_sha256": snapshot_digest, "task_count": len(entries),
                        "files": entries, "read_only_by_application": True}
            (stage_dir / "SNAPSHOT.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(stage_dir, snapshot)
        except BaseException:
            shutil.rmtree(stage_dir, ignore_errors=True)
            raise

        with closing(st._connect()) as cx:
            cx.execute("BEGIN IMMEDIATE")
            try:
                # Another importer may have completed while this process was
                # preparing the snapshot. Do not import the same source twice.
                prior = cx.execute("SELECT snapshot_path,snapshot_sha256,task_count "
                                   "FROM task_imports WHERE source_path=?",
                                   (source_key,)).fetchone()
                if prior:
                    cx.execute("ROLLBACK")
                    return {"source_path": source_key, "snapshot_path": prior[0],
                            "snapshot_sha256": prior[1], "task_count": int(prior[2]),
                            "already_imported": True}
                for task_id, task in tasks:
                    prior_task = cx.execute("SELECT revision FROM tasks WHERE task_id=?",
                                            (task_id,)).fetchone()
                    if prior_task:
                        raise TaskConflict(task_id, None, int(prior_task[0]))
                    task["task_id"] = task_id
                    task["revision"] = 1
                    task.setdefault("source_sha256", None)
                    st._insert(cx, task_id, task, 1, "legacy_import")
                cx.execute("INSERT INTO task_imports(source_path,snapshot_path,snapshot_sha256,"
                           "task_count,imported_at) VALUES(?,?,?,?,?)",
                    (source_key, str(snapshot), snapshot_digest, len(tasks), _now()))
                cx.execute("COMMIT")
            except BaseException:
                if cx.in_transaction:
                    cx.execute("ROLLBACK")
                raise
        return {"source_path": source_key, "snapshot_path": str(snapshot),
                "snapshot_sha256": snapshot_digest, "task_count": len(tasks),
                "already_imported": False}


def _guard_store(fn):
    """Serialize one short Task mutation; DB revision CAS remains authoritative."""
    @functools.wraps(fn)
    def guarded(*args, **kwargs):
        from mlog_resource_scheduler import ResourceRequest, SCHEDULER
        bound = inspect.signature(fn).bind_partial(*args, **kwargs).arguments
        store = os.path.abspath(bound.get("path") or default_dir())
        if _sqlite_selected(bound.get("path")):
            import workflow_db as _db
            store = str(_db.database_path())
        task = bound.get("task")
        task_id = (bound.get("task_id") or
                   (task.get("task_id") if isinstance(task, dict) else None) or
                   "task-state-" + uuid.uuid4().hex)
        request = ResourceRequest(task_id=task_id,
                                  principal=os.environ.get("MLOG_PRINCIPAL", "local"),
                                  resource_type="task_state", resource_id=store,
                                  operation="write", timeout=10, queue_limit=64)
        with SCHEDULER.hold(request):
            return fn(*args, **kwargs)
    return guarded


# Keep the lease around each individual file update, never around a full
# compile/simulation pipeline that calls record() between stages.
begin = _guard_store(begin)
record = _guard_store(record)
note = _guard_store(note)
resume = _guard_store(resume)
clear = _guard_store(clear)


# ------------------------------------------------------------------- CLI

def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def main(argv=None) -> int:
    import argparse
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "list"
    rest = args[1:]
    if cmd == "list":
        rows = []
        for tid in ids():
            try:
                task = load(tid)
            except Exception:                # noqa: BLE001 -- half-written file
                continue
            if not task:
                continue
            rows.append({"task_id": tid, "source_version": task.get("source_version"),
                         "completed": "".join(s[0] for s in task.get("completed_stages") or []),
                         "failed": "".join(s[0] for s in task.get("failed_stages") or []),
                         "updated": task.get("updated")})
        _print({"dir": default_dir(), "count": len(rows), "tasks": rows})
        return 0
    if cmd == "show":
        task = load(rest[0]) if rest else None
        if task is None:
            print("no such task: %s" % (rest[0] if rest else ""), file=sys.stderr)
            return 2
        _print(task)
        return 0
    if cmd == "resume":
        if not rest:
            print("usage: taskstate.py resume <task_id> [--source FILE]", file=sys.stderr)
            return 2
        src = None
        if "--source" in rest:
            with open(rest[rest.index("--source") + 1], encoding="utf-8") as fh:
                src = fh.read()
        _print(resume(rest[0], source=src))
        return 0
    if cmd == "clear":
        _print({"removed": clear(rest[0] if rest else None)})
        return 0
    if cmd == "selftest":
        return selftest()
    if cmd == "migrate-json":
        parser = argparse.ArgumentParser(prog="taskstate.py migrate-json")
        parser.add_argument("--from", dest="source", default=None,
                            help="legacy JSON directory (default: MLOG_TASK_DIR/out/tasks)")
        parser.add_argument("--snapshot", default=None,
                            help="snapshot directory (default: adjacent timestamped directory)")
        opts = parser.parse_args(rest)
        _print(migrate_json(opts.source, opts.snapshot))
        return 0
    print("usage: taskstate.py [list|show|resume|clear|selftest|migrate-json]", file=sys.stderr)
    return 2


def selftest() -> int:
    """In-process exercise of the record semantics (the gate runs this)."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="mlog-task-")
    os.environ["MLOG_TASK_DIR"] = tmp
    fails = []

    def check(name, cond):
        if not cond:
            fails.append(name)

    a = begin(source="print 1", path=tmp)
    check("id is content addressed", a["task_id"].startswith("ts-"))
    check("fresh task has nothing done", a["completed_stages"] == [])

    record(a, stage="static", ok=True, source="print 1", path=tmp)
    r = resume(a["task_id"], path=tmp)
    check("static completed", r["completed_stages"] == ["static"])
    check("next is simulation", r["next_stage"] == "simulation")

    record(a, stage="simulation", ok=False, failure_type="runtime_error",
           next_step="check the jump target", source="print 1", path=tmp)
    r = resume(a["task_id"], path=tmp)
    check("failure recorded", r["failed_stages"] == ["simulation"])
    check("failure is rechecked first", r["next_stage"] == "simulation")
    check("next_step survives", r["next_step"] == "check the jump target")

    record(a, stage="simulation", ok=True, source="print 1", path=tmp)
    r = resume(a["task_id"], path=tmp)
    check("retry clears the failure", r["failed_stages"] == [])
    check("progress advances", r["next_stage"] == "compilation"
          or r["next_stage"] == "assertion")

    r2 = resume(a["task_id"], source="print 2", path=tmp)
    check("changed source demotes progress", r2["stale_stages"] == ["static", "simulation"])
    check("changed source empties completed", r2["completed_stages"] == [])
    check("changed source is flagged", r2["hint"] != "")

    check("unknown stage rejected", _raises(lambda: record(a, stage="lint", ok=True),
                                            ValueError))
    check("resume of a missing task raises", _raises(lambda: resume("ts-nope", path=tmp),
                                                     KeyError))
    check("clear removes the file", clear(a["task_id"], path=tmp) == [a["task_id"]])
    check("after clear there is nothing", load(a["task_id"], path=tmp) is None)
    b = begin(source="print 3", path=tmp)
    check("positional clear uses the correct store lock",
          clear(b["task_id"], tmp) == [b["task_id"]])
    check("summary_of(None) is None", summary_of(None) is None)

    for name in fails:
        print("FAIL %s" % name)
    print("%d checks, %d failure(s)" % (16, len(fails)))
    return 0 if not fails else 1


def _raises(fn, exc) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception:                        # noqa: BLE001
        return False
    return False


if __name__ == "__main__":
    raise SystemExit(main())
