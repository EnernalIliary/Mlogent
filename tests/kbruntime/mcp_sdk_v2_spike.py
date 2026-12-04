"""Isolated C0.1 adapter spike for the official MCP Python SDK v2.

This file is not a production entry point. It exposes one tool and one
read-only resource, while every operation crosses the existing HTTP profile
dispatcher and Mlogent handler/scheduler boundary.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import anyio
from mcp.server.mcpserver import MCPServer, Context
from mcp.types import CancelledNotificationParams
from starlette.responses import JSONResponse
from starlette.routing import Route

import mlog_mcp_http_profiles as profiles

PROFILE = "reader"
PRINCIPAL = "mcp-sdk-v2-spike-reader"
SERVER = MCPServer(
    "mlogent-agent-knowledge-access-spike",
    version="0.0.0-spike",
    instructions="C0.1 isolated adapter; not a production server.",
)


def _rpc_request(request_id, method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}


def _dispatch(request_id, method: str, params: dict) -> str:
    """Keep Mlogent's HTTP ACL, scheduler, handlers and error behavior."""
    _status, reply = profiles.dispatch(
        _rpc_request(request_id, method, params), profile=PROFILE, principal=PRINCIPAL
    )
    if not isinstance(reply, dict):
        return "{}"
    result = reply.get("result")
    if isinstance(result, dict):
        content = result.get("content")
        if isinstance(content, list) and content and isinstance(content[0], dict):
            return str(content[0].get("text", "{}"))
    return json.dumps(reply, ensure_ascii=False, separators=(",", ":"))


def _request_id(ctx: Context) -> int | str:
    request_id = ctx.request_context.request_id
    if request_id is None:
        raise ValueError("MCP request id is required for scheduler correlation")
    return request_id


@SERVER.tool(
    name="mlog_kb",
    structured_output=False,
    description=(
        "Search versioned Mindustry knowledge. Existing full responses remain the default; "
        "compact mode returns bounded evidence references that can be read from the "
        "knowledge://evidence/{evidence_ref} resource."
    ),
)
async def mlog_kb(
    query: str,
    ctx: Context,
    *,
    k: int | None = None,
    kind: Literal["knowledge", "all", "code"] = "knowledge",
    version: str | None = None,
    domain: str | None = None,
    status: str | None = None,
    rerank: bool = False,
    response_mode: Literal["full", "compact"] = "full",
    budget_bytes: int = 8192,
    offset: int = 0,
) -> str:
    arguments = {"query": query, "kind": kind, "rerank": rerank,
                 "response_mode": response_mode, "budget_bytes": budget_bytes,
                 "offset": offset}
    if k is not None:
        arguments["k"] = k
    arguments.update({key: value for key, value in
                      (("version", version), ("domain", domain), ("status", status))
                     if value is not None})
    request_id = _request_id(ctx)
    return await anyio.to_thread.run_sync(
        _dispatch, request_id, "tools/call", {"name": "mlog_kb", "arguments": arguments}
    )


@SERVER.resource(
    "knowledge://evidence/{evidence_ref}",
    name="knowledge_evidence",
    title="Verified knowledge evidence",
    description="Read a bounded window from a search-issued evidence reference.",
    mime_type="application/json",
)
async def knowledge_evidence(evidence_ref: str, ctx: Context) -> str:
    return await anyio.to_thread.run_sync(
        _dispatch, _request_id(ctx), "tools/call",
        {"name": "mlog_kb", "arguments": {"action": "read", "evidence_ref": evidence_ref}},
    )


async def _cancelled(_ctx, params: CancelledNotificationParams) -> None:
    """Forward SDK cancellation to the existing scheduler by wire request id."""
    request_id = params.request_id
    if request_id is None:
        return
    # MCPServer 2.3.0 exposes no public high-level notification registration
    # method; this single low-level hook is isolated to the spike adapter.
    profiles.dispatch(
        {"jsonrpc": "2.0", "method": "notifications/cancelled",
         "params": {"requestId": str(request_id)}},
        profile=PROFILE, principal=PRINCIPAL,
    )


SERVER._lowlevel_server.add_notification_handler(  # type: ignore[attr-defined]
    "notifications/cancelled", CancelledNotificationParams, _cancelled
)


async def _health(_request):
    return JSONResponse({"name": "mlogent-agent-knowledge-access-spike", "status": "ok"})


def create_http_app():
    """Expose the official Streamable HTTP transport for local spike testing."""
    app = SERVER.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        host="127.0.0.1",
    )
    app.routes.append(Route("/health", _health, methods=["GET"]))
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("transport", choices=("stdio", "http"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.transport == "stdio":
        asyncio.run(SERVER.run_stdio_async())
    else:
        import uvicorn
        uvicorn.run(create_http_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
