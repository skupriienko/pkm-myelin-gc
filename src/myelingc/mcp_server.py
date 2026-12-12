"""Zero-dependency Stdio JSON-RPC 2.0 MCP Server (protocolVersion 2026-07-28) for myelingc."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from .engine import (
    check_active_recall_gate,
    gc_report,
    mark_and_sweep_notes,
    scan_vault,
    score_ebbinghaus_decay,
    update_myelin_weights,
)
from .license_guard import verify_license_token
from .rust_core import benchmark_backends

SERVER_NAME = "myelingc-mcp"
SERVER_VERSION = "1.0.2"
PROTOCOL_VERSION = "2026-07-28"
MAX_STDIN_LINE_BYTES = 4_194_304

TOOLS: list[dict[str, Any]] = [
    {
        "name": "pkm_mark_and_sweep",
        "description": "Run reachability GC from active root goal notes over wikilinks and Markdown links.",
        "inputSchema": {
            "type": "object",
            "required": ["notes"],
            "properties": {"notes": {"type": "array"}, "roots": {"type": "array"}},
        },
    },
    {
        "name": "pkm_ebbinghaus_decay",
        "description": "Score forgetting-curve retention R = exp(-t/S) from mtime, review count, and link degree.",
        "inputSchema": {
            "type": "object",
            "required": ["records"],
            "properties": {"records": {"type": "array"}, "now_ts": {"type": "number"}},
        },
    },
    {
        "name": "pkm_update_myelin",
        "description": "Strengthen traversed links via Hebbian myelin update and prune unused links.",
        "inputSchema": {
            "type": "object",
            "required": ["edges", "traversals"],
            "properties": {
                "edges": {"type": "array"},
                "traversals": {"type": "array"},
                "reinforce_delta": {"type": "number"},
                "decay_rate": {"type": "number"},
                "prune_threshold": {"type": "number"},
            },
        },
    },
    {
        "name": "pkm_active_recall_gate",
        "description": "Enforce Echo-Chamber Inverse active-recall gate before ingesting new notes.",
        "inputSchema": {
            "type": "object",
            "required": ["prior_prompts"],
            "properties": {
                "prior_prompts": {"type": "array"},
                "new_note_count": {"type": "integer"},
                "min_pass_rate": {"type": "number"},
            },
        },
    },
    {
        "name": "pkm_scan_vault",
        "description": "Scan a local Markdown vault for reachability GC and Ebbinghaus decay.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "roots": {"type": "array"}}},
    },
    {
        "name": "pkm_gc_report",
        "description": "Run combined mark-and-sweep, Ebbinghaus, and active-recall gate report.",
        "inputSchema": {"type": "object", "properties": {"notes": {"type": "array"}, "records": {"type": "array"}, "prior_prompts": {"type": "array"}}},
    },
    {
        "name": "pkm_verify_license",
        "description": "Verify Community Seed or commercial license token.",
        "inputSchema": {"type": "object", "properties": {"token": {"type": "string"}}},
    },
    {
        "name": "pkm_benchmark",
        "description": "Benchmark Python fallback vs Pure Safe Rust worker.",
        "inputSchema": {"type": "object", "properties": {"iterations": {"type": "integer"}}},
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "pkm_mark_and_sweep":
        return mark_and_sweep_notes(args["notes"], roots=args.get("roots"))
    if name == "pkm_ebbinghaus_decay":
        return score_ebbinghaus_decay(args["records"], now_ts=args.get("now_ts"))
    if name == "pkm_update_myelin":
        return update_myelin_weights(
            args["edges"],
            args["traversals"],
            reinforce_delta=float(args.get("reinforce_delta", 0.25)),
            decay_rate=float(args.get("decay_rate", 0.10)),
            prune_threshold=float(args.get("prune_threshold", 0.15)),
        )
    if name == "pkm_active_recall_gate":
        return check_active_recall_gate(
            args["prior_prompts"],
            new_note_count=int(args.get("new_note_count", 1)),
            min_pass_rate=float(args.get("min_pass_rate", 0.70)),
        )
    if name == "pkm_scan_vault":
        return scan_vault(Path(str(args.get("path", "."))), roots=args.get("roots"))
    if name == "pkm_gc_report":
        return gc_report(args)
    if name == "pkm_verify_license":
        return verify_license_token(args.get("token"))
    if name == "pkm_benchmark":
        return benchmark_backends(int(args.get("iterations", 200)))
    raise KeyError(f"Unknown tool {name!r}")


def handle_rpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params") or {}
        try:
            payload = _call_tool(str(params.get("name", "")), dict(params.get("arguments") or {}))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False},
            }
        except (KeyError, TypeError, ValueError, OSError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps({"error": str(exc)})}], "isError": True},
            }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def run_stdio_server(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    for line in in_stream:
        if len(line.encode("utf-8")) > MAX_STDIN_LINE_BYTES:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Request line exceeds 4 MiB guard"},
            }
        else:
            raw = line.strip()
            if not raw:
                continue
            try:
                req = json.loads(raw)
                resp = handle_rpc_request(req)
            except json.JSONDecodeError as exc:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        if resp is not None:
            out_stream.write(json.dumps(resp) + "\n")
            out_stream.flush()


def main() -> None:
    run_stdio_server()


if __name__ == "__main__":
    main()
