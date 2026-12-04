"""Focused C1 contract checks for opt-in MCP knowledge Search → Read."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
_TMP = tempfile.TemporaryDirectory(prefix="mlog-mcp-kb-access-")
os.environ.setdefault("MLOG_RESOURCE_DB", str(Path(_TMP.name) / "scheduler.sqlite3"))
_users_file = Path(_TMP.name) / "users.json"
_users_file.write_text(json.dumps({"static_profile": "reader"}), encoding="utf-8")
os.environ["MLOG_USERS_FILE"] = str(_users_file)
sys.path.insert(0, str(TOOLS))

import kb
import kb_grep
import mlog_mcp
import mlog_mcp_http_profiles
import repo_index
from mlogent.mcp import queries


class McpKnowledgeAccess(unittest.TestCase):
    def _compact_search(self, **extra):
        return queries.knowledge({"query": "LogicBlock instructionsPerTick",
                                  "response_mode": "compact", **extra})

    def test_legacy_request_retains_exact_default_response(self):
        request = {"query": "duo range"}
        self.assertEqual(queries.knowledge(request), queries._knowledge_legacy(request))

    def test_search_then_read_returns_verified_physical_lines(self):
        result = self._compact_search()
        self.assertEqual(result["schema"], "mlog-kb-compact/v1")
        self.assertTrue(result["hits"])
        hit = result["hits"][0]
        self.assertRegex(hit["content_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(hit["line_range"]["unit"], "source_line")
        self.assertRegex(hit["evidence_ref"], r"^ev1_")
        read = queries.knowledge({"action": "read", "evidence_ref": hit["evidence_ref"]})
        self.assertEqual(read["status"], "ok")
        self.assertEqual(read["line_range"]["start"], hit["line_range"]["start"])
        self.assertIn("instructionsPerTick", read["text"])
        self.assertEqual(read["response_bytes"], len(json.dumps(read, ensure_ascii=False).encode("utf-8")))

    def test_keyword_fallback_sources_are_bound_to_their_own_manifest(self):
        result = queries.knowledge({"query": "stop 语句执行时对 @counter 做了什么？",
                                    "response_mode": "compact"})
        self.assertEqual(result["mode"], "keyword")
        self.assertEqual(result["snapshot"]["retrieval_corpus"]["scope"], "keyword_knowledge")
        self.assertTrue(result["hits"])
        read = queries.knowledge({"action": "read", "evidence_ref": result["hits"][0]["evidence_ref"]})
        self.assertEqual(read["status"], "ok")
        self.assertIn("corpus_sha256", read)

    def test_structured_exact_record_uses_selector_without_invented_lines(self):
        found = queries.knowledge({"query": "duo range", "response_mode": "compact"})
        citation = found["citation"]
        self.assertEqual(citation["selector"], "id=duo")
        self.assertIsNone(citation["line_range"])
        self.assertRegex(citation["content_sha256"], r"^[0-9a-f]{64}$")
        read = queries.knowledge({"action": "read", "evidence_ref": citation["evidence_ref"]})
        self.assertEqual(read["selector"], "id=duo")
        self.assertIsNone(read["line_range"])
        self.assertEqual(read["record"]["range"], 160)
        self.assertEqual(read["response_bytes"], len(json.dumps(read, ensure_ascii=False).encode("utf-8")))

    def test_structured_unknown_does_not_fall_through(self):
        with patch.object(kb_grep, "search", side_effect=AssertionError("must not retrieve")):
            result = queries.knowledge({"query": "duo range", "version": "v999.0",
                                        "response_mode": "compact"})
        self.assertEqual(result["mode"], "structured")
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["hits"])

    def test_compact_structured_fact_survives_stale_index(self):
        current = queries._knowledge_snapshot()
        stale = {**current, "index": {**current["index"], "state": "stale"}}
        with patch.object(queries, "_knowledge_snapshot", return_value=stale), \
                patch.object(kb, "search", side_effect=AssertionError("structured lookup must not search SQLite")):
            result = queries.knowledge({"query": "duo range", "response_mode": "compact"})
        self.assertEqual(result["mode"], "structured")
        self.assertEqual(result["status"], "found")
        self.assertEqual(result["structured"]["value"], 160)
        self.assertEqual(result["snapshot"]["index"]["state"], "stale")
        self.assertRegex(result["citation"]["evidence_ref"], r"^ev1_")

    def test_budget_counts_full_result_and_marks_omissions(self):
        result = self._compact_search(k=20, budget_bytes=4096)
        encoded_size = len(json.dumps(result, ensure_ascii=False).encode("utf-8"))
        self.assertLessEqual(encoded_size, 4096)
        self.assertEqual(result["budget"]["response_bytes"], encoded_size)
        self.assertEqual(result["budget"]["token_estimate"]["value"], (encoded_size + 2) // 3)
        self.assertIn("heuristic only", result["budget"]["token_estimate"]["method"])
        self.assertIn("hits_omitted", result["truncation"])
        if result["truncated"]:
            self.assertIsNotNone(result["truncation"]["next_offset"])

    def test_compact_stale_snapshot_requires_research(self):
        hit = self._compact_search()["hits"][0]
        current = queries._knowledge_snapshot()
        changed = {**current, "corpus_sha256": "0" * 64}
        with patch.object(queries, "_knowledge_snapshot", return_value=changed):
            read = queries.knowledge({"action": "read", "evidence_ref": hit["evidence_ref"]})
        self.assertEqual(read["error"]["code"], "stale_evidence")

    def test_no_index_and_sparse_model_degradation_are_explicit(self):
        snapshot = {"scope": "knowledge", "corpus_sha256": "a" * 64,
                    "source_revision": "b" * 40, "source_worktree_dirty": False,
                    "index": {"state": "missing", "corpus_sha256": None,
                              "source_revision": None, "schema_version": None,
                              "chunker_version": None}}
        fallback = {"count": 0, "mode": "keyword", "hits": [], "official_terms": []}
        with patch.object(queries, "_knowledge_snapshot", return_value=snapshot), \
                patch.object(queries, "_knowledge_legacy", return_value=fallback):
            result = queries._compact_search({"query": "missing item", "response_mode": "compact"})
        self.assertEqual(result["status"], "no_hits")
        self.assertTrue(result["degraded"])
        self.assertEqual(result["degradation_reason"], "index_missing")

        snapshot["index"] = {"state": "available", "corpus_sha256": "a" * 64,
                             "source_revision": "b" * 40, "schema_version": "2",
                             "chunker_version": "kb-chunker-v2"}
        sparse = {"count": 0, "mode": "sparse", "hits": [], "official_terms": []}
        with patch.object(queries, "_knowledge_snapshot", return_value=snapshot), \
                patch.object(queries, "_knowledge_legacy", return_value=sparse):
            result = queries._compact_search({"query": "sparse only", "response_mode": "compact"})
        self.assertTrue(result["degraded"])
        self.assertEqual(result["degradation_reason"], "embedding_runtime_unavailable")

    def test_read_rejects_paths_and_invalid_ranges(self):
        unknown = queries.knowledge({"action": "read", "evidence_ref": "../../etc/passwd"})
        self.assertEqual(unknown["error"]["code"], "reference_expired")
        hit = self._compact_search()["hits"][0]
        invalid_range = queries.knowledge({"action": "read", "evidence_ref": hit["evidence_ref"],
                                           "start_line": 0, "end_line": 1})
        self.assertEqual(invalid_range["error"]["code"], "invalid_range")
        extra_path = queries.knowledge({"action": "read", "evidence_ref": hit["evidence_ref"],
                                        "path": "/etc/passwd"})
        self.assertEqual(extra_path["error"]["code"], "invalid_request")

    def test_repo_index_is_explicit_and_read_is_tracked_python_only(self):
        result = queries.knowledge({"query": "def knowledge", "kind": "code",
                                    "response_mode": "compact", "k": 1})
        self.assertEqual(result["mode"], "repo_ast")
        self.assertTrue(result["hits"])
        hit = result["hits"][0]
        self.assertTrue(hit["path"].endswith(".py"))
        read = queries.knowledge({"action": "read", "evidence_ref": hit["evidence_ref"]})
        self.assertEqual(read["status"], "ok")
        self.assertIn("def knowledge", read["text"])

    def test_repo_ast_symlink_results_are_rejected_in_full_and_compact_modes(self):
        with tempfile.TemporaryDirectory(prefix="mlog-kb-repo-") as root_dir, \
                tempfile.TemporaryDirectory(prefix="mlog-kb-external-") as outside_dir:
            root = Path(root_dir)
            secret = Path(outside_dir) / "external_secret.py"
            secret.write_text("EXTERNAL_AST_SECRET = 'never return this'\n", encoding="utf-8")
            link = root / "external.py"
            try:
                link.symlink_to(secret)
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable on this runner: {exc}")

            self.assertNotIn(link, repo_index._files(root))
            untrusted_hit = {"name": "external_secret", "kind": "module", "path": "external.py",
                             "start": 1, "end": 1, "text": secret.read_text(encoding="utf-8")}
            with patch.object(kb, "ROOT", root), \
                    patch.object(repo_index, "search", return_value=[untrusted_hit]):
                for response_mode in ("full", "compact"):
                    result = queries.knowledge({"query": "external_secret", "kind": "code",
                                                "response_mode": response_mode})
                    self.assertNotIn("EXTERNAL_AST_SECRET", json.dumps(result))
                    self.assertEqual(result["status"], "no_hits")

    def test_repo_ast_cache_invalidates_same_size_same_timestamp_edits(self):
        with tempfile.TemporaryDirectory(prefix="mlog-kb-cache-") as directory:
            root = Path(directory)
            source = root / "cache_fixture.py"
            source.write_text("def alpha_name():\n    return 1\n", encoding="utf-8")
            self.assertTrue(repo_index.search("alpha_name", root=root))
            before = source.stat()

            source.write_text("def bravo_name():\n    return 1\n", encoding="utf-8")
            os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
            after = source.stat()
            self.assertEqual(after.st_size, before.st_size)
            self.assertEqual(after.st_mtime_ns, before.st_mtime_ns)
            self.assertFalse(repo_index.search("alpha_name", root=root))
            self.assertTrue(repo_index.search("bravo_name", root=root))

    def test_reader_cannot_search_or_read_repository_code(self):
        _, listed = mlog_mcp_http_profiles.dispatch(
            {"jsonrpc": "2.0", "id": 31, "method": "tools/list"},
            profile="reader", principal="reader-code-test")
        kb_tool = next(tool for tool in listed["result"]["tools"] if tool["name"] == "mlog_kb")
        self.assertEqual(kb_tool["inputSchema"]["properties"]["kind"]["enum"],
                         ["knowledge", "all"])

        runner_search = {"jsonrpc": "2.0", "id": 32, "method": "tools/call",
                         "params": {"name": "mlog_kb", "arguments": {
                             "query": "def knowledge", "kind": "code",
                             "response_mode": "compact", "k": 1}}}
        _, runner_reply = mlog_mcp_http_profiles.dispatch(
            runner_search, profile="runner", principal="runner-code-test")
        runner_data = json.loads(runner_reply["result"]["content"][0]["text"])
        self.assertTrue(runner_data["hits"])
        code_ref = runner_data["hits"][0]["evidence_ref"]

        runner_read = {"jsonrpc": "2.0", "id": 35, "method": "tools/call",
                       "params": {"name": "mlog_kb", "arguments": {
                           "action": "read", "evidence_ref": code_ref}}}
        _, runner_read_reply = mlog_mcp_http_profiles.dispatch(
            runner_read, profile="runner", principal="runner-code-test")
        runner_read_data = json.loads(runner_read_reply["result"]["content"][0]["text"])
        self.assertEqual(runner_read_data["status"], "ok")
        self.assertIn("def knowledge", runner_read_data["text"])

        for response_mode in ("full", "compact"):
            search = {"jsonrpc": "2.0", "id": 33, "method": "tools/call",
                      "params": {"name": "mlog_kb", "arguments": {
                          "query": "def knowledge", "kind": "code",
                          "response_mode": response_mode}}}
            _, denied = mlog_mcp_http_profiles.dispatch(
                search, profile="reader", principal="reader-code-test")
            self.assertEqual(denied["error"]["code"], -32602)
            self.assertNotIn("def knowledge", json.dumps(denied))

        read = {"jsonrpc": "2.0", "id": 34, "method": "tools/call",
                "params": {"name": "mlog_kb", "arguments": {
                    "action": "read", "evidence_ref": code_ref}}}
        _, denied_read = mlog_mcp_http_profiles.dispatch(
            read, profile="reader", principal="reader-code-test")
        self.assertEqual(denied_read["error"]["code"], -32602)
        self.assertIn("not authorized", denied_read["error"]["message"])

    def test_stdio_and_reader_http_keep_the_same_search_read_contract(self):
        def call_handle(request):
            collected = []
            mlog_mcp.handle(request, emit=collected.append)
            return collected[0]["result"]["content"][0]["text"]

        search_request = {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                          "params": {"name": "mlog_kb", "arguments": {
                              "query": "LogicBlock instructionsPerTick", "response_mode": "compact"}}}
        search_text = call_handle(search_request)
        search_result = json.loads(search_text)
        read_request = {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                        "params": {"name": "mlog_kb", "arguments": {
                            "action": "read", "evidence_ref": search_result["hits"][0]["evidence_ref"]}}}
        self.assertEqual(json.loads(call_handle(read_request))["status"], "ok")

        status, reply = mlog_mcp_http_profiles.dispatch(
            search_request, profile="reader", principal="test-reader")
        self.assertEqual(status, 200)
        http_result = json.loads(reply["result"]["content"][0]["text"])
        status, reply = mlog_mcp_http_profiles.dispatch({**read_request, "id": 12, "params": {
            "name": "mlog_kb", "arguments": {"action": "read",
                "evidence_ref": http_result["hits"][0]["evidence_ref"]}}},
            profile="reader", principal="test-reader")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(reply["result"]["content"][0]["text"])["status"], "ok")

    def test_symlink_cannot_enter_trusted_corpus(self):
        with tempfile.TemporaryDirectory(prefix="mlog-kb-link-") as directory:
            link = Path(directory) / "outside.md"
            try:
                # A real existing target makes the check deterministic on
                # Windows too, where /etc/passwd is not a valid file path.
                link.symlink_to(kb.ROOT / "README.md")
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable on this runner: {exc}")
            with patch.object(kb, "_corpus", return_value=[(link, "doc")]):
                with self.assertRaisesRegex(ValueError, "invalid_path"):
                    queries._trusted_path("outside.md", scope="knowledge")


if __name__ == "__main__":
    unittest.main(verbosity=2)
