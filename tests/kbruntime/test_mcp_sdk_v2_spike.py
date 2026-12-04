"""C0.1 protocol/adapter checks; run only with the isolated SDK v2 lock."""
from __future__ import annotations

import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "kbruntime" / "mcp_sdk_v2_spike.py"
TMP = tempfile.TemporaryDirectory(prefix="mlogent-mcp-sdk-v2-")
os.environ.setdefault("MLOG_RESOURCE_DB", str(Path(TMP.name) / "scheduler.sqlite3"))
users_file = Path(TMP.name) / "users.json"
users_file.write_text(json.dumps({
    "static_profile": "reader",
    "profiles": {"reader": {"rpm": 300, "tools": [
        "mlog_doctor", "mlog_check", "mlog_ir", "mlog_values", "mlog_kb",
        "mlog_fidelity", "mlog_fetch",
    ]}},
}), encoding="utf-8")
os.environ["MLOG_USERS_FILE"] = str(users_file)
sys.path.insert(0, str(ROOT / "tests" / "kbruntime"))

import mcp_sdk_v2_spike as spike
import mlog_acl
import mlog_mcp
import mlog_resource_scheduler as scheduler
from mcp.types import CancelledNotificationParams


def rpc(method, request_id=None, params=None):
    body = {"jsonrpc": "2.0", "method": method}
    if request_id is not None:
        body["id"] = request_id
    if params is not None:
        body["params"] = params
    return body


