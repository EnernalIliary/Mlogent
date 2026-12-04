#!/usr/bin/env python3
"""Read-only C2 runner for a deployed Mlogent HTTP MCP endpoint.

Set MLOG_MCP_URL and MLOG_MCP_TOKEN. This sends the frozen Calibration
development slice through legacy mlog_kb, compact Search, and evidence Read.
It records byte counts, latency, retrieval mode, index metadata, and evidence
readability; it never records queries, evidence text, answers, or credentials.
The default 2.1-second interval stays below the reader profile's 30 rpm quota.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SLICE = ROOT / "tests/kbruntime/final_answer_quality_slice_v1.jsonl"


class RemoteMCPError(RuntimeError):
    """Sanitized remote MCP failure."""


def normalize_mcp_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("MLOG_MCP_URL must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("MLOG_MCP_URL must not contain credentials, query, or fragment")
    path = parsed.path.rstrip("/")
    if path in ("", "/"):
        path = "/mcp"
    elif not path.endswith("/mcp"):
        raise ValueError("MLOG_MCP_URL path must be empty, /, or end in /mcp")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def decode_tool_result(reply: dict) -> dict:
    if not isinstance(reply, dict):
        raise RemoteMCPError("invalid JSON-RPC reply")
    if isinstance(reply.get("error"), dict):
        raise RemoteMCPError("JSON-RPC error code {}".format(reply["error"].get("code", "unknown")))
    result = reply.get("result")
    if not isinstance(result, dict):
        raise RemoteMCPError("JSON-RPC reply has no result")
    if result.get("isError"):
        raise RemoteMCPError("MCP tool returned isError")
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                value = json.loads(block.get("text", ""))
            except (TypeError, ValueError):
                raise RemoteMCPError("mlog_kb returned non-JSON text") from None
            if isinstance(value, dict):
                return value
    raise RemoteMCPError("mlog_kb reply has no JSON text result")


def evidence_reference(result: dict) -> tuple[str | None, dict]:
    citation = result.get("citation")
    if isinstance(citation, dict) and isinstance(citation.get("evidence_ref"), str):
        return citation["evidence_ref"], citation
    for hit in result.get("hits") or []:
        if isinstance(hit, dict) and isinstance(hit.get("evidence_ref"), str):
            return hit["evidence_ref"], hit
    return None, {}


def mode_issue(result: dict, expected: str | None) -> str | None:
    mode = result.get("mode")
    if expected and mode not in ("structured", expected):
        return "expected {}, got {}".format(expected, mode or "missing")
    if mode == "sparse":
        if result.get("degraded") is not True:
            return "sparse mode was not marked degraded"
        if result.get("degradation_reason") != "embedding_runtime_unavailable":
            return "sparse mode did not report embedding_runtime_unavailable"
    if mode == "hybrid" and result.get("degraded") is True:
        return "hybrid mode was unexpectedly marked degraded"
    return None


class HTTPMCPClient:
    def __init__(self, url: str, token: str, timeout: float, interval: float):
        self.url = normalize_mcp_url(url)
        if not token:
            raise ValueError("MLOG_MCP_TOKEN is required")
        self.token, self.timeout, self.interval = token, timeout, interval
        self.request_id = 0
        self.session_id = None
        self.last_tool_call = 0.0

    def post(self, payload: dict) -> tuple[dict, int, float]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {"Authorization": "Bearer " + self.token,
                   "Content-Type": "application/json", "Accept": "application/json"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        started = time.monotonic()
        try:
            with urlopen(Request(self.url, data=body, headers=headers, method="POST"),
                         timeout=self.timeout) as response:
                raw = response.read()
                self.session_id = response.headers.get("Mcp-Session-Id") or self.session_id
        except HTTPError as exc:
            raise RemoteMCPError("HTTP status {}".format(exc.code)) from None
        except URLError as exc:
            reason = getattr(exc, "reason", None)
            raise RemoteMCPError("HTTP transport failed ({})".format(
                type(reason).__name__ if reason is not None else "connection error")) from None
        elapsed = (time.monotonic() - started) * 1000
        if not raw:
            return {}, 0, elapsed
        try:
            reply = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RemoteMCPError("HTTP response was not JSON") from None
        if not isinstance(reply, dict):
            raise RemoteMCPError("HTTP response was not a JSON-RPC object")
        return reply, len(raw), elapsed

    def next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    def initialize(self) -> dict:
        rid = self.next_id()
        reply, _, _ = self.post({
            "jsonrpc": "2.0", "id": rid, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "mlogent-ecs-c2", "version": "1.0.0"}},
        })
        if reply.get("error") or not isinstance(reply.get("result"), dict):
            raise RemoteMCPError("MCP initialize failed")
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        return reply["result"]

    def tools_list(self) -> list[dict]:
        rid = self.next_id()
        reply, _, _ = self.post({"jsonrpc": "2.0", "id": rid, "method": "tools/list", "params": {}})
        tools = (reply.get("result") or {}).get("tools")
        if not isinstance(tools, list):
            raise RemoteMCPError("tools/list returned an invalid result")
        return tools

    def call_kb(self, arguments: dict) -> tuple[dict, int, float]:
        wait = self.interval - (time.monotonic() - self.last_tool_call)
        if self.last_tool_call and wait > 0:
            time.sleep(wait)
        rid = self.next_id()
        reply, size, elapsed = self.post({
            "jsonrpc": "2.0", "id": rid, "method": "tools/call",
            "params": {"name": "mlog_kb", "arguments": arguments},
        })
        self.last_tool_call = time.monotonic()
        if reply.get("id") != rid:
            raise RemoteMCPError("JSON-RPC response id mismatch")
        return decode_tool_result(reply), size, elapsed


def load_samples(path: Path, limit: int) -> tuple[list[dict], bytes]:
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError("Calibration slice is empty")
    for row in rows:
        if row.get("source_split") != "calibration" or row.get("validation_used") is not False:
            raise ValueError("only Calibration rows with validation_used=false are accepted")
        if not isinstance(row.get("sample_id"), str) or not isinstance(row.get("query"), str):
            raise ValueError("Calibration row is missing sample_id or query")
        digest = row.get("b2_corpus_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("Calibration row is missing its B2 corpus SHA-256")
    if len({row["b2_corpus_sha256"] for row in rows}) != 1:
        raise ValueError("Calibration rows do not share one B2 corpus snapshot")
    return rows[:limit], raw


def med(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def run(client: HTTPMCPClient, samples: list[dict], slice_bytes: bytes,
        expected_mode: str | None) -> dict:
    server = client.initialize()
    tools = client.tools_list()
    tool = next((item for item in tools if item.get("name") == "mlog_kb"), None)
    props = ((tool or {}).get("inputSchema") or {}).get("properties") or {}
    missing = {"action", "response_mode"} - set(props)
    if not tool or missing:
        raise RemoteMCPError("remote mlog_kb is missing Search/Read schema fields")

    rows, failures, modes = [], [], {}
    full_bytes = search_bytes = read_bytes = 0
    full_ms, search_ms, read_ms = [], [], []
    index_meta = None
    source_snapshot = None
    expected_corpus_sha256 = samples[0]["b2_corpus_sha256"]

    for sample in samples:
        sid, query = sample["sample_id"], sample["query"]
        try:
            legacy, n_full, t_full = client.call_kb({"query": query, "kind": "knowledge"})
            compact, n_search, t_search = client.call_kb({
                "query": query, "kind": "knowledge", "response_mode": "compact", "k": 3,
            })
        except RemoteMCPError as exc:
            failures.append({"sample_id": sid, "check": "search", "reason": str(exc)})
            continue
        full_bytes += n_full
        search_bytes += n_search
        full_ms.append(t_full)
        search_ms.append(t_search)

        mode = str(compact.get("mode") or "missing")
        modes[mode] = modes.get(mode, 0) + 1
        issue = mode_issue(compact, expected_mode)
        if issue:
            failures.append({"sample_id": sid, "check": "retrieval_mode", "reason": issue})
        if legacy.get("mode") != compact.get("mode"):
            failures.append({"sample_id": sid, "check": "legacy_compact_mode",
                             "reason": "legacy and compact modes differ"})

        snapshot = compact.get("snapshot") if isinstance(compact.get("snapshot"), dict) else {}
        index = snapshot.get("index") if isinstance(snapshot.get("index"), dict) else {}
        identity = {
            "corpus_sha256": snapshot.get("corpus_sha256"),
            "source_revision": snapshot.get("source_revision"),
            "source_worktree_dirty": snapshot.get("source_worktree_dirty"),
        }
        if source_snapshot is None:
            source_snapshot = identity
        elif identity != source_snapshot:
            failures.append({"sample_id": sid, "check": "snapshot_consistency",
                             "reason": "source snapshot changed during the remote run"})
        if identity["corpus_sha256"] != expected_corpus_sha256:
            failures.append({"sample_id": sid, "check": "b2_corpus_binding",
                             "reason": "remote source corpus does not match the frozen B2 slice"})
        if identity["source_worktree_dirty"] is True:
            failures.append({"sample_id": sid, "check": "source_worktree",
                             "reason": "remote source worktree is dirty"})
        if index_meta is None and index:
            index_meta = {key: index.get(key) for key in (
                "state", "corpus_sha256", "embedding_model", "embedding_dimensions",
                "schema_version", "chunker_version")}
        if mode != "structured" and index.get("state") != "available":
            failures.append({"sample_id": sid, "check": "active_index",
                             "reason": "indexed retrieval did not report an available index"})
        if mode != "structured" and index.get("corpus_sha256") != identity["corpus_sha256"]:
            failures.append({"sample_id": sid, "check": "index_corpus_binding",
                             "reason": "active index corpus does not match source snapshot"})
        try:
            dimensions = int(index.get("embedding_dimensions") or 0)
        except (TypeError, ValueError):
            dimensions = 0
        if mode != "structured" and (dimensions <= 0 or not index.get("embedding_model")):
            failures.append({"sample_id": sid, "check": "vector_metadata",
                             "reason": "index metadata lacks an embedding model or positive dimension"})

        ref, evidence = evidence_reference(compact)
        read_status, n_read, t_read = "not_attempted", 0, None
        read_path, line_range = evidence.get("path"), evidence.get("line_range")
        digest = evidence.get("content_sha256")
        if not ref:
            failures.append({"sample_id": sid, "check": "evidence_ref",
                             "reason": "compact search returned no evidence reference"})
        else:
            try:
                read, n_read, t_read = client.call_kb({"action": "read", "evidence_ref": ref})
                read_status = str(read.get("status") or "missing")
                if read_status != "ok":
                    failures.append({"sample_id": sid, "check": "evidence_read",
                                     "reason": "Read status was " + read_status})
                read_path = read.get("path") or read_path
                line_range = read.get("line_range") or line_range
                digest = read.get("content_sha256") or digest
                read_bytes += n_read
                if t_read is not None:
                    read_ms.append(t_read)
            except RemoteMCPError as exc:
                read_status = "error"
                failures.append({"sample_id": sid, "check": "evidence_read", "reason": str(exc)})

        rows.append({
            "sample_id": sid, "mode": mode, "status": compact.get("status"),
            "degraded": compact.get("degraded"),
            "degradation_reason": compact.get("degradation_reason"),
            "hit_count": len(compact.get("hits") or []),
            "index_state": index.get("state"),
            "embedding_model": index.get("embedding_model"),
            "embedding_dimensions": index.get("embedding_dimensions"),
            "read_status": read_status, "evidence_path": read_path,
            "line_range": line_range, "content_sha256": digest,
            "legacy_response_bytes": n_full, "compact_search_bytes": n_search,
            "read_response_bytes": n_read,
            "legacy_latency_ms": round(t_full, 2),
            "compact_search_latency_ms": round(t_search, 2),
            "read_latency_ms": round(t_read, 2) if t_read is not None else None,
        })

    if expected_mode and modes.get(expected_mode, 0) == 0:
        failures.append({"check": "expected_mode_exercised",
                         "reason": "no query exercised the expected retrieval mode"})
    compact_total = search_bytes + read_bytes
    savings = (full_bytes - compact_total) / full_bytes * 100 if full_bytes else None
    complete = len(rows) == len(samples)
    status = ("FAIL" if failures or not complete else
              "PASS" if len(samples) == 15 else "PARTIAL")
    return {
        "schema": "mlogent-remote-mcp-c2/v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "expected_mode": expected_mode,
        "expected_b2_corpus_sha256": expected_corpus_sha256,
        "observed_source_snapshot": source_snapshot,
        "scope": "real remote HTTP MCP retrieval only; no answer generation",
        "server": {"name": (server.get("serverInfo") or {}).get("name"),
                   "version": (server.get("serverInfo") or {}).get("version"),
                   "protocol_version": server.get("protocolVersion")},
        "slice": {
            "sha256": hashlib.sha256(slice_bytes).hexdigest(),
            "sample_count": len(samples),
            "sample_ids": [row["sample_id"] for row in samples],
            "sample_ids_sha256": hashlib.sha256(
                "\n".join(row["sample_id"] for row in samples).encode("utf-8")).hexdigest(),
            "source_split": "calibration", "validation_used": False,
        },
        "index_metadata": index_meta, "retrieval_modes": modes,
        "totals": {
            "legacy_full_response_bytes": full_bytes,
            "compact_search_response_bytes": search_bytes,
            "read_response_bytes": read_bytes,
            "compact_search_plus_read_bytes": compact_total,
            "byte_savings_percent": round(savings, 2) if savings is not None else None,
            "legacy_full_median_latency_ms": med(full_ms),
            "compact_search_median_latency_ms": med(search_ms),
            "read_median_latency_ms": med(read_ms),
            "readable_evidence_count": sum(row["read_status"] == "ok" for row in rows),
            "completed_sample_count": len(rows),
        },
        "limitations": [
            "embedding_dimensions is index metadata, not a vector-row completeness check.",
            "Sparse mode validates the SQLite FTS5 query path, not Dense/Hybrid availability.",
            "This runner does not generate or grade final answers; final-answer quality remains NOT_RUN.",
        ],
        "failures": failures, "rows": rows,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only remote ECS MCP Search → Read acceptance")
    parser.add_argument("--url", default=os.environ.get("MLOG_MCP_URL"))
    parser.add_argument("--slice", type=Path, default=DEFAULT_SLICE)
    parser.add_argument("--max-samples", type=int, default=15)
    parser.add_argument("--interval-seconds", type=float, default=2.1)
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--expected-mode", choices=("sparse", "hybrid", "dense", "keyword"))
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    token = os.environ.get("MLOG_MCP_TOKEN", "")
    if not args.url:
        parser.error("set MLOG_MCP_URL or pass --url")
    if not token:
        parser.error("set MLOG_MCP_TOKEN in the environment; do not put credentials on the command line")
    if not 1 <= args.max_samples <= 15:
        parser.error("--max-samples must be between 1 and 15")
    if args.interval_seconds < 2.0:
        parser.error("--interval-seconds must be at least 2.0 for the reader profile's 30 rpm quota")
    if args.timeout_seconds <= 0:
        parser.error("--timeout-seconds must be positive")
    try:
        samples, raw = load_samples(args.slice, args.max_samples)
        report = run(HTTPMCPClient(args.url, token, args.timeout_seconds, args.interval_seconds),
                     samples, raw, args.expected_mode)
    except (OSError, ValueError, RemoteMCPError) as exc:
        print("remote C2 acceptance failed: {}".format(exc), file=sys.stderr)
        return 1
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    return 0 if report["status"] in ("PASS", "PARTIAL") else 1


if __name__ == "__main__":
    raise SystemExit(main())
