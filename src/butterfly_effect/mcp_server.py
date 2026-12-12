"""Stdio MCP JSON-RPC 2.0 server for Butterfly Effect."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .engine import (
    build_demo_fixture,
    compute_impact,
    scan_sources,
    scan_workspace,
    simulate_intervention,
    verify_receipts,
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "butterfly_doctor",
        "description": "Check Butterfly Effect runtime health, Python version, and stdlib readiness.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "butterfly_demo",
        "description": "Run the built-in Butterfly Effect demo fixture (SCC cycle, JointDependency break, causal sensitivity, and verification).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "butterfly_scan",
        "description": "Scan a workspace directory into a versioned dependency knowledge graph with Tarjan SCC condensation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Workspace directory to scan."},
                "seed": {"type": "integer", "default": 42},
            },
            "required": ["root"],
        },
    },
    {
        "name": "butterfly_impact",
        "description": "Compute deterministic blast radius and unverified dynamic edges for a target node.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "target_node": {"type": "string"},
                "target_field": {"type": "string"},
            },
            "required": ["root", "target_node"],
        },
    },
    {
        "name": "butterfly_simulate",
        "description": "Run interventional do(X=x) simulation with back-door check and sensitivity bounds if an SCM is provided.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "target_node": {"type": "string"},
                "intervention_value": {"type": "number", "default": 1.0},
                "scm": {"type": "object"},
            },
            "required": ["root", "target_node"],
        },
    },
    {
        "name": "butterfly_verify",
        "description": "Compare predicted blast radius against post-change test receipts and evaluate the Brake Pedal.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "target_node": {"type": "string"},
                "actual_failures": {"type": "array", "items": {"type": "string"}},
                "passed_tests": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["root", "target_node", "actual_failures"],
        },
    },
]


def handle_tool_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "butterfly_doctor":
        return {
            "status": "ok",
            "version": __version__,
            "python": sys.version.split()[0],
            "dependencies": "stdlib-only",
        }
    if name == "butterfly_demo":
        fx = build_demo_fixture()
        graph = scan_sources(fx["files"], seed=42)
        impact = compute_impact(graph, fx["target_node"], fx["target_field"])
        sim = simulate_intervention(graph, fx["target_node"], 1.0, fx["scm"], seed=42)
        ver = verify_receipts(impact, fx["actual_failures"], fx["passed_tests"])
        return {"graph": graph.to_dict(), "impact": impact, "simulation": sim, "verification": ver}
    if name == "butterfly_scan":
        graph = scan_workspace(Path(arguments["root"]), seed=int(arguments.get("seed", 42)))
        return graph.to_dict()
    if name == "butterfly_impact":
        graph = scan_workspace(Path(arguments["root"]))
        return compute_impact(graph, arguments["target_node"], arguments.get("target_field"))
    if name == "butterfly_simulate":
        graph = scan_workspace(Path(arguments["root"]))
        return simulate_intervention(
            graph,
            arguments["target_node"],
            float(arguments.get("intervention_value", 1.0)),
            arguments.get("scm"),
        )
    if name == "butterfly_verify":
        graph = scan_workspace(Path(arguments["root"]))
        impact = compute_impact(graph, arguments["target_node"])
        return verify_receipts(
            impact,
            list(arguments.get("actual_failures", [])),
            list(arguments.get("passed_tests", [])),
        )
    raise ValueError(f"Unknown MCP tool: {name}")


def handle_jsonrpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "initialize":
        proto = params.get("protocolVersion") or "2026-01-01"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "butterfly-effect", "version": __version__},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            res = handle_tool_call(tool_name, args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, indent=2, sort_keys=True)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue
        resp = handle_jsonrpc_request(req)
        if resp is not None:
            out_stream.write(json.dumps(resp) + "\n")
            out_stream.flush()
    return 0
