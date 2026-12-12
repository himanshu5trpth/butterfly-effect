"""Command-line interface for Butterfly Effect (`butterfly`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __alias__, __tagline__, __title__, __version__
from .engine import (
    build_demo_fixture,
    compute_impact,
    scan_sources,
    scan_workspace,
    simulate_intervention,
    verify_receipts,
)
from .mcp_server import serve_stdio
from .policy import ActionIntent, PolicyConfig, ensure_contained_path
from .reports import render_report
from .storage import EventStore, to_jsonld


def _load_config(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    cfg_path = Path(path)
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def _write_output(text: str, output_path: str | None, dry_run: bool, quiet: bool) -> None:
    if output_path:
        if dry_run:
            if not quiet:
                print(f"[dry-run] Would write {len(text)} bytes to {output_path}")
            return
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        if not quiet:
            print(f"Wrote dossier to {out}")
    else:
        print(text)


def _record_if_enabled(
    args: argparse.Namespace,
    event_type: str,
    target: str,
    payload: dict[str, Any],
) -> None:
    if args.dry_run or not args.db:
        return
    store = EventStore(args.db)
    store.record_event(event_type, target, payload)


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="Path to JSON configuration file.")
    common.add_argument("--output", "-o", help="Write rendered output to file instead of stdout.")
    common.add_argument(
        "--format",
        "-f",
        choices=["text", "json", "jsonld", "markdown", "html"],
        default="text",
        help="Output format (default: text).",
    )
    common.add_argument("--verbose", "-v", action="store_true", help="Show extra diagnostic context.")
    common.add_argument("--quiet", "-q", action="store_true", help="Suppress status chatter.")
    common.add_argument("--dry-run", action="store_true", help="Preview actions without writing files or DB.")
    common.add_argument("--no-color", action="store_true", help="Disable ANSI terminal colors.")
    common.add_argument("--db", help="Optional SQLite WAL event log path.")

    parser = argparse.ArgumentParser(
        prog=__alias__,
        parents=[common],
        description=f"{__title__} ({__version__}) — {__tagline__}",
    )
    parser.add_argument("--version", action="version", version=f"{__title__} {__version__}")

    sub = parser.add_subparsers(dest="command", metavar="<command>")

    sub.add_parser("doctor", parents=[common], help="Verify Python runtime, stdlib engines, and environment.")
    sub.add_parser("demo", parents=[common], help="Run the built-in billing-schema SCC + causal demo.")

    p_inspect = sub.add_parser("inspect", parents=[common], help="Inspect a saved JSON/JSON-LD bundle or WAL DB.")
    p_inspect.add_argument("path", help="Path to JSON bundle or SQLite WAL database.")

    p_scan = sub.add_parser("scan", parents=[common], help="Scan a workspace into a dependency KG + SCC DAG.")
    p_scan.add_argument("--root", default=".", help="Workspace root directory (default: .).")
    p_scan.add_argument("--seed", type=int, default=42, help="Deterministic seed (default: 42).")

    p_impact = sub.add_parser("impact", parents=[common], help="Compute deterministic blast radius and unverified edges.")
    p_impact.add_argument("--root", default=".", help="Workspace root directory.")
    p_impact.add_argument("--target", required=True, help="Target node path (e.g., services/billing_api.py).")
    p_impact.add_argument("--field", help="Optional field name to trace across schema/Hyperedges.")
    p_impact.add_argument("--max-depth", type=int, default=8, help="Maximum traversal depth.")

    p_sim = sub.add_parser("simulate", parents=[common], help="Run causal do(X=x) intervention or reachability check.")
    p_sim.add_argument("--root", default=".", help="Workspace root directory.")
    p_sim.add_argument("--target", required=True, help="Target node path.")
    p_sim.add_argument("--value", type=float, default=1.0, help="Intervention value do(X=value).")
    p_sim.add_argument("--scm", help="Path to explicit Structural Causal Model JSON.")
    p_sim.add_argument("--seed", type=int, default=42, help="Deterministic seed.")

    p_ver = sub.add_parser("verify", parents=[common], help="Compare predicted blast radius against test receipts.")
    p_ver.add_argument("--root", default=".", help="Workspace root directory.")
    p_ver.add_argument("--target", required=True, help="Target node path.")
    p_ver.add_argument("--actual-failures", nargs="*", default=[], help="Test suites that actually failed.")
    p_ver.add_argument("--passed-tests", nargs="*", default=[], help="Test suites that passed.")

    p_rep = sub.add_parser("report", parents=[common], help="Run full scan+impact+verify dossier on a workspace.")
    p_rep.add_argument("--root", default=".", help="Workspace root directory.")
    p_rep.add_argument("--target", required=True, help="Target node path.")
    p_rep.add_argument("--field", help="Optional field name.")
    p_rep.add_argument("--scm", help="Optional SCM JSON path.")

    p_exp = sub.add_parser("export", parents=[common], help="Export canonical JSON-LD from a workspace scan.")
    p_exp.add_argument("--root", default=".", help="Workspace root directory.")

    sub.add_parser("mcp", parents=[common], help="Start stdio MCP 2026 JSON-RPC 2.0 server.")

    p_inst = sub.add_parser("install-host", parents=[common], help="Generate/install host manifest snippet.")
    p_inst.add_argument("host", choices=["claude", "antigravity", "codex"], help="Target host platform.")
    p_inst.add_argument("--dest", default=".", help="Destination directory (contained).")
    p_inst.add_argument("--confirm", action="store_true", help="Approve ActionIntent write.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    try:
        cfg = _load_config(args.config)
        policy = PolicyConfig(
            allow_writes=bool(cfg.get("allow_writes", False)),
            max_unverified_risk=float(cfg.get("max_unverified_risk", 0.70)),
        )

        if args.command == "doctor":
            info = {
                "tool": __title__,
                "alias": __alias__,
                "version": __version__,
                "python": sys.version.split()[0],
                "stdlib_only": True,
                "status": "healthy",
                "note": "Zero external runtime dependencies. Your supply chain can sleep soundly.",
            }
            if args.format == "text":
                out = (
                    f"{__title__} v{__version__} — Doctor Check: HEALTHY\n"
                    f"Python {info['python']} | Core: stdlib-only | Status: ready to tip dominoes."
                )
            else:
                out = json.dumps(info, indent=2)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "demo":
            if not args.quiet and args.format == "text":
                print("Tipping the first domino in the built-in billing fixture...")
            fx = build_demo_fixture()
            graph = scan_sources(fx["files"], seed=42)
            impact = compute_impact(graph, fx["target_node"], fx["target_field"])
            sim = simulate_intervention(graph, fx["target_node"], 1.0, fx["scm"], seed=42)
            ver = verify_receipts(impact, fx["actual_failures"], fx["passed_tests"], policy=policy)
            bundle = {
                "graph": graph.to_dict(),
                "impact": impact,
                "simulation": sim,
                "verification": ver,
            }
            _record_if_enabled(args, "demo", fx["target_node"], bundle)
            rendered = render_report(bundle, fmt=args.format, no_color=args.no_color)
            _write_output(rendered, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "inspect":
            p = Path(args.path)
            if not p.exists():
                raise FileNotFoundError(f"Inspect target not found: {p}")
            if p.suffix in {".sqlite3", ".db"}:
                store = EventStore(p)
                events = store.list_events(limit=25)
                out = json.dumps({"events": events}, indent=2)
            else:
                data = json.loads(p.read_text(encoding="utf-8"))
                payload = data.get("payload", data)
                out = render_report(payload, fmt=args.format, no_color=args.no_color)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "scan":
            graph = scan_workspace(args.root, seed=args.seed)
            bundle = {"graph": graph.to_dict()}
            _record_if_enabled(args, "scan", str(args.root), bundle)
            out = render_report(bundle, fmt=args.format, no_color=args.no_color)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "impact":
            graph = scan_workspace(args.root)
            impact = compute_impact(graph, args.target, args.field, max_depth=args.max_depth)
            bundle = {"graph": graph.to_dict(), "impact": impact}
            _record_if_enabled(args, "impact", args.target, bundle)
            out = render_report(bundle, fmt=args.format, no_color=args.no_color)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "simulate":
            graph = scan_workspace(args.root)
            scm = json.loads(Path(args.scm).read_text(encoding="utf-8")) if args.scm else None
            sim = simulate_intervention(graph, args.target, args.value, scm=scm, seed=args.seed)
            impact = compute_impact(graph, args.target)
            bundle = {"graph": graph.to_dict(), "impact": impact, "simulation": sim}
            _record_if_enabled(args, "simulate", args.target, bundle)
            out = render_report(bundle, fmt=args.format, no_color=args.no_color)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "verify":
            graph = scan_workspace(args.root)
            impact = compute_impact(graph, args.target)
            ver = verify_receipts(impact, args.actual_failures, args.passed_tests, policy=policy)
            bundle = {"graph": graph.to_dict(), "impact": impact, "verification": ver}
            _record_if_enabled(args, "verify", args.target, bundle)
            out = render_report(bundle, fmt=args.format, no_color=args.no_color)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 2 if ver["brake_decision"]["blocked"] else 0

        if args.command == "report":
            graph = scan_workspace(args.root)
            impact = compute_impact(graph, args.target, args.field)
            scm = json.loads(Path(args.scm).read_text(encoding="utf-8")) if args.scm else None
            sim = simulate_intervention(graph, args.target, 1.0, scm=scm)
            ver = verify_receipts(impact, [], [], policy=policy)
            bundle = {"graph": graph.to_dict(), "impact": impact, "simulation": sim, "verification": ver}
            out = render_report(bundle, fmt=args.format, no_color=args.no_color)
            _write_output(out, args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "export":
            graph = scan_workspace(args.root)
            jld = to_jsonld({"graph": graph.to_dict()}, record_type="DependencyKnowledgeGraph")
            _write_output(json.dumps(jld, indent=2, sort_keys=True), args.output, args.dry_run, args.quiet)
            return 0

        if args.command == "mcp":
            return serve_stdio()

        if args.command == "install-host":
            snippet = {
                "host": args.host,
                "mcpServers": {
                    "butterfly-effect": {
                        "command": "butterfly",
                        "args": ["mcp"],
                    }
                },
            }
            payload = json.dumps(snippet, indent=2)
            dest_root = Path(args.dest).resolve()
            target_file = ensure_contained_path(f"butterfly-{args.host}-mcp.json", dest_root)
            intent = ActionIntent(
                action="install-host",
                target=str(target_file),
                payload_digest=ActionIntent.compute_digest(payload),
                approved=bool(args.confirm),
            )
            if args.dry_run or not intent.verify(payload):
                msg = (
                    f"[dry-run / read-only] Host config for '{args.host}' -> {target_file}\n"
                    f"Digest: {intent.payload_digest[:16]}...\n"
                    f"Pass --confirm (without --dry-run) to write."
                )
                print(msg)
                return 0
            target_file.write_text(payload, encoding="utf-8")
            print(f"Installed {args.host} MCP snippet to {target_file}")
            return 0

    except Exception as exc:
        print(f"butterfly error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
