"""Tests for TypeScript + OpenAPI v3.1 cross-language schema scanning."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from butterfly_effect.engine import (
    DependencyGraph,
    compute_impact,
    scan_sources,
    scan_workspace,
)


SCHEMA_ID = "contracts/openapi.json#/components/schemas/User"


def _cross_language_files(field_name: str) -> dict[str, str]:
    openapi = {
        "openapi": "3.1.0",
        "info": {"title": "Billing", "version": "1.0.0"},
        "paths": {},
        "components": {
            "schemas": {
                "User": {
                    "type": "object",
                    "required": [field_name],
                    "properties": {
                        field_name: {"type": "string"},
                        "email": {"type": "string", "format": "email"},
                    },
                }
            }
        },
    }
    return {
        "contracts/openapi.json": json.dumps(openapi, indent=2, sort_keys=True),
        "services/user.ts": (
            "// owner: web-team\n"
            "export interface User {\n"
            f"  {field_name}: string;\n"
            "  email?: string;\n"
            "}\n"
        ),
        "services/billing_api.py": (
            "# owner: billing-team\n"
            "def handle_invoice(payload: dict) -> dict:\n"
            f"    return {{'{field_name}': payload['{field_name}'], 'email': payload.get('email')}}\n"
        ),
        "tests/test_user_contract.py": (
            "import services.billing_api as billing_api\n\n"
            "def test_contract() -> None:\n"
            f"    assert billing_api.handle_invoice({{'{field_name}': 'x'}})['{field_name}'] == 'x'\n"
        ),
    }


def _stable(graph: DependencyGraph) -> dict[str, Any]:
    data = graph.to_dict()
    data.pop("generated_at", None)
    return data


class TypeScriptExtractionTests(unittest.TestCase):
    def test_interface_fields_and_imports_become_edges(self) -> None:
        files = {
            "src/account.ts": (
                "import type { User } from './types';\n"
                "import { formatName, type Flags } from './format';\n"
                "import * as helpers from './helpers';\n"
                "import './register';\n"
                "export { Audit } from './audit';\n"
                "export * from './shared';\n"
                "import Legacy = require('./legacy');\n"
                "export interface Account {\n"
                "  readonly id: string;\n"
                "  name?: string;\n"
                "  roles: string[];\n"
                "  profile: { city: string };\n"
                "  kind: 'free' | 'pro';\n"
                "  send(message: string): void;\n"
                "}\n"
            ),
            "src/types.ts": "export interface User { name: string }\n",
            "src/format.ts": "export function formatName(): string { return '' }\n",
            "src/helpers.ts": "export const x = 1\n",
            "src/register.ts": "export {}\n",
            "src/audit.ts": "export interface Audit { id: string }\n",
            "src/shared.ts": "export {}\n",
            "src/legacy.ts": "export {}\n",
        }
        graph = scan_sources(files)
        self.assertIn("src/account.ts", graph.nodes)
        node = graph.nodes["src/account.ts"]
        self.assertEqual(node.kind, "typescript_module")
        for expected in ("id", "kind", "name", "profile", "roles"):
            self.assertIn(expected, node.fields)
        self.assertNotIn("send", node.fields)  # methods are not data fields
        self.assertIn("interface Account", node.symbols)

        edges = {(e.source, e.target, e.relation) for e in graph.edges}
        for target in ("src/types.ts", "src/format.ts", "src/helpers.ts", "src/register.ts"):
            self.assertIn(("src/account.ts", target, "imports"), edges)
        self.assertIn(("src/account.ts", "src/audit.ts", "imports"), edges)
        self.assertIn(("src/account.ts", "src/shared.ts", "imports"), edges)
        self.assertIn(("src/account.ts", "src/legacy.ts", "imports"), edges)

    def test_tsx_and_type_alias_and_js_specifier_resolution(self) -> None:
        files = {
            "web/app.tsx": (
                "import { Button } from './button.js';\n"
                "export type Props = { label: string; disabled?: boolean }\n"
                "export interface Screen { title: string }\n"
            ),
            "web/button.tsx": "export interface Button { label: string }\n",
        }
        graph = scan_sources(files)
        self.assertIn("web/app.tsx", graph.nodes)
        node = graph.nodes["web/app.tsx"]
        self.assertIn("disabled", node.fields)
        self.assertIn("label", node.fields)
        self.assertIn("title", node.fields)
        self.assertIn(("web/app.tsx", "web/button.tsx", "imports"), {(e.source, e.target, e.relation) for e in graph.edges})


class OpenAPIV31Tests(unittest.TestCase):
    def test_component_schemas_become_individual_schema_contract_nodes(self) -> None:
        document = {
            "openapi": "3.1.0",
            "jsonSchemaDialect": "https://json-schema.org/draft/2020-12/schema",
            "info": {"title": "Pets", "version": "1.0.0"},
            "paths": {},
            "components": {
                "schemas": {
                    "Pet": {
                        "type": "object",
                        "title": "Pet",
                        "x-owner": "pets-team",
                        "x-criticality": 0.97,
                        "required": ["id", "name"],
                        "properties": {
                            "id": {"type": "string", "format": "uuid"},
                            "name": {"type": "string"},
                            "tag": {"type": ["string", "null"]},
                            "category": {"$ref": "#/components/schemas/Category"},
                        },
                    },
                    "Category": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}},
                    },
                }
            },
        }
        graph = scan_sources({"api/openapi.json": json.dumps(document)})

        pet_id = "api/openapi.json#/components/schemas/Pet"
        cat_id = "api/openapi.json#/components/schemas/Category"
        self.assertNotIn("api/openapi.json", graph.nodes)  # per-component nodes
        self.assertIn(pet_id, graph.nodes)
        self.assertIn(cat_id, graph.nodes)
        pet = graph.nodes[pet_id]
        self.assertEqual(pet.kind, "schema_contract")
        self.assertEqual(pet.owner, "pets-team")
        self.assertEqual(pet.criticality, 0.97)
        for f in ("category", "id", "name", "tag"):
            self.assertIn(f, pet.fields)
        self.assertIn("id", pet.symbols)
        self.assertIn("name", pet.symbols)
        self.assertIn("name", graph.nodes[cat_id].fields)

    def test_openapi_v30_keeps_document_level_node(self) -> None:
        document = {
            "openapi": "3.0.3",
            "info": {"title": "Legacy", "version": "1"},
            "components": {"schemas": {"User": {"type": "object", "properties": {"name": {"type": "string"}}}}},
        }
        graph = scan_sources({"openapi.json": json.dumps(document)})
        self.assertIn("openapi.json", graph.nodes)
        self.assertNotIn("openapi.json#/components/schemas/User", graph.nodes)
        self.assertIn("name", graph.nodes["openapi.json"].fields)


class CrossLanguageRenameTests(unittest.TestCase):
    def test_field_rename_traced_across_typescript_python_openapi(self) -> None:
        before = scan_sources(_cross_language_files("name"), seed=42)
        after = scan_sources(_cross_language_files("fullName"), seed=42)

        self.assertIn(SCHEMA_ID, before.nodes)
        schema_before = before.nodes[SCHEMA_ID].fields
        schema_after = after.nodes[SCHEMA_ID].fields
        self.assertIn("name", schema_before)
        self.assertNotIn("name", schema_after)
        self.assertIn("fullName", schema_after)
        self.assertIn("fullName", after.nodes["services/user.ts"].fields)
        self.assertIn("fullName", after.nodes["services/billing_api.py"].fields)

        def joint(graph: DependencyGraph, field_name: str) -> Any:
            matches = [h for h in graph.hyperedges if h.hyperedge_id == "joint:User"]
            self.assertTrue(matches, f"no joint:User hyperedge; got {[h.hyperedge_id for h in graph.hyperedges]}")
            h = matches[0]
            self.assertEqual(h.shared_contract, SCHEMA_ID)
            self.assertIn(field_name, h.shared_fields)
            return h

        h_before = joint(before, "name")
        h_after = joint(after, "fullName")
        for member in ("services/user.ts", "services/billing_api.py", SCHEMA_ID):
            self.assertIn(member, h_before.members)
            self.assertIn(member, h_after.members)
        self.assertIn("services/user.ts", h_before.members)
        self.assertTrue(any(m.endswith(".ts") for m in h_before.members))
        self.assertTrue(any(m.endswith(".py") for m in h_before.members))
        self.assertIn("name", h_before.shared_fields)
        self.assertNotIn("name", h_after.shared_fields)

        impact = compute_impact(after, SCHEMA_ID, target_field="fullName")
        exposed = set(impact["exposed_nodes"])
        self.assertIn("services/user.ts", exposed)
        self.assertIn("services/billing_api.py", exposed)
        self.assertIn("tests/test_user_contract.py", exposed)
        self.assertTrue(any(j["hyperedge_id"] == "joint:User" for j in impact["joint_breaks"]))

    def test_output_is_deterministic_regardless_of_input_order(self) -> None:
        files = _cross_language_files("name")
        shuffled = dict(reversed(list(files.items())))
        first = _stable(scan_sources(files, seed=7))
        second = _stable(scan_sources(shuffled, seed=7))
        self.assertEqual(first, second)


class ScanWorkspaceTests(unittest.TestCase):
    def test_scan_workspace_picks_up_typescript_and_tsx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "user.ts").write_text("export interface User { name: string }\n", encoding="utf-8")
            (root / "src" / "app.tsx").write_text("export interface App { ready: boolean }\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "junk.ts").write_text("export interface Junk {}\n", encoding="utf-8")
            graph = scan_workspace(root)
        self.assertIn("src/user.ts", graph.nodes)
        self.assertIn("src/app.tsx", graph.nodes)
        self.assertNotIn("node_modules/junk.ts", graph.nodes)


if __name__ == "__main__":
    unittest.main()