class McpSdkV2Spike(unittest.TestCase):
    def _stdio(self, process, request):
        process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
        process.stdin.flush()
        ready, _, _ = select.select([process.stdout], [], [], 15)
        self.assertTrue(ready, "SDK stdio request timed out")
        return json.loads(process.stdout.readline())

    def _http(self, port, request, protocol="2025-03-26"):
        req = Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(request, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                     "Mcp-Protocol-Version": protocol},
        )
        with urlopen(req, timeout=15) as response:
            return json.loads(response.read()), response.headers

    def test_stdio_search_read_and_legacy_full_shape(self):
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT), "stdio"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            env=os.environ.copy(),
        )
        try:
            initialized = self._stdio(process, rpc("initialize", 1, {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "legacy-shape-probe", "version": "1"},
            }))
            self.assertEqual(initialized["result"]["protocolVersion"], "2025-03-26")
            process.stdin.write(json.dumps(rpc("notifications/initialized")) + "\n")
            process.stdin.flush()
            catalog = self._stdio(process, rpc("tools/list", 2))
            tools = catalog["result"]["tools"]
            self.assertEqual([tool["name"] for tool in tools], ["mlog_kb"])
            schema = tools[0]["inputSchema"]
            self.assertIn("query", schema["required"])
            self.assertIn("k", schema["properties"])

            full = self._stdio(process, rpc("tools/call", 3, {
                "name": "mlog_kb", "arguments": {"query": "duo range"},
            }))
            old_result = json.loads(full["result"]["content"][0]["text"])
            self.assertEqual(old_result["status"], "found")
            self.assertEqual(old_result["field"], "range")
            self.assertEqual(old_result["value"], 160)
            self.assertEqual(old_result, mlog_mcp._queries.knowledge({"query": "duo range"}))
            self.assertNotIn("structuredContent", full["result"])

            compact = self._stdio(process, rpc("tools/call", 4, {
                "name": "mlog_kb", "arguments": {
                    "query": "LogicBlock instructionsPerTick", "response_mode": "compact",
                },
            }))
            result = json.loads(compact["result"]["content"][0]["text"])
            self.assertEqual(result["schema"], "mlog-kb-compact/v1")
            ref = result["hits"][0]["evidence_ref"]
            template = self._stdio(process, rpc("resources/templates/list", 5))
            self.assertEqual(template["result"]["resourceTemplates"][0]["uriTemplate"],
                             "knowledge://evidence/{evidence_ref}")
            read = self._stdio(process, rpc("resources/read", 6, {
                "uri": f"knowledge://evidence/{ref}",
            }))
            evidence = json.loads(read["result"]["contents"][0]["text"])
            self.assertEqual(evidence["status"], "ok")
            self.assertIn("instructionsPerTick", evidence["text"])
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.returncode:
                self.fail(process.stderr.read()[-3000:])
            process.stdout.close()
            process.stderr.close()

    def test_streamable_http_negotiates_old_protocol_and_keeps_search_read(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT), "http", "--port", str(port)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            env=os.environ.copy(),
        )
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                try:
                    with urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                        self.assertEqual(json.loads(response.read())["status"], "ok")
                    break
                except OSError:
                    if process.poll() is not None:
                        self.fail(process.stderr.read()[-3000:])
                    time.sleep(0.1)
            else:
                self.fail("SDK HTTP server did not become ready")

            initialized, _headers = self._http(port, rpc("initialize", 1, {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "legacy-http-probe", "version": "1"},
            }))
            self.assertEqual(initialized["result"]["protocolVersion"], "2025-03-26")
            catalog, _headers = self._http(port, rpc("tools/list", 2))
            self.assertEqual([tool["name"] for tool in catalog["result"]["tools"]], ["mlog_kb"])
            search, _headers = self._http(port, rpc("tools/call", 3, {
                "name": "mlog_kb", "arguments": {
                    "query": "LogicBlock instructionsPerTick", "response_mode": "compact",
                },
            }))
            result = json.loads(search["result"]["content"][0]["text"])
            read, _headers = self._http(port, rpc("resources/read", 4, {
                "uri": f"knowledge://evidence/{result['hits'][0]['evidence_ref']}",
            }))
            evidence = json.loads(read["result"]["contents"][0]["text"])
            self.assertEqual(evidence["status"], "ok")
            self.assertIn("instructionsPerTick", evidence["text"])
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            process.stdout.close()
            process.stderr.close()

    def test_reader_acl_and_cancel_bridge_use_existing_mlogent_boundaries(self):
        self.assertTrue(mlog_acl.allows("reader", "mlog_kb"))
        denied_status, denied = spike.profiles.dispatch(
            rpc("tools/call", 99, {"name": "mlog_sim", "arguments": {"mlog": "end"}}),
            profile="reader", principal=spike.PRINCIPAL,
        )
        self.assertEqual(denied_status, 200)
        self.assertTrue(denied["result"]["isError"])
        self.assertIn("没有", denied["result"]["content"][0]["text"])

        requests = scheduler.requests_for_tool(
            "mlog_kb", {}, task_id="spike-cancel-77", principal=spike.PRINCIPAL,
        )
        ready = __import__("threading").Event()
        token_box = []

        def hold_lease():
            with scheduler.SCHEDULER.hold_many(requests):
                token_box.append(scheduler.current_cancellation_token())
                ready.set()
                token_box[0].wait(timeout=5)

        thread = __import__("threading").Thread(target=hold_lease, daemon=True)
        thread.start()
        self.assertTrue(ready.wait(5))
        params = CancelledNotificationParams(requestId="spike-cancel-77")
        import anyio
        anyio.run(spike._cancelled, None, params)
        self.assertTrue(token_box[0].wait(timeout=3), "scheduler cancellation token was not signalled")
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())

    def test_15_sample_transport_performance_and_parallel_reads(self):
        rows = [json.loads(line) for line in
                (ROOT / "tests/kbruntime/final_answer_quality_slice_v1.jsonl")
                .read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 15)

        legacy_bytes = 0
        legacy_ms = []
        for index, row in enumerate(rows, 100):
            replies = []
            start = time.perf_counter()
            mlog_mcp.handle(rpc("tools/call", index, {
                "name": "mlog_kb", "arguments": {"query": row["query"]},
            }), emit=replies.append)
            legacy_ms.append((time.perf_counter() - start) * 1000)
            legacy_bytes += len(json.dumps(replies[0], ensure_ascii=False).encode("utf-8")) + 1

        # Reuse actual stdio transport; process startup is reported separately
        # from the warm per-request latency distribution.
        stdio_started = time.perf_counter()
        stdio = subprocess.Popen(
            [sys.executable, str(SCRIPT), "stdio"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            env=os.environ.copy(),
        )
        stdio_startup_ms = None
        stdio_search_read_bytes = 0
        stdio_search_bytes = 0
        stdio_read_bytes = 0
        stdio_search_ms, stdio_read_ms = [], []
        try:
            initialized = self._stdio(stdio, rpc("initialize", 1, {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "perf-probe", "version": "1"},
            }))
            stdio_startup_ms = (time.perf_counter() - stdio_started) * 1000
            self.assertEqual(initialized["result"]["protocolVersion"], "2025-03-26")
            stdio.stdin.write(json.dumps(rpc("notifications/initialized")) + "\n")
            stdio.stdin.flush()
            for index, row in enumerate(rows, 200):
                start = time.perf_counter()
                reply = self._stdio(stdio, rpc("tools/call", index, {
                    "name": "mlog_kb", "arguments": {
                        "query": row["query"], "response_mode": "compact",
                    },
                }))
                stdio_search_ms.append((time.perf_counter() - start) * 1000)
                response_size = len(json.dumps(
                    reply, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1
                stdio_search_read_bytes += response_size
                stdio_search_bytes += response_size
                result = json.loads(reply["result"]["content"][0]["text"])
                refs = [hit.get("evidence_ref") for hit in result.get("hits", [])
                        if hit.get("evidence_ref")]
                if not refs:
                    continue
                start = time.perf_counter()
                read = self._stdio(stdio, rpc("resources/read", index + 1000, {
                    "uri": f"knowledge://evidence/{refs[0]}",
                }))
                stdio_read_ms.append((time.perf_counter() - start) * 1000)
                response_size = len(json.dumps(
                    read, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1
                stdio_search_read_bytes += response_size
                stdio_read_bytes += response_size
                evidence = json.loads(read["result"]["contents"][0]["text"])
                self.assertEqual(evidence["status"], "ok")
        finally:
            stdio.stdin.close()
            try:
                stdio.wait(timeout=10)
            except subprocess.TimeoutExpired:
                stdio.kill()
                stdio.wait(timeout=5)
            stdio.stdout.close()
            stdio.stderr.close()
        self.assertEqual(len(stdio_read_ms), 15)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        http_started = time.perf_counter()
        http = subprocess.Popen(
            [sys.executable, str(SCRIPT), "http", "--port", str(port)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            env=os.environ.copy(),
        )
        http_search_read_bytes = 0
        http_search_bytes = 0
        http_read_bytes = 0
        http_search_ms, http_read_ms = [], []

        def post_http(request):
            req = Request(f"http://127.0.0.1:{port}/mcp",
                          data=json.dumps(request, ensure_ascii=False).encode("utf-8"),
                          headers={"Content-Type": "application/json",
                                   "Accept": "application/json, text/event-stream",
                                   "Mcp-Protocol-Version": "2025-03-26"})
            with urlopen(req, timeout=15) as response:
                raw = response.read()
                return (json.loads(raw) if raw else None), len(raw)

        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    with urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                        self.assertEqual(json.loads(response.read())["status"], "ok")
                    break
                except OSError:
                    if http.poll() is not None or time.monotonic() >= deadline:
                        self.fail("SDK HTTP server did not become ready")
                    time.sleep(0.1)
            http_startup_ms = (time.perf_counter() - http_started) * 1000
            init, _ = post_http(rpc("initialize", 1, {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "perf-probe", "version": "1"},
            }))
            self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
            post_http(rpc("notifications/initialized"))
            for index, row in enumerate(rows, 300):
                start = time.perf_counter()
                reply, size = post_http(rpc("tools/call", index, {
                    "name": "mlog_kb", "arguments": {
                        "query": row["query"], "response_mode": "compact",
                    },
                }))
                http_search_ms.append((time.perf_counter() - start) * 1000)
                http_search_read_bytes += size
                http_search_bytes += size
                result = json.loads(reply["result"]["content"][0]["text"])
                refs = [hit.get("evidence_ref") for hit in result.get("hits", [])
                        if hit.get("evidence_ref")]
                if not refs:
                    continue
                start = time.perf_counter()
                read, size = post_http(rpc("resources/read", index + 1000, {
                    "uri": f"knowledge://evidence/{refs[0]}",
                }))
                http_read_ms.append((time.perf_counter() - start) * 1000)
                http_search_read_bytes += size
                http_read_bytes += size
                evidence = json.loads(read["result"]["contents"][0]["text"])
                self.assertEqual(evidence["status"], "ok")

            # Exercise four simultaneous readers against the SDK transport and
            # the same Mlogent scheduler/ACL boundary.
            with ThreadPoolExecutor(max_workers=4) as pool:
                parallel = list(pool.map(lambda number: post_http(rpc(
                    "tools/call", 500 + number, {"name": "mlog_kb", "arguments": {
                        "query": "LogicBlock instructionsPerTick", "response_mode": "compact",
                    }},
                )), range(4)))
            self.assertEqual(len(parallel), 4)
            self.assertTrue(all(result and result.get("result") for result, _size in parallel))
        finally:
            if http.poll() is None:
                http.terminate()
                http.wait(timeout=10)
            http.stdout.close()
            http.stderr.close()
        self.assertEqual(len(http_read_ms), 15)

        print("mcp_sdk_v2_spike_metrics " + json.dumps({
            "sample_count": 15,
            "stdio": {"startup_ms": round(stdio_startup_ms or 0, 2),
                      "legacy_full_response_bytes": legacy_bytes,
                      "search_response_bytes": stdio_search_bytes,
                      "read_response_bytes": stdio_read_bytes,
                      "search_plus_read_response_bytes": stdio_search_read_bytes,
                      "legacy_handler_median_ms": round(median(legacy_ms), 2),
                      "search_median_ms": round(median(stdio_search_ms), 2),
                      "read_median_ms": round(median(stdio_read_ms), 2),
                      "successful_reads": len(stdio_read_ms)},
            "streamable_http": {"startup_ms": round(http_startup_ms, 2),
                                "legacy_full_response_bytes": legacy_bytes - 15,
                                "search_response_bytes": http_search_bytes,
                                "read_response_bytes": http_read_bytes,
                                "search_plus_read_response_bytes": http_search_read_bytes,
                                "legacy_handler_median_ms": round(median(legacy_ms), 2),
                                "search_median_ms": round(median(http_search_ms), 2),
                                "read_median_ms": round(median(http_read_ms), 2),
                                "successful_reads": len(http_read_ms),
                                "parallel_four_requests": "passed"},
        }, separators=(",", ":")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
