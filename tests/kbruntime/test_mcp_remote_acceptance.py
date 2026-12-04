from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "kbruntime"))
import run_mcp_remote_acceptance as remote


class RemoteAcceptanceHelpersTest(unittest.TestCase):
    def test_normalize_mcp_url_adds_endpoint_path(self):
        self.assertEqual(remote.normalize_mcp_url("https://example.test"),
                         "https://example.test/mcp")
        self.assertEqual(remote.normalize_mcp_url("https://example.test/mcp/"),
                         "https://example.test/mcp")

    def test_normalize_mcp_url_rejects_embedded_credentials(self):
        with self.assertRaises(ValueError):
            remote.normalize_mcp_url("https://user:secret@example.test/mcp")

    def test_plain_http_requires_explicit_loopback_allowance(self):
        for url in ("http://example.test/mcp", "http://127.0.0.1/mcp",
                    "http://[::1]/mcp", "http://localhost/mcp"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                remote.normalize_mcp_url(url)
        self.assertEqual(remote.normalize_mcp_url(
            "http://127.0.0.1:8123", allow_loopback_http=True),
            "http://127.0.0.1:8123/mcp")
        self.assertEqual(remote.normalize_mcp_url(
            "http://[::1]:8123/mcp", allow_loopback_http=True),
            "http://[::1]:8123/mcp")
        with self.assertRaisesRegex(ValueError, "HTTPS outside loopback"):
            remote.normalize_mcp_url("http://127.0.0.2.evil/mcp", allow_loopback_http=True)

    def test_bearer_auth_redirect_handler_refuses_redirects(self):
        client = remote.HTTPMCPClient("https://example.test", "test-secret", 2, 0)
        handlers = [handler for handler in client.opener.handlers
                    if isinstance(handler, remote._NoRedirectHandler)]
        self.assertEqual(len(handlers), 1)
        # Returning None makes urllib surface the redirect as an HTTP error; it
        # never constructs a second request carrying the Authorization header.
        self.assertIsNone(handlers[0].redirect_request(
            None, None, 302, "Found", {}, "https://other.example/mcp"))

    def test_post_advertises_both_streamable_http_response_types(self):
        class FakeResponse:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return b'{"jsonrpc":"2.0","id":1,"result":{}}'

        class CaptureOpener:
            request = None

            def open(self, request, timeout):
                self.request = request
                return FakeResponse()

        client = remote.HTTPMCPClient("https://example.test", "test-secret", 2, 0)
        capture = CaptureOpener()
        client.opener = capture
        client.post({"jsonrpc": "2.0", "id": 1})
        self.assertEqual(capture.request.get_header("Accept"),
                         "application/json, text/event-stream")

    def test_decode_tool_result_parses_json_text(self):
        payload = {"mode": "sparse", "hits": []}
        reply = {"result": {"isError": False, "content": [
            {"type": "text", "text": json.dumps(payload)},
        ]}}
        self.assertEqual(remote.decode_tool_result(reply), payload)

    def test_decode_tool_result_reports_rpc_error_without_echoing_body(self):
        with self.assertRaisesRegex(remote.RemoteMCPError, "32002"):
            remote.decode_tool_result({"error": {"code": -32002, "message": "rate limited"}})

    def test_evidence_reference_accepts_hit_or_structured_citation(self):
        ref, item = remote.evidence_reference({
            "hits": [{"evidence_ref": "ref-hit", "path": "knowledge/a.md"}],
        })
        self.assertEqual(ref, "ref-hit")
        self.assertEqual(item["path"], "knowledge/a.md")
        ref, item = remote.evidence_reference({
            "citation": {"evidence_ref": "ref-structured", "selector": "id=duo"},
        })
        self.assertEqual(ref, "ref-structured")
        self.assertEqual(item["selector"], "id=duo")

    def test_sparse_mode_requires_explicit_degradation_reason(self):
        result = {"mode": "sparse", "degraded": True,
                  "degradation_reason": "embedding_runtime_unavailable"}
        self.assertIsNone(remote.mode_issue(result, "sparse"))
        result["degradation_reason"] = None
        self.assertIn("embedding_runtime_unavailable", remote.mode_issue(result, None))

    def test_sparse_is_required_when_expected_mode_is_omitted(self):
        for mode in ("keyword", "hybrid"):
            with self.subTest(mode=mode):
                self.assertIn("expected sparse, got {}".format(mode),
                              remote.mode_issue({"mode": mode}, None))
        self.assertEqual(remote.build_parser().parse_args(["--url", "https://example.test"])
                         .expected_mode, "sparse")

    def test_structured_mode_is_allowed_but_cannot_be_the_only_mode(self):
        result = {"mode": "structured", "degraded": False}
        self.assertIsNone(remote.mode_issue(result, "sparse"))
        class StructuredOnlyClient:
            def initialize(self):
                return {"serverInfo": {"name": "test", "version": "1"},
                        "protocolVersion": "2025-03-26"}

            def tools_list(self):
                return [{"name": "mlog_kb", "inputSchema": {"properties": {
                    "action": {}, "response_mode": {},
                }}}]

            def call_kb(self, arguments):
                if arguments.get("action") == "read":
                    return {"status": "ok", "path": "knowledge/a.md"}, 10, 1.0
                structured = {
                    "mode": "structured", "status": "ok", "degraded": False,
                    "citation": {"evidence_ref": "ref-1", "path": "knowledge/a.md"},
                    "snapshot": {"corpus_sha256": "a" * 64,
                                 "source_revision": "abc", "source_worktree_dirty": False,
                                 "index": {}},
                }
                return structured, 10, 1.0

        report = remote.run(StructuredOnlyClient(),
                            [{"sample_id": "S-1", "query": "test",
                              "b2_corpus_sha256": "a" * 64}], b"slice", None)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any(item["check"] == "expected_mode_exercised"
                            for item in report["failures"]))

    def test_load_samples_rejects_validation_rows(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "slice.jsonl"
            path.write_text(json.dumps({
                "sample_id": "V-1", "query": "test",
                "source_split": "validation", "validation_used": True,
            }) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Calibration"):
                remote.load_samples(path, 1)

    def _write_modified_slice(self, directory, transform):
        path = Path(directory) / "custom.jsonl"
        rows = [json.loads(line) for line in remote.DEFAULT_SLICE.read_text(
            encoding="utf-8").splitlines()]
        transform(rows)
        path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True,
                                            separators=(",", ":")) + "\n"
                               for row in rows), encoding="utf-8")
        return path

    def test_custom_slice_must_match_frozen_manifest_bytes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            custom = Path(directory) / "identical.jsonl"
            custom.write_bytes(remote.DEFAULT_SLICE.read_bytes())
            samples, _ = remote.load_samples(custom, 15)
            self.assertEqual(len(samples), 15)

        with tempfile.TemporaryDirectory() as directory:
            path = self._write_modified_slice(
                directory, lambda rows: rows[0].update(query="tampered query"))
            with self.assertRaisesRegex(ValueError, "slice bytes do not match"):
                remote.load_samples(path, 15)

    def test_load_samples_rejects_reordered_or_duplicate_ids(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_modified_slice(directory, lambda rows: rows.reverse())
            with self.assertRaisesRegex(ValueError, "sample IDs do not match"):
                remote.load_samples(path, 15)

            path = self._write_modified_slice(directory, lambda rows: rows[0].update(
                sample_id=rows[1]["sample_id"]))
            with self.assertRaisesRegex(ValueError, "duplicate sample_id"):
                remote.load_samples(path, 15)

    def test_load_samples_rejects_wrong_parent_corpus(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_modified_slice(directory, lambda rows: rows[0].update(
                b2_corpus_sha256="0" * 64))
            with self.assertRaisesRegex(ValueError, "wrong parent B2 corpus"):
                remote.load_samples(path, 15)

    def test_index_metadata_must_stay_identical_across_samples(self):
        class ChangingIndexClient:
            compact_count = 0

            def initialize(self):
                return {"serverInfo": {"name": "test", "version": "1"},
                        "protocolVersion": "2025-03-26"}

            def tools_list(self):
                return [{"name": "mlog_kb", "inputSchema": {"properties": {
                    "action": {}, "response_mode": {},
                }}}]

            def call_kb(self, arguments):
                if arguments.get("action") == "read":
                    return {"status": "ok", "path": "knowledge/a.md"}, 10, 1.0
                mode = "sparse"
                metadata = {
                    "state": "available", "corpus_sha256": "a" * 64,
                    "embedding_model": "model", "embedding_dimensions": 8,
                    "schema_version": 1, "chunker_version": "v1",
                }
                if arguments.get("response_mode") == "compact":
                    self.compact_count += 1
                    metadata["cache_generation"] = self.compact_count
                else:
                    metadata["cache_generation"] = self.compact_count + 1
                result = {
                    "mode": mode, "status": "ok", "degraded": True,
                    "degradation_reason": "embedding_runtime_unavailable",
                    "hits": [{"evidence_ref": "ref-1", "path": "knowledge/a.md"}],
                    "snapshot": {"corpus_sha256": "a" * 64,
                                 "source_revision": "abc", "source_worktree_dirty": False,
                                 "index": metadata},
                }
                return result, 10, 1.0

        samples = [{"sample_id": "S-1", "query": "one", "b2_corpus_sha256": "a" * 64},
                   {"sample_id": "S-2", "query": "two", "b2_corpus_sha256": "a" * 64}]
        report = remote.run(ChangingIndexClient(), samples, b"slice", "sparse")
        self.assertEqual(report["observed_source_snapshot"]["corpus_sha256"], "a" * 64)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any(item["check"] == "index_metadata_stability"
                            for item in report["failures"]))


if __name__ == "__main__":
    unittest.main()
