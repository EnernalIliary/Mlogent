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


if __name__ == "__main__":
    unittest.main()
