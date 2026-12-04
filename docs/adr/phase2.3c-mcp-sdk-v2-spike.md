# ADR: MCP Python SDK v2 spike for Phase 2.3-C

Date: 2026-12-04
Status: **Defer production adoption; keep the existing MCP implementation as the production baseline.**
Scope: C0.1 in Issue #7. This decision does not change the production entry point, transport, defaults, or tool surface.

## Context

Issue #7 asks whether the official MCP Python SDK v2 can host the `mlog_kb` Search → Read flow without taking ownership of Mlogent's authorization, scheduler, cancellation, path safety, or evidence semantics. The experiment uses the official `mcp` distribution and its `MCPServer` API. It does not use the separate FastMCP package.

The pinned experiment environment is Python 3.12.14 and `mcp==2.3.0`, locked with hashes in `tests/kbruntime/mcp_sdk_v2_spike.lock` (28 distributions). The SDK declares Python `>=3.10`; this environment did not include Python 3.11, so 3.11 execution was not tested locally.

## Decision

Do not replace the current server in this phase. Keep SDK v2 as a tested, isolated option and keep Search → Read on the current `mlog_mcp.handle` path. The SDK prototype proves the protocol path is feasible, but does not show a material transport or maintenance advantage that justifies production migration now.

## Evidence

- A thin `MCPServer` adapter registers one `mlog_kb` tool and one read-only `knowledge://evidence/{evidence_ref}` resource. Every tool/resource operation is forwarded through `mlog_mcp_http_profiles.dispatch`, which applies the existing reader ACL and rate limit, scheduler, and `mlog_mcp.handle`; knowledge lookup and safe evidence resolution remain in the current handlers.
- Real SDK stdio and Streamable HTTP processes passed a `2025-03-26` initialize handshake, `tools/list`, the existing full `duo range` response, compact Search → resource Read, and a four-request parallel HTTP check. All 15 development-slice queries produced a readable evidence reference over both transports.
- The existing scheduler cancellation token was signalled by forwarding `notifications/cancelled` parameters with the original wire request ID and reader principal. The current test invokes the registered notification callback directly; it verifies callback-to-Scheduler forwarding, not a cancellation sent end to end by a real MCP client over stdio or Streamable HTTP.
- `MCPServer` 2.3.0 has no public high-level notification-registration method. The spike uses the composed server's private `_lowlevel_server.add_notification_handler` hook for cancellation. Depending on that private SDK field in production would couple Mlogent's scheduler bridge to SDK internals.
- The spike fixes the adapter principal/profile to a test reader. Production authentication and dynamic principal/profile mapping from the existing HTTP bearer/OAuth layer were not implemented or tested. The current HTTP service continues to own that behavior.
- By default, the SDK inferred structured output for a Python `str` return and emitted a redundant `structuredContent`. The adapter explicitly sets `structured_output=False` to retain Mlogent's text-only JSON result shape. It also omits `k` when the caller omits it, preserving the compact-mode default of three hits and full-mode default of six.
- In the 15-query test, SDK startup to the first initialize response measured 625 ms for stdio and 514 ms for HTTP. With the shape/default corrections, SDK Search + Read returned 84,087 stdio bytes and 84,057 HTTP bytes, versus 83,412 and 83,382 bytes through the current C1 transports. SDK warm Search medians were 168 ms (stdio) and 160 ms (HTTP); Read medians were 115 ms and 108 ms. These timings include the same corpus-manifest and evidence-hash work; they do not show a material SDK speedup.
- The isolated lock adds 28 packages for this spike, including Starlette, Uvicorn, Pydantic, and AnyIO. Keeping the lock in the dedicated SDK CI job prevents those packages from becoming production dependencies.

## Consequences

The C1 Search → Read work continues to ship through existing stdio and HTTP handlers. The SDK spike remains reproducible by running:

```bash
python -m pip install --require-hashes -r tests/kbruntime/mcp_sdk_v2_spike.lock
python tests/kbruntime/test_mcp_sdk_v2_spike.py
```

The dedicated Ubuntu workflow job runs that same isolated check. No production default, authentication mapping, Scheduler implementation, or existing transport has changed.

Any future SDK adoption review must add a real-client cancellation test over the production candidate transports and verify that the wire notification reaches the Mlogent Scheduler token. The current callback-level check is not transport-level cancellation evidence.
