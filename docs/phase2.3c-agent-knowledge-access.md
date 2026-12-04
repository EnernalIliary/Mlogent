# Phase 2.3-C: Agent Knowledge Access

Date: 2026-12-04
Implementation base: `main` at `29e2b05afac7a287ca2e23eaf19e9b4f6d414084`
Scope: the opt-in `mlog_kb` Search → Read flow in Issue #7. This work does not publish or replace a production index, change default retrieval/routing, or modify the frozen benchmark.

## C0 audit

### Existing contract and routes

- `tools/mlog_mcp.py::TOOLS` advertises `mlog_kb` with `query` required and optional `k`, `kind=knowledge|all|code`, `version`, `domain`, `status`, and `rerank`. `kind=code` additionally requires the caller's `repo_code` profile permission. `HANDLERS["mlog_kb"]` dispatches to `tools/mlogent/mcp/queries.py::knowledge`.
- Stdio and HTTP share `mlog_mcp.handle`. The HTTP route in `tools/mlog_mcp_http_profiles.py::dispatch` applies the profile ACL, argument-size/rate limits, and `mlog_resource_scheduler` before calling the same handler. The `reader` profile permits `mlog_kb` and `mlog_fetch`, but its `repo_code` capability defaults to false: it cannot search `kind=code` or read `repo_python_ast` evidence. Local stdio has no HTTP profile ACL.
- The HTTP reader `tools/list` advertises `mlog_kb` and `mlog_fetch`. The normal MCP initialize response advertises tools, not a knowledge resource/read API. MCP Apps resources are a separate opt-in UI path.
- `mlog_fetch` reads a prior call's in-memory artifact reference. It is not a corpus-file reader. `_workspace_input_path` safely resolves the existing `.mlog`/`.msch` inputs, but is not a knowledge article read API.
- Query order is structured exact facts first, then indexed retrieval when `out/_kb/kb.sqlite3` exists, otherwise dependency-free `kb_grep`. An installed index uses sparse FTS when embedding libraries/models are absent; it uses hybrid dense+FTS when they are available, and falls back to sparse if hybrid search fails. Structured `unknown`, `ambiguous`, and `not_found` outcomes are returned directly rather than guessed from semantic hits.
- The `score` produced by indexed retrieval is RRF rank, and `sim` is cosine similarity. Neither is a calibrated confidence. Structured results carry their own status, version, unit, source, and confidence metadata.
- `tools/repo_index.py::search(query, k, root=...)` is the existing Python AST symbol index. `tools/kb.py search --kind code` and opt-in `mlog_kb` `kind=code` use it. The HTTP profile must explicitly grant `repo_code` (default: runner only); the index covers tracked Python files, not a complete Mindcode/mlog call graph.

### Baseline environment

The configured `kb.DB_PATH` resolves to `/workspace/Mlogent/out/_kb/kb.sqlite3`; it is absent. `KB_LIBS` and the BGE model cache are also absent. Therefore a real 512-dimensional B1/B2 index baseline is **BLOCKED / NOT_RUN**. The measurements below are genuine local MCP calls using the current keyword fallback, not a mock and not a real-index result. No index was built or written.

The 15 rows in `tests/kbruntime/final_answer_quality_slice_v1.jsonl` all have `source_split=calibration`. Each was called once through stdio and once through the actual local HTTP `/mcp` server with the reader profile. HTTP byte counts are complete JSON-RPC response bodies. Stdio byte counts are complete response lines including the newline. Token estimates are `ceil(UTF-8 response bytes / 3)`; this is a rough byte-based estimate, not a tokenizer measurement. Latency is client-side wall time; the first process-cold call was about 225–249 ms, and the warm median is shown.

