#!/usr/bin/env python3
"""Repeatable local HTTP/MCP load baseline for Phase 2.0.

This is a measurement harness, not a product scheduler change. It launches the
real MCP HTTP handler in-process so it can also record time waiting on the
existing global tool lock. Simulations still run through the real bounded
worker and local Mindustry executor.

    python tests/performance/run_phase2_load.py --rounds 3
    python tests/performance/run_phase2_load.py --rounds 3 --report out/_phase2load/run.json
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import statistics
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import mlog_mcp_http as http  # noqa: E402
import msch  # noqa: E402
import mlogsim  # noqa: E402


class TimedLock:
    """Drop-in context lock that records acquisition wait for this run."""

    def __init__(self):
        self._lock = threading.Lock()
        self._guard = threading.Lock()
        self.waits: list[float] = []

    def acquire(self, blocking=True, timeout=-1):
        start = time.perf_counter()
        if timeout == -1:
            acquired = self._lock.acquire(blocking)
        else:
            acquired = self._lock.acquire(blocking, timeout)
        elapsed = time.perf_counter() - start
        if acquired:
            with self._guard:
                self.waits.append(elapsed)
        return acquired

    def release(self):
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *_exc):
        self.release()


STATIC_LOGIC = "set counter 0\nop add counter counter 1\nprint counter\nend\n"
SIM_LOGIC = "set counter 0\nloop:\nop add counter counter 1\njump loop always 0 0\n"
GEN_LOGIC = "set value 1\nend\n"


def percentile(values: list[float], p: float):
    if not values:
        return None
    ordered = sorted(values)
    rank = (len(ordered) - 1) * p
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] * (high - rank) + ordered[high] * (rank - low)


def call_spec(concurrency: int, round_index: int, user: int, input_path: str):
    if concurrency <= 2:
        return "mlog_check", {"path": input_path, "level": "summary"}
    if user == 0 or (concurrency == 16 and user == 1):
        return "mlog_sim", {"logic": SIM_LOGIC, "processor": "micro",
                             "ticks": 240, "rt": 0.5}
    # Rotate inexpensive and artifact-producing MCP calls across user streams.
    light = [
        ("mlog_check", {"path": input_path, "level": "summary"}),
        ("mlog_ir", {"path": input_path}),
        ("mlog_values", {"path": input_path}),
        ("mlog_gen", {"logic": GEN_LOGIC, "allow_unsigned": True,
                       "name": "phase2-load-artifact"}),
    ]
    return light[(user + round_index) % len(light)]


def validate_response(body: bytes):
    result = {"valid_json": False, "artifact_valid": None, "sha256": hashlib.sha256(body).hexdigest()}
    try:
        envelope = json.loads(body.decode("utf-8"))
        result["valid_json"] = isinstance(envelope, dict) and "result" in envelope
        mcp_result = envelope.get("result", {})
        payload = mcp_result.get("content", [{}])[0].get("text", "")
        if mcp_result.get("isError"):
            result["tool_error"] = True
            result["tool_error_message"] = str(payload)[:500]
            return result
        tool_result = json.loads(payload) if isinstance(payload, str) else {}
        if "blueprint_base64" in tool_result:
            raw = base64.b64decode(tool_result["blueprint_base64"], validate=True)
            schematic = msch.parse_bytes(raw)
            result["artifact_valid"] = bool(schematic.logic_tiles())
    except Exception as exc:  # retained as evidence in the report
        result["validation_error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def run_one(base: str, barrier: threading.Barrier, user: int, name: str, args: dict):
    barrier.wait()
    start = time.perf_counter()
    request = {
        "jsonrpc": "2.0", "id": "%s-%d" % (name, user), "method": "tools/call",
        "params": {"name": name, "arguments": args},
    }
    raw = json.dumps(request, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + "/mcp", data=raw,
                                 headers={"Content-Type": "application/json"}, method="POST")
    status, body = None, b""
    error = None
    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            status = response.status
            body = response.read()
    except Exception as exc:
        error = "%s: %s" % (type(exc).__name__, exc)
    end = time.perf_counter()
    valid = validate_response(body) if body else {"valid_json": False, "artifact_valid": None}
    return {"user": user, "tool": name, "started": start, "ended": end,
            "latency_s": end - start, "http_status": status, "transport_error": error,
            **valid}


def run_wave(base: str, concurrency: int, round_index: int, input_path: str):
    barrier = threading.Barrier(concurrency + 1)
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = []
        for user in range(concurrency):
            name, args = call_spec(concurrency, round_index, user, input_path)
            futures.append(pool.submit(run_one, base, barrier, user, name, args))
        barrier.wait()
        rows = [future.result() for future in futures]
        for row in rows:
            row["concurrency"] = concurrency
            row["round"] = round_index + 1
        return rows


def summarize(rows: list[dict], waits: list[float], concurrency: int):
    latencies = [row["latency_s"] for row in rows]
    good = [row for row in rows if row.get("valid_json") and not row.get("tool_error")]
    expected_busy = [r for r in rows if r.get("tool_error") and "simulation_busy" in r.get("tool_error_message", "")]
    unexpected = [r for r in rows if (r.get("transport_error") or not r.get("valid_json")
                                      or (r.get("tool_error") and r not in expected_busy)
                                      or r.get("artifact_valid") is False)]
    duration = max((row["ended"] for row in rows), default=0) - min((row["started"] for row in rows), default=0)
    users = {}
    for row in rows:
        users.setdefault(str(row["user"]), []).append(row)
    rates = []
    user_stats = {}
    global_span = max((x["ended"] for x in rows), default=0) - min((x["started"] for x in rows), default=0)
    for user, items in users.items():
        span = max(x["ended"] for x in items) - min(x["started"] for x in items)
        successes = sum(bool(x.get("valid_json") and not x.get("tool_error")) for x in items)
        # Shared test-window throughput compares equal virtual clients over the
        # same interval; per-request latency remains available separately.
        rate = successes / global_span if global_span > 0 else 0
        rates.append(rate)
        user_stats[user] = {"requests": len(items), "successes": successes,
                            "throughput_rps": rate,
                            "p95_s": percentile([x["latency_s"] for x in items], .95)}
    fairness = (sum(rates) ** 2 / (len(rates) * sum(x * x for x in rates))) if rates and any(rates) else None
    sim_rows = [r for r in rows if r["tool"] == "mlog_sim"]
    completed_sim_rows = [r for r in sim_rows if not r.get("tool_error") and r.get("valid_json")]
    artifact_rows = [r for r in rows if r["tool"] == "mlog_gen"]
    return {
        "concurrency": concurrency, "requests": len(rows), "successes": len(good),
        "failures": len(rows) - len(good), "wall_s": duration,
        "simulation_backpressure_rejections": len(expected_busy),
        "unexpected_failures": len(unexpected),
        "throughput_rps": len(good) / duration if duration > 0 else 0,
        "latency_s": {"p50": percentile(latencies, .50), "p95": percentile(latencies, .95),
                      "p99": percentile(latencies, .99), "max": max(latencies, default=0)},
        "max_mcp_lock_wait_s": max(waits, default=0),
        "mean_mcp_lock_wait_s": statistics.fmean(waits) if waits else 0,
        "simulation": {"requests": len(sim_rows), "successes": len(completed_sim_rows),
                       "backpressure_rejections": len(sim_rows) - len(completed_sim_rows),
                       "p50_s": percentile([x["latency_s"] for x in completed_sim_rows], .50),
                       "p95_s": percentile([x["latency_s"] for x in completed_sim_rows], .95),
                       "max_s": max((x["latency_s"] for x in completed_sim_rows), default=0)},
        "artifacts": {"requests": len(artifact_rows),
                      "valid": sum(x.get("artifact_valid") is True for x in artifact_rows),
                      "invalid": sum(x.get("artifact_valid") is False for x in artifact_rows)},
        "jain_fairness_index": fairness, "users": user_stats,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--report", type=Path, default=ROOT / "out" / "_phase2load" / "baseline.json")
    parser.add_argument("--only", type=int, nargs="*", choices=[1, 2, 4, 8, 16])
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be at least 1")
    java, jar = mlogsim._default_java(), mlogsim._default_jar()
    if not Path(java).is_file() or not Path(jar).is_file():
        parser.error("local Java 21 and out/_server160.jar are required for simulation rows")

    input_dir = ROOT / "out" / "_phase2load"
    input_dir.mkdir(parents=True, exist_ok=True)
    input_file = input_dir / "static.mlog"
    input_file.write_text(STATIC_LOGIC, encoding="utf-8", newline="\n")
    input_path = input_file.relative_to(ROOT).as_posix()

    lock = TimedLock()
    http._LOCK = lock
    server = http.Server(("127.0.0.1", 0), http.Handler, quiet=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    levels = args.only or [1, 2, 4, 8, 16]
    summaries, all_rows = [], []
    started_utc = datetime.now(timezone.utc).isoformat()
    try:
        for concurrency in levels:
            lock.waits.clear()
            rows = []
            rounds = max(args.rounds, 5) if concurrency == 1 else args.rounds
            for round_index in range(rounds):
                rows.extend(run_wave(base, concurrency, round_index, input_path))
            summary = summarize(rows, list(lock.waits), concurrency)
            summary["rounds"] = rounds
            summaries.append(summary)
            all_rows.extend(rows)
            print("concurrency=%d requests=%d throughput=%.2f/s p95=%.3fs max-lock-wait=%.3fs sim-p95=%s"
                  % (concurrency, summary["requests"], summary["throughput_rps"],
                     summary["latency_s"]["p95"], summary["max_mcp_lock_wait_s"],
                     "n/a" if summary["simulation"]["p95_s"] is None else "%.3fs" % summary["simulation"]["p95_s"]),
                  flush=True)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    document = {
        "schema_version": 1, "started_utc": started_utc,
        "commit": __import__("subprocess").check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "environment": {"python": sys.version, "java": java, "jar": jar,
                        "jar_sha256": hashlib.sha256(Path(jar).read_bytes()).hexdigest(),
                        "protocol": "HTTP MCP /mcp, loopback, no auth"},
        "method": {"rounds": args.rounds, "simulation_ticks": 240, "simulation_rt": .5,
                   "lock_wait_metric": "observed acquisition wait on mlog_mcp_http._LOCK; simulations bypass this lock",
                   "fairness": "Jain index over successful requests per virtual client over the same test window; not authenticated multi-user policy"},
        "summary": summaries, "requests": all_rows,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("report=%s" % args.report)
    return 0 if all(row["unexpected_failures"] == 0 for row in summaries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
