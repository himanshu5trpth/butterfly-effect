"""Unit tests for reports, CLI subcommands, and stdio MCP server."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from butterfly_effect.cli import main
from butterfly_effect.mcp_server import handle_jsonrpc_request, serve_stdio


class ReportsCliMcpTests(unittest.TestCase):
    def test_cli_doctor_and_demo_formats(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--no-color", "doctor"])
        self.assertEqual(rc, 0)
        self.assertIn("HEALTHY", buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            html_out = Path(tmp) / "dossier.html"
            rc2 = main(["demo", "--format", "html", "--output", str(html_out), "--quiet"])
            self.assertEqual(rc2, 0)
            content = html_out.read_text(encoding="utf-8")
            self.assertIn("Ripple &amp; Causal Sensitivity Dossier", content)
            self.assertIn("filterRows", content)

            jld_out = Path(tmp) / "dossier.jsonld"
            rc3 = main(["demo", "--format", "jsonld", "--output", str(jld_out), "--quiet"])
            self.assertEqual(rc3, 0)
            parsed = json.loads(jld_out.read_text(encoding="utf-8"))
            self.assertEqual(parsed["@type"], "RippleCausalDossier")

    def test_cli_dry_run_install_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--dry-run", "install-host", "claude", "--dest", tmp])
            self.assertEqual(rc, 0)
            self.assertIn("dry-run", buf.getvalue().lower())
            self.assertFalse((Path(tmp) / "butterfly-claude-mcp.json").exists())

    def test_mcp_initialize_tools_list_and_call(self) -> None:
        init_resp = handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2026-01-01"}}
        )
        assert init_resp is not None
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "butterfly-effect")

        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert list_resp is not None
        names = [t["name"] for t in list_resp["result"]["tools"]]
        self.assertIn("butterfly_demo", names)
        self.assertIn("butterfly_scan", names)

        call_resp = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "butterfly_doctor", "arguments": {}},
            }
        )
        assert call_resp is not None
        self.assertFalse(call_resp["result"]["isError"])

        # Stdio loop smoke test
        in_stream = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}) + "\n"
        )
        out_stream = io.StringIO()
        rc = serve_stdio(in_stream, out_stream)
        self.assertEqual(rc, 0)
        self.assertIn('"id": 10', out_stream.getvalue())


if __name__ == "__main__":
    unittest.main()