| Sample | Mode / hits | Stdio bytes | HTTP bytes | Top returned paths (up to 3) |
|---|---:|---:|---:|---|
| BENCH.0002 | keyword / 6 | 6,177 | 6,176 | `knowledge/00-data/README.md`; `knowledge/01-execution/E01-执行模型与预算.md`; `knowledge/06-mlog/M01-执行模型总览.md` |
| BENCH.0003 | keyword / 6 | 5,476 | 5,475 | `knowledge/00-data/README.md`; `knowledge/08-evidence/CHEAT.md`; `knowledge/08-evidence/bench/README.md` |
| BENCH.0004 | keyword / 6 | 5,402 | 5,401 | `knowledge/08-evidence/CHEAT.md`; `knowledge/08-evidence/anti-patterns.md`; `knowledge/08-evidence/bench/README.md` |
| BENCH.0009 | keyword / 6 | 5,882 | 5,881 | `knowledge/00-data/README.md`; `knowledge/07-patterns/P02-state-machine.md`; `knowledge/08-evidence/_README.md` |
| BENCH.0010 | keyword / 6 | 6,376 | 6,375 | `knowledge/07-patterns/P07-unit-multicontrol.md`; `knowledge/08-evidence/CHEAT.md`; `knowledge/08-evidence/anti-patterns.md` |
| BENCH.0035 | keyword / 6 | 4,746 | 4,745 | `knowledge/08-evidence/anti-patterns.md`; `knowledge/08-evidence/bench/README.md` |
| BENCH.0084 | keyword / 6 | 4,962 | 4,961 | `knowledge/00-data/README.md`; `knowledge/08-evidence/anti-patterns.md`; `knowledge/08-evidence/bench/README.md` |
| BENCH.0100 | keyword / 6 | 6,150 | 6,149 | `knowledge/00-data/README.md`; `knowledge/03-combat/C08-waves.md`; `knowledge/07-patterns/P02-state-machine.md` |
| BENCH.0102 | keyword / 6 | 5,557 | 5,556 | `knowledge/00-data/README.md`; `knowledge/08-evidence/CHEAT.md`; `knowledge/08-evidence/bench/README.md` |
| BENCH.0205 | keyword / 6 | 6,468 | 6,467 | `knowledge/01-execution/E06-跨版本差异.md`; `knowledge/02-world/W01-blocks-multiblock-anchor.md`; `knowledge/06-mlog/M04-读写与感知.md` |
| AMB-V1-001 | keyword / 6 | 10,645 | 10,644 | `knowledge/02-world/W04-liquids.md`; `knowledge/02-world/W09-terrain.md`; `knowledge/03-combat/C08-waves.md` |
| AMB-V1-002 | keyword / 6 | 7,510 | 7,509 | `knowledge/02-world/W07-drills-resources.md`; `knowledge/02-world/W09-terrain.md`; `knowledge/02-world/W13-name-blocks-terrain.md` |
| AMB-V1-003 | keyword / 6 | 7,267 | 7,266 | `knowledge/02-world/W08-payloads.md`; `knowledge/02-world/W14-name-blocks-industry.md`; `knowledge/02-world/W15-name-blocks-combat.md` |
| AMB-V1-004 | keyword / 6 | 5,630 | 5,629 | `knowledge/02-world/W13-name-blocks-terrain.md`; `knowledge/02-world/W15-name-blocks-combat.md`; `knowledge/08-evidence/CHEAT.md` |
| AMB-V1-005 | keyword / 6 | 6,622 | 6,621 | `knowledge/02-world/W05-heat.md`; `knowledge/02-world/W15-name-blocks-combat.md`; `knowledge/08-evidence/CHEAT.md` |

Across the 15 calls, stdio returned 94,870 bytes (mean 6,324.7; median latency 54.04 ms) and HTTP returned 94,855 bytes (mean 6,323.7; median latency 65.59 ms). The byte/3 estimates are about 31.6k for each transport. Every fallback call returned six hits; indexed mode was not exercised.

Three existing exact numeric fixtures were also called through both MCP transports:

| Fixture | Result | Source / bytes (stdio, HTTP) |
|---|---|---|
| `duo range` | structured `found`, value 160, version `v160.7`, unit `world units` | `knowledge/00-data/turrets.json#id=duo`; 541, 540 |
| `duo range`, version `v999.0` | structured `unknown`; no retrieval fallback | no source; 307, 306 |
| nonexistent `quantum-compressor-9000` block | structured `not_found`; no retrieval fallback | `knowledge/00-data/blocks.json`; 461, 460 |

## C1 implementation

1. Extend the existing `mlog_kb` tool only. Calls with no new fields retain the old full response. Add explicit `action=search|read`, `response_mode=full|compact`, and explicit `kind=code`; route code queries through the existing `repo_index` API.
2. Compact search results carry mode/status, source path and actual line range (or a structured-record locator), per-file SHA-256, index/corpus/source identity, short evidence excerpt, official terms, and an evidence reference. RRF/cosine remain ranking signals, never confidence. Missing index/model, no hits, and errors remain distinguishable.
3. Read accepts only a search-issued reference, never a caller-provided filesystem path. It resolves against the known knowledge corpus or Repo Index's tracked Python files, rejects traversal and symlinks outside those roots, bounds line/byte windows, and rechecks snapshot and content hashes. Stale references fail with a re-search instruction. Structured JSON records use selectors and do not receive invented line numbers.
4. Compact response budgets count the complete serialized result, including citations, metadata, official terms, and truncation indicators. The response reports exact UTF-8 bytes and whether it was truncated. Token counts remain estimates unless a tokenizer is available. Repeated `read` calls can fetch bounded adjacent ranges from the same reference.
5. Reuse the current HTTP ACL/rate limiter and resource scheduler; do not add an external service, vector store, tool, or database. Record mode, elapsed time, hit count, response bytes, truncation, and error class without logging query text or evidence body.

The delivered tests cover legacy response equivalence, compact Search → Read, exact structured records and unknown values, fallback-corpus citations, Repo Index opt-in, byte-budget/truncation accounting, stale snapshots, invalid ranges, traversal, and symlink rejection. `python tests/kbruntime/test_mcp_knowledge_access.py` passed all 12 tests locally. The same command is now in the Ubuntu gates and Windows CI workflows.

The existing 56 knowledge-specific CI checks also passed locally: 16 final-answer regressions, 10 B2 dataset regressions, six selected knowledge quality gates, and 24 Knowledge Runtime regressions. Local run used Python 3.12.14 and NumPy 2.3.5; the Linux workflow retains its pinned NumPy 2.2.6.

The active `out/_kb/kb.sqlite3`, optional vector libraries, and BGE model cache remain absent. All retrieval measurements below use the existing keyword fallback. A real-index or real-agent final-answer comparison remains **NOT_RUN**; no index was built or written.

## C2 results

### Current stdio and HTTP transports

The final C2 run sent the 15 rows in `final_answer_quality_slice_v1.jsonl` through the existing stdio process and the actual existing HTTP `/mcp` server with the reader profile. It ran one legacy full-response call per row, then one compact Search and one Read per row. The test-only reader quota was set to 300 requests/minute to permit the complete measurement; authorization still used the existing reader profile. Response sizes include full JSON-RPC bodies (stdio includes its newline). Latency is client-side warm median.

| Transport | Legacy full, bytes | Compact Search, bytes | Read, bytes | Search + Read, bytes | Full median | Search median | Read median | Readable refs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| stdio | 94,877 | 50,757 | 32,655 | 83,412 | 60.78 ms | 185.52 ms | 119.07 ms | 15/15 |
| HTTP | 94,862 | 50,742 | 32,640 | 83,382 | 61.37 ms | 162.07 ms | 114.00 ms | 15/15 |

Compact Search alone used about 46.5% fewer bytes than the legacy full response. If all 15 evidence references are then read, total bytes were about 12.1% lower than the legacy full responses. This measures a sequential Search + Read for every row; an agent can stop after Search when the returned evidence is sufficient. Search takes longer because it computes and records corpus/source identity and file hashes before it issues a reference.

### C0.1 official SDK v2 spike

The separate `mcp==2.3.0` Spike ran the same rows through actual SDK stdio and Streamable HTTP processes, with the official `MCPServer` API and the existing Mlogent dispatch boundary. It negotiated the older `2025-03-26` protocol, preserved the old `duo range` result, completed all 15 Search → Resource Read pairs, and passed four concurrent HTTP calls plus the Scheduler cancellation-token check. The exact decision and limits are in [the SDK v2 ADR](adr/phase2.3c-mcp-sdk-v2-spike.md).

| SDK transport | Process start to initialize, cold | Legacy full, bytes | Compact Search, bytes | Resource Read, bytes | Search + Read, bytes | Search median | Read median |
|---|---:|---:|---:|---:|---:|---:|---:|
| stdio | 624.74 ms | 94,892 | 50,592 | 33,495 | 84,087 | 168.30 ms | 114.83 ms |
| Streamable HTTP | 514.01 ms | 94,877 | 50,577 | 33,480 | 84,057 | 159.77 ms | 108.03 ms |

The SDK's combined byte totals are about 0.8% above the current C1 transports. The SDK did not improve request latency materially. The isolated adapter explicitly disables inferred structured output: the SDK otherwise duplicated the JSON text in `structuredContent`. Cancellation currently requires the SDK's private low-level notification registry, and the Spike does not map production bearer/OAuth identities. For those reasons, the ADR defers production adoption while the C1 flow stays on the existing MCP implementation.

### Freeze blockers and scope

- The real 512-dimensional index path and final-answer quality run remain blocked by the missing `out/_kb/kb.sqlite3`, `KB_LIBS`, and BGE model cache. The results above are keyword-fallback measurements only.
- No mixed or replacement corpus snapshot was created. The active index remains untouched.
- The existing 56 knowledge-specific CI checks remain unchanged in scope. C1 has 16 regressions covering Search → Read, Reader code denial, and AST path/cache safety; the isolated C0.1 Spike has a separate Ubuntu job with its own hash-pinned dependencies.
- No production MCP server switch or SDK runtime dependency is introduced. The only authorization change is the explicit `repo_code` capability for the new code-search/read path; existing knowledge access remains available to Reader. B2 and Semantic Core are out of scope.
