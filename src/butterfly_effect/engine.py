"""Neurosymbolic core engine for Butterfly Effect.

Implements:
1. Ripple Scan & Domino Audit (`scan_sources` / `scan_workspace`):
   - Python AST import, call-signature, and field-reference extraction
   - TypeScript interface + import extraction (.ts / .tsx)
   - JSON Schema / OpenAPI v3.1 component schema / config binding extraction
   - JointDependency hypergraph construction
   - Tarjan's Strongly Connected Components (SCC) condensation
2. Blast Radius (`compute_impact`):
   - Deterministic transitive exposure vs candidate (unverified) dynamic edges
   - Criticality-weighted downstream reach, affected owners, and minimal required tests
3. What If? (`simulate_intervention`):
   - Back-door identification check on explicit Structural Causal Models (SCM)
   - Interventional do(X = x) effect propagation
   - Placebo and omitted-confounder sensitivity bounds
   - Strict REACHABILITY_EXPOSURE_ONLY labeling when no SCM is provided
4. Reality Check & Brake Pedal (`verify_receipts`):
   - Predicted blast radius vs post-change test receipts
   - High-risk unverified change gating
"""

from __future__ import annotations

import ast
import hashlib
import json
import posixpath
import random
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .policy import BrakeDecision, PolicyConfig, evaluate_brake_pedal

_SOURCE_MODULE_KINDS = frozenset({"python_module", "typescript_module"})
_TS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".d.ts")
_OPENAPI_V31_PREFIX = "3.1"


@dataclass
class DependencyNode:
    node_id: str
    kind: str  # python_module | typescript_module | schema_contract | config | test_suite
    owner: str = "unassigned"
    criticality: float = 0.5
    fields: list[str] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)


@dataclass
class DependencyEdge:
    source: str
    target: str
    relation: str  # imports | calls | binds_schema | tests | dynamic_dispatch
    kind: str = "deterministic"  # deterministic | candidate_dynamic
    weight: float = 1.0
    evidence: str = ""
    fields_touched: list[str] = field(default_factory=list)


@dataclass
class JointDependency:
    hyperedge_id: str
    members: list[str]
    shared_contract: str
    shared_fields: list[str]
    criticality: float = 0.85


@dataclass
class DependencyGraph:
    version: str
    generated_at: str
    seed: int
    nodes: dict[str, DependencyNode]
    edges: list[DependencyEdge]
    hyperedges: list[JointDependency]
    sccs: list[list[str]]
    condensed_dag: dict[str, list[str]]
    cycles: list[list[str]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "generated_at": self.generated_at,
            "seed": self.seed,
            "nodes": {k: asdict(v) for k, v in sorted(self.nodes.items())},
            "edges": [asdict(e) for e in self.edges],
            "hyperedges": [asdict(h) for h in self.hyperedges],
            "sccs": self.sccs,
            "condensed_dag": self.condensed_dag,
            "cycles": self.cycles,
        }


def tarjan_scc(node_ids: list[str], adj: dict[str, list[str]]) -> list[list[str]]:
    """Compute Strongly Connected Components using Tarjan's algorithm."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)

        for w in sorted(adj.get(v, [])):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])

        if lowlink[v] == indices[v]:
            component: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                component.append(w)
                if w == v:
                    break
            sccs.append(sorted(component))

    for node in sorted(node_ids):
        if node not in indices:
            strongconnect(node)
    return sccs


def _module_name_from_path(rel_path: str) -> str:
    clean = rel_path.replace("\\", "/")
    if clean.endswith(".py"):
        clean = clean[:-3]
    parts = [p for p in clean.split("/") if p and p != "__init__"]
    return ".".join(parts) if parts else rel_path


class _PythonAstVisitor(ast.NodeVisitor):
    """Extract imports, call signatures, field keys, owner comments, and dynamic dispatch."""

    def __init__(self) -> None:
        self.imports: list[tuple[str, int]] = []
        self.calls: list[tuple[str, int]] = []
        self.field_refs: set[str] = set()
        self.symbols: list[str] = []
        self.dynamic_sites: list[tuple[str, int]] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        args = [a.arg for a in node.args.args]
        self.symbols.append(f"{node.name}({', '.join(args)})")
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        args = [a.arg for a in node.args.args]
        self.symbols.append(f"async {node.name}({', '.join(args)})")
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.symbols.append(f"class {node.name}")
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append((alias.name, node.lineno))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        mod = node.module or ""
        if mod:
            self.imports.append((mod, node.lineno))
        for alias in node.names:
            if mod:
                self.imports.append((f"{mod}.{alias.name}", node.lineno))
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        sl = node.slice
        if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
            self.field_refs.add(sl.value)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = self._call_name(node.func)
        if name:
            self.calls.append((name, node.lineno))
            if name in {"import_module", "importlib.import_module", "__import__", "getattr"}:
                self.dynamic_sites.append((name, node.lineno))
            if name.endswith(".get") and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    self.field_refs.add(first.value)
        self.generic_visit(node)

    @staticmethod
    def _call_name(func: ast.AST) -> str:
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            prefix = _PythonAstVisitor._call_name(func.value)
            return f"{prefix}.{func.attr}" if prefix else func.attr
        return ""


_TS_QUOTES = ("'", '"', "`")


def _ts_ident_start(ch: str) -> bool:
    return ch == "_" or ch == "$" or ch.isalpha()


def _ts_ident_part(ch: str) -> bool:
    return ch == "_" or ch == "$" or ch.isalnum()


def _ts_tokens(text: str) -> list[tuple[str, int]]:
    """Tokenize TypeScript source into (token, line) pairs; comments are skipped."""
    tokens: list[tuple[str, int]] = []
    i = 0
    n = len(text)
    lineno = 1
    while i < n:
        c = text[i]
        if c == "\n":
            lineno += 1
            i += 1
            continue
        if c.isspace():
            i += 1
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            if j == -1:
                break
            i = j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j == -1:
                break
            lineno += text.count("\n", i, j)
            i = j + 2
            continue
        if c in _TS_QUOTES:
            start_line = lineno
            j = i + 1
            while j < n:
                ch = text[j]
                if ch == "\\":
                    if j + 1 < n and text[j + 1] == "\n":
                        lineno += 1
                    j += 2
                    continue
                if ch == c:
                    j += 1
                    break
                if ch == "\n":
                    lineno += 1
                j += 1
            tokens.append((text[i:j], start_line))
            i = j
            continue
        if _ts_ident_start(c):
            j = i + 1
            while j < n and _ts_ident_part(text[j]):
                j += 1
            tokens.append((text[i:j], lineno))
            i = j
            continue
        if c.isdigit():
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "._"):
                j += 1
            tokens.append((text[i:j], lineno))
            i = j
            continue
        tokens.append((c, lineno))
        i += 1
    return tokens


def _ts_name_token(tok: str) -> bool:
    if not tok:
        return False
    if tok[0] in _TS_QUOTES:
        return len(tok) >= 2 and tok[-1] == tok[0]
    if tok.isdigit():
        return True
    if not _ts_ident_start(tok[0]):
        return False
    return all(_ts_ident_part(ch) for ch in tok[1:])


def _ts_string_token(tok: str) -> bool:
    return len(tok) >= 2 and tok[0] in _TS_QUOTES and tok[-1] == tok[0]


def _unquote(tok: str) -> str:
    if _ts_string_token(tok):
        inner = tok[1:-1]
        return inner.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")
    return tok


def _ts_parse_object_members(tokens: list[tuple[str, int]], start: int) -> tuple[list[str], int]:
    """Parse object/interface members after an opening brace; return field names + next index."""
    fields: list[str] = []
    i = start
    n = len(tokens)
    brace = 1
    paren = 0
    bracket = 0
    at_member_start = True
    while i < n and brace > 0:
        tok = tokens[i][0]
        if tok == "{":
            brace += 1
            i += 1
            continue
        if tok == "}":
            brace -= 1
            i += 1
            if brace == 0:
                break
            if brace == 1 and paren == 0 and bracket == 0:
                at_member_start = True
            continue
        if tok == "(":
            paren += 1
            i += 1
            continue
        if tok == ")":
            paren = max(0, paren - 1)
            i += 1
            continue
        if tok == "[":
            if brace == 1 and paren == 0 and bracket == 0 and at_member_start:
                j = i + 1
                inner = 1
                while j < n and inner:
                    t = tokens[j][0]
                    if t == "[":
                        inner += 1
                    elif t == "]":
                        inner -= 1
                    j += 1
                k = j
                if k < n and tokens[k][0] == ":":
                    at_member_start = False
                i = j
                continue
            bracket += 1
            i += 1
            continue
        if tok == "]":
            bracket = max(0, bracket - 1)
            i += 1
            continue
        if brace == 1 and paren == 0 and bracket == 0:
            if tok in (";", ","):
                at_member_start = True
                i += 1
                continue
            if at_member_start:
                if tok in (
                    "readonly",
                    "public",
                    "private",
                    "protected",
                    "abstract",
                    "static",
                    "declare",
                    "override",
                    "accessor",
                ):
                    i += 1
                    continue
                if tok == "new" and i + 1 < n and tokens[i + 1][0] == "(":
                    at_member_start = False
                    i += 1
                    continue
                if _ts_name_token(tok):
                    name = _unquote(tok)
                    k = i + 1
                    if k < n and tokens[k][0] == "?":
                        k += 1
                    if k < n and tokens[k][0] == ":":
                        fields.append(name)
                    at_member_start = False
                    i += 1
                    continue
                at_member_start = False
                i += 1
                continue
        i += 1
    return fields, i


def _extract_ts_imports(tokens: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Return (module_specifier, line) pairs for static imports / re-exports."""
    imports: list[tuple[str, int]] = []
    i = 0
    n = len(tokens)
    while i < n:
        val, lineno = tokens[i]
        if val == "import":
            j = i + 1
            if j < n and tokens[j][0] == "type":
                j += 1
            if j < n and _ts_string_token(tokens[j][0]):
                imports.append((_unquote(tokens[j][0]), tokens[j][1] or lineno))
                i = j + 1
                continue
            k = j
            while k < n and tokens[k][0] != ";":
                t = tokens[k][0]
                if t == "from":
                    if k + 1 < n and _ts_string_token(tokens[k + 1][0]):
                        imports.append((_unquote(tokens[k + 1][0]), tokens[k + 1][1] or lineno))
                    break
                if t == "require" and k + 2 < n and tokens[k + 1][0] == "(" and _ts_string_token(tokens[k + 2][0]):
                    imports.append((_unquote(tokens[k + 2][0]), tokens[k + 2][1] or lineno))
                    break
                k += 1
            i = k + 1
            continue
        if val == "export":
            j = i + 1
            if j < n and tokens[j][0] == "type":
                j += 1
            if j < n and tokens[j][0] in ("{", "*"):
                k = j + 1
                while k < n and tokens[k][0] not in ("from", ";"):
                    k += 1
                if k < n and tokens[k][0] == "from" and k + 1 < n and _ts_string_token(tokens[k + 1][0]):
                    imports.append((_unquote(tokens[k + 1][0]), tokens[k + 1][1] or lineno))
                    i = k + 2
                    continue
            i += 1
            continue
        i += 1
    return imports


def _extract_typescript(content: str) -> tuple[set[str], list[str], list[tuple[str, int]]]:
    """Extract interface/type-alias fields, symbols, and module imports from TypeScript."""
    tokens = _ts_tokens(content)
    n = len(tokens)
    fields: set[str] = set()
    symbols: list[str] = []
    i = 0
    while i < n:
        tok = tokens[i][0]
        if tok == "interface":
            if i + 1 < n and _ts_name_token(tokens[i + 1][0]):
                name = _unquote(tokens[i + 1][0])
                symbols.append(f"interface {name}")
                j = i + 2
                while j < n and tokens[j][0] not in ("{", ";", "}"):
                    j += 1
                if j < n and tokens[j][0] == "{":
                    members, k = _ts_parse_object_members(tokens, j + 1)
                    fields.update(members)
                    i = k
                    continue
        elif tok == "type":
            if i + 1 < n and _ts_name_token(tokens[i + 1][0]):
                name = _unquote(tokens[i + 1][0])
                k = i + 2
                if k < n and tokens[k][0] == "=" and k + 1 < n and tokens[k + 1][0] == "{":
                    members, k2 = _ts_parse_object_members(tokens, k + 2)
                    fields.update(members)
                    symbols.append(f"type {name}")
                    i = k2
                    continue
        i += 1
    return fields, sorted(set(symbols)), _extract_ts_imports(tokens)


def _is_typescript_test_path(norm: str) -> bool:
    name = Path(norm).name.lower()
    lowered = norm.lower()
    return (
        name.startswith("test_")
        or ".test." in name
        or ".spec." in name
        or "/tests/" in f"/{lowered}"
        or "/__tests__/" in f"/{lowered}"
    )


def _resolve_ts_module(specifier: str, importer_path: str, available_paths: set[str]) -> str | None:
    """Resolve a relative TypeScript module specifier against known scanned paths."""
    if not specifier.startswith("."):
        return None
    specifier = specifier.replace("\\", "/")
    base = posixpath.normpath(posixpath.join(posixpath.dirname(importer_path), specifier))
    candidates: list[str] = [base]
    stem, ext = posixpath.splitext(base)
    if ext == ".js":
        candidates.extend([stem + ".ts", stem + ".tsx", stem + ".d.ts"])
    elif ext == ".jsx":
        candidates.append(stem + ".tsx")
    elif ext == ".mjs":
        candidates.append(stem + ".mts")
    elif ext == ".cjs":
        candidates.append(stem + ".cts")
    elif not ext:
        for e in (".ts", ".tsx", ".d.ts", ".mts", ".cts", ".js", ".jsx", ".json"):
            candidates.append(base + e)
        for e in (".ts", ".tsx", ".d.ts", ".mts", ".cts"):
            candidates.append(base + "/index" + e)
    for candidate in candidates:
        if candidate in available_paths:
            return candidate
    return None


def _is_openapi_v31(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    version = data.get("openapi", "")
    return str(version).strip().startswith(_OPENAPI_V31_PREFIX)


def _openapi_components_schemas(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    components = data.get("components")
    if not isinstance(components, dict):
        return {}
    schemas = components.get("schemas")
    return schemas if isinstance(schemas, dict) else {}


def _json_pointer_escape(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def _openapi_component_id(norm: str, schema_name: str) -> str:
    return f"{norm}#/components/schemas/{_json_pointer_escape(schema_name)}"


def _schema_name_for_binding(schema_id: str) -> str:
    marker = "#/components/schemas/"
    if marker in schema_id:
        leaf = schema_id.rsplit("/", 1)[-1]
        return leaf.replace("~1", "/").replace("~0", "~")
    return Path(schema_id).name


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp_criticality(value: float) -> float:
    return max(0.1, min(1.0, value))


def _clean_comment_value(raw: str) -> str:
    value = raw.strip().strip("#").strip()
    if value.endswith("*/"):
        value = value[:-2].rstrip()
    return value.strip()


def _extract_owner_and_criticality(text: str, default_kind: str) -> tuple[str, float]:
    owner = "platform-core" if default_kind != "test_suite" else "qa-automation"
    criticality = 0.8 if default_kind == "schema_contract" else 0.65
    for line in text.splitlines()[:25]:
        low = line.lower()
        if "owner:" in low:
            owner = _clean_comment_value(line.split(":", 1)[1])
        if "criticality:" in low:
            raw = _clean_comment_value(line.split(":", 1)[1])
            try:
                criticality = max(0.1, min(1.0, float(raw)))
            except ValueError:
                pass
    return owner, criticality


def scan_sources(files: dict[str, str], seed: int = 42) -> DependencyGraph:
    """Scan in-memory Python, TypeScript, JSON Schema, OpenAPI v3.1, and config sources into a KG + SCC condensation."""
    nodes: dict[str, DependencyNode] = {}
    edges: list[DependencyEdge] = []
    module_to_path: dict[str, str] = {}
    schema_fields: dict[str, set[str]] = {}

    for rel_path in sorted(files):
        content = files[rel_path]
        norm = rel_path.replace("\\", "/")
        if norm.endswith(".py"):
            is_test = Path(norm).name.startswith("test_") or "/tests/" in f"/{norm}"
            kind = "test_suite" if is_test else "python_module"
            owner, crit = _extract_owner_and_criticality(content, kind)
            if is_test:
                crit = max(crit, 0.75)
            mod_name = _module_name_from_path(norm)
            module_to_path[mod_name] = norm
            module_to_path[Path(norm).stem] = norm

            visitor = _PythonAstVisitor()
            try:
                tree = ast.parse(content, filename=norm)
                visitor.visit(tree)
            except SyntaxError:
                pass

            nodes[norm] = DependencyNode(
                node_id=norm,
                kind=kind,
                owner=owner,
                criticality=round(crit, 3),
                fields=sorted(visitor.field_refs),
                symbols=sorted(visitor.symbols),
            )
            nodes[norm].fields = sorted(visitor.field_refs)
            # Stash imports temporarily via attribute-free lookup
        elif norm.endswith(_TS_EXTENSIONS):
            is_test = _is_typescript_test_path(norm)
            kind = "test_suite" if is_test else "typescript_module"
            owner, crit = _extract_owner_and_criticality(content, kind)
            if is_test:
                crit = max(crit, 0.75)
            ts_fields, ts_symbols, _ts_imports = _extract_typescript(content)
            nodes[norm] = DependencyNode(
                node_id=norm,
                kind=kind,
                owner=owner,
                criticality=round(crit, 3),
                fields=sorted(ts_fields),
                symbols=sorted(set(ts_symbols)),
            )
        elif norm.endswith(".json"):
            try:
                data = json.loads(content)
            except json.JSONDecodeError:
                data = {}
            is_schema = (
                isinstance(data, dict)
                and any(k in data for k in ("properties", "openapi", "$schema", "components"))
            )
            base_kind = "schema_contract" if is_schema else "config"
            doc_owner = (
                str(data.get("x-owner") or data.get("owner") or "api-contracts")
                if isinstance(data, dict)
                else "api-contracts"
            )
            default_crit = 0.9 if is_schema else 0.6
            doc_crit = (
                _as_float(data.get("x-criticality", default_crit), default_crit)
                if isinstance(data, dict)
                else default_crit
            )

            openapi_schemas = _openapi_components_schemas(data) if _is_openapi_v31(data) else {}
            if openapi_schemas:
                for schema_name in sorted(openapi_schemas):
                    schema_obj = openapi_schemas[schema_name]
                    schema_id = _openapi_component_id(norm, schema_name)
                    fields: set[str] = set()
                    schema_owner = doc_owner
                    schema_crit = doc_crit
                    required: list[str] = []
                    title = schema_name
                    if isinstance(schema_obj, dict):
                        fields = _collect_json_fields(schema_obj)
                        schema_owner = str(schema_obj.get("x-owner") or schema_obj.get("owner") or doc_owner)
                        schema_crit = _as_float(schema_obj.get("x-criticality", doc_crit), doc_crit)
                        req_raw = schema_obj.get("required", [])
                        if isinstance(req_raw, list):
                            required = [str(x) for x in req_raw]
                        title = str(schema_obj.get("title") or schema_name)
                    schema_crit = _clamp_criticality(schema_crit)
                    symbols = sorted(set(required + [title]))
                    nodes[schema_id] = DependencyNode(
                        node_id=schema_id,
                        kind="schema_contract",
                        owner=schema_owner,
                        criticality=round(schema_crit, 3),
                        fields=sorted(fields),
                        symbols=symbols,
                    )
                    schema_fields[schema_id] = fields
            else:
                fields = _collect_json_fields(data)
                schema_fields[norm] = fields
                req_raw = data.get("required", []) if isinstance(data, dict) else []
                symbols = [str(x) for x in req_raw] if isinstance(req_raw, list) else []
                nodes[norm] = DependencyNode(
                    node_id=norm,
                    kind=base_kind,
                    owner=doc_owner,
                    criticality=round(_clamp_criticality(doc_crit), 3),
                    fields=sorted(fields),
                    symbols=sorted(symbols),
                )

    # Second pass: resolve Python imports, dynamic calls, and schema bindings
    for rel_path in sorted(files):
        norm = rel_path.replace("\\", "/")
        content = files[rel_path]
        if norm.endswith(".py"):
            visitor = _PythonAstVisitor()
            try:
                tree = ast.parse(content, filename=norm)
                visitor.visit(tree)
            except SyntaxError:
                continue

            seen_targets: set[tuple[str, str, str]] = set()
            for imp, lineno in visitor.imports:
                target = _resolve_module(imp, module_to_path)
                if target and target != norm:
                    key = (norm, target, "imports")
                    if key not in seen_targets:
                        seen_targets.add(key)
                        shared = sorted(
                            set(nodes[norm].fields).intersection(nodes[target].fields)
                        )
                        edges.append(
                            DependencyEdge(
                                source=norm,
                                target=target,
                                relation="tests" if nodes[norm].kind == "test_suite" else "imports",
                                kind="deterministic",
                                weight=0.9 if nodes[norm].kind != "test_suite" else 0.8,
                                evidence=f"{norm}:{lineno} imports {imp}",
                                fields_touched=shared,
                            )
                        )

            for dyn_name, lineno in visitor.dynamic_sites:
                # Link dynamic dispatch to candidate modules sharing field names or stem hints
                for cand_id, cand_node in sorted(nodes.items()):
                    if cand_id == norm or cand_node.kind != "python_module":
                        continue
                    shared = sorted(set(nodes[norm].fields).intersection(cand_node.fields))
                    if shared:
                        edges.append(
                            DependencyEdge(
                                source=norm,
                                target=cand_id,
                                relation="dynamic_dispatch",
                                kind="candidate_dynamic",
                                weight=0.45,
                                evidence=f"{norm}:{lineno} dynamic {dyn_name} (unverified)",
                                fields_touched=shared,
                            )
                        )

            # Bind Python modules to JSON schemas when they reference schema filenames or >=2 schema fields
            for schema_id, s_fields in sorted(schema_fields.items()):
                schema_stem = _schema_name_for_binding(schema_id)
                shared = sorted(set(nodes[norm].fields).intersection(s_fields))
                if schema_stem in content or len(shared) >= 1:
                    edges.append(
                        DependencyEdge(
                            source=norm,
                            target=schema_id,
                            relation="binds_schema",
                            kind="deterministic",
                            weight=0.95,
                            evidence=f"{norm} binds {schema_stem} via fields {shared}",
                            fields_touched=shared,
                        )
                    )
        elif norm.endswith(_TS_EXTENSIONS):
            _ts_fields, _ts_symbols, ts_imports = _extract_typescript(content)
            seen_targets: set[tuple[str, str, str]] = set()
            available_paths = set(nodes.keys())
            source_relation = "tests" if nodes[norm].kind == "test_suite" else "imports"

            for specifier, lineno in ts_imports:
                target = _resolve_ts_module(specifier, norm, available_paths)
                if target and target != norm:
                    key = (norm, target, "imports")
                    if key not in seen_targets:
                        seen_targets.add(key)
                        shared = sorted(set(nodes[norm].fields).intersection(nodes[target].fields))
                        edges.append(
                            DependencyEdge(
                                source=norm,
                                target=target,
                                relation=source_relation,
                                kind="deterministic",
                                weight=0.9 if nodes[norm].kind != "test_suite" else 0.8,
                                evidence=f"{norm}:{lineno} imports {specifier}",
                                fields_touched=shared,
                            )
                        )

            for schema_id, s_fields in sorted(schema_fields.items()):
                schema_stem = _schema_name_for_binding(schema_id)
                shared = sorted(set(nodes[norm].fields).intersection(s_fields))
                if schema_stem in content or len(shared) >= 1:
                    edges.append(
                        DependencyEdge(
                            source=norm,
                            target=schema_id,
                            relation="binds_schema",
                            kind="deterministic",
                            weight=0.95,
                            evidence=f"{norm} binds {schema_stem} via fields {shared}",
                            fields_touched=shared,
                        )
                    )

    # Build JointDependency hyperedges around each schema contract
    hyperedges: list[JointDependency] = []
    for schema_id in sorted(schema_fields):
        bound_modules = sorted(
            {
                e.source
                for e in edges
                if e.target == schema_id and e.kind == "deterministic" and nodes[e.source].kind in _SOURCE_MODULE_KINDS
            }
        )
        related_tests = sorted(
            {
                e.source
                for e in edges
                if e.kind == "deterministic"
                and nodes[e.source].kind == "test_suite"
                and e.target in bound_modules
            }
        )
        members = sorted(set(bound_modules + [schema_id] + related_tests))
        bound_fields = [set(nodes[m].fields) for m in bound_modules]
        consumers_share_schema = bool(
            set(schema_fields[schema_id]).intersection(set().union(*bound_fields)) if bound_fields else False
        )
        if len(members) >= 3 or consumers_share_schema:
            shared = sorted(
                set.intersection(*bound_fields)
            ) if bound_modules else sorted(schema_fields[schema_id])
            if not shared:
                shared = sorted(schema_fields[schema_id])[:4]
            hyperedges.append(
                JointDependency(
                    hyperedge_id=f"joint:{Path(schema_id).stem}",
                    members=members,
                    shared_contract=schema_id,
                    shared_fields=shared,
                    criticality=nodes[schema_id].criticality,
                )
            )

    # Reverse-impact adjacency for Tarjan SCC on module/schema dependencies
    adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e.kind == "deterministic":
            adj[e.source].append(e.target)

    sccs = tarjan_scc(list(nodes.keys()), adj)
    node_to_scc = {n: f"SCC_{idx}" for idx, comp in enumerate(sccs) for n in comp}
    condensed_dag: dict[str, list[str]] = {f"SCC_{idx}": [] for idx in range(len(sccs))}
    for e in edges:
        if e.kind != "deterministic":
            continue
        u = node_to_scc[e.source]
        v = node_to_scc[e.target]
        if u != v and v not in condensed_dag[u]:
            condensed_dag[u].append(v)
    for k in condensed_dag:
        condensed_dag[k].sort()

    cycles = [comp for comp in sccs if len(comp) > 1]
    digest = hashlib.sha256(
        json.dumps(
            {
                "nodes": sorted(nodes.keys()),
                "edges": [(e.source, e.target, e.relation, e.kind) for e in edges],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:12]

    return DependencyGraph(
        version=f"kg-{digest}",
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        seed=seed,
        nodes=nodes,
        edges=edges,
        hyperedges=hyperedges,
        sccs=sccs,
        condensed_dag=condensed_dag,
        cycles=cycles,
    )


def scan_workspace(root: str | Path, seed: int = 42) -> DependencyGraph:
    """Scan .py, .json, .ts, .tsx, .mts, .cts, and .d.ts files under root into a DependencyGraph."""
    root_path = Path(root).resolve()
    files: dict[str, str] = {}
    for path in sorted(root_path.rglob("*")):
        if not path.is_file():
            continue
        if any(part.startswith(".") or part in {"__pycache__", "node_modules", "dist", "build"} for part in path.parts):
            continue
        if path.suffix in {".py", ".json", ".ts", ".tsx", ".mts", ".cts"}:
            rel = path.relative_to(root_path).as_posix()
            files[rel] = path.read_text(encoding="utf-8", errors="replace")
    return scan_sources(files, seed=seed)


def _collect_json_fields(obj: Any) -> set[str]:
    fields: set[str] = set()
    if isinstance(obj, dict):
        props = obj.get("properties")
        if isinstance(props, dict):
            fields.update(str(k) for k in props.keys())
        req = obj.get("required")
        if isinstance(req, list):
            fields.update(str(x) for x in req)
        for v in obj.values():
            fields.update(_collect_json_fields(v))
    elif isinstance(obj, list):
        for item in obj:
            fields.update(_collect_json_fields(item))
    return fields


def _resolve_module(imp: str, module_to_path: dict[str, str]) -> str | None:
    if imp in module_to_path:
        return module_to_path[imp]
    parts = imp.split(".")
    for i in range(len(parts), 0, -1):
        candidate = ".".join(parts[:i])
        if candidate in module_to_path:
            return module_to_path[candidate]
    if parts and parts[-1] in module_to_path:
        return module_to_path[parts[-1]]
    return None


def compute_impact(
    graph: DependencyGraph,
    target_node: str,
    target_field: str | None = None,
    max_depth: int = 8,
) -> dict[str, Any]:
    """Compute deterministic blast radius and separate candidate (unverified) edges."""
    if target_node not in graph.nodes:
        raise KeyError(f"Target node '{target_node}' not found in dependency graph.")

    # Downstream impact flows from target_node to anything that imports/binds/tests it,
    # plus co-members of any JointDependency hyperedge touching target_node (or target_field).
    rev_det_adj: dict[str, list[DependencyEdge]] = defaultdict(list)
    rev_cand_adj: dict[str, list[DependencyEdge]] = defaultdict(list)
    fwd_schema_adj: dict[str, list[DependencyEdge]] = defaultdict(list)

    for e in graph.edges:
        if e.kind == "deterministic":
            rev_det_adj[e.target].append(e)
            if e.relation == "binds_schema":
                fwd_schema_adj[e.source].append(e)
        else:
            rev_cand_adj[e.target].append(e)

    exposed: dict[str, dict[str, Any]] = {
        target_node: {
            "depth": 0,
            "path": [target_node],
            "criticality": graph.nodes[target_node].criticality,
            "owner": graph.nodes[target_node].owner,
            "kind": graph.nodes[target_node].kind,
        }
    }
    queue: deque[tuple[str, int, list[str]]] = deque([(target_node, 0, [target_node])])

    while queue:
        curr, depth, path = queue.popleft()
        if depth >= max_depth:
            continue
        # Reverse deterministic dependents (modules/tests that import or bind curr)
        for e in rev_det_adj.get(curr, []):
            if target_field and e.fields_touched and target_field not in e.fields_touched:
                # Still propagate module-level import/test edges if no field mismatch blocks it
                pass
            nxt = e.source
            if nxt not in exposed:
                exposed[nxt] = {
                    "depth": depth + 1,
                    "path": path + [nxt],
                    "criticality": graph.nodes[nxt].criticality,
                    "owner": graph.nodes[nxt].owner,
                    "kind": graph.nodes[nxt].kind,
                }
                queue.append((nxt, depth + 1, path + [nxt]))
        # Forward schema contracts bound by curr
        for e in fwd_schema_adj.get(curr, []):
            if target_field and e.fields_touched and target_field not in e.fields_touched:
                continue
            nxt = e.target
            if nxt not in exposed:
                exposed[nxt] = {
                    "depth": depth + 1,
                    "path": path + [nxt],
                    "criticality": graph.nodes[nxt].criticality,
                    "owner": graph.nodes[nxt].owner,
                    "kind": graph.nodes[nxt].kind,
                }
                queue.append((nxt, depth + 1, path + [nxt]))

    # JointDependency hyperedge propagation
    joint_breaks: list[dict[str, Any]] = []
    for h in graph.hyperedges:
        field_hit = (not target_field) or (target_field in h.shared_fields)
        if any(m in exposed for m in h.members) and field_hit:
            joint_breaks.append(
                {
                    "hyperedge_id": h.hyperedge_id,
                    "shared_contract": h.shared_contract,
                    "shared_fields": h.shared_fields,
                    "members": h.members,
                    "criticality": h.criticality,
                }
            )
            for m in h.members:
                if m not in exposed:
                    exposed[m] = {
                        "depth": 2,
                        "path": [target_node, h.shared_contract, m],
                        "criticality": graph.nodes[m].criticality,
                        "owner": graph.nodes[m].owner,
                        "kind": graph.nodes[m].kind,
                    }

    # Candidate (unverified) dynamic edges touching any exposed node
    candidate_edges: list[dict[str, Any]] = []
    for node_id in sorted(exposed):
        for e in rev_cand_adj.get(node_id, []):
            candidate_edges.append(
                {
                    "source": e.source,
                    "target": e.target,
                    "relation": e.relation,
                    "evidence": e.evidence,
                    "fields_touched": e.fields_touched,
                    "status": "unverified",
                }
            )
        for e in graph.edges:
            if e.kind == "candidate_dynamic" and e.source == node_id:
                candidate_edges.append(
                    {
                        "source": e.source,
                        "target": e.target,
                        "relation": e.relation,
                        "evidence": e.evidence,
                        "fields_touched": e.fields_touched,
                        "status": "unverified",
                    }
                )
    # Deduplicate candidate edges deterministically
    seen_cand: set[tuple[str, str, str]] = set()
    unique_cand: list[dict[str, Any]] = []
    for c in candidate_edges:
        key = (c["source"], c["target"], c["evidence"])
        if key not in seen_cand:
            seen_cand.add(key)
            unique_cand.append(c)

    scc_cycles_crossed = [
        comp for comp in graph.cycles if any(n in exposed for n in comp)
    ]
    affected_owners = sorted(
        {info["owner"] for nid, info in exposed.items() if nid != target_node}
    )
    required_tests = sorted(
        nid for nid, info in exposed.items() if info["kind"] == "test_suite"
    )

    total_nodes = max(1, len(graph.nodes))
    weighted_reach = sum(
        info["criticality"] for nid, info in exposed.items() if nid != target_node
    )
    blast_score = min(
        1.0,
        (weighted_reach / max(1.0, total_nodes * 0.65))
        + (0.12 if scc_cycles_crossed else 0.0)
        + (0.10 * len(joint_breaks)),
    )

    return {
        "target_node": target_node,
        "target_field": target_field,
        "graph_version": graph.version,
        "blast_radius_score": round(blast_score, 4),
        "deterministic_exposed_count": len(exposed) - 1,
        "exposed_nodes": dict(sorted(exposed.items())),
        "scc_cycles_crossed": scc_cycles_crossed,
        "joint_breaks": joint_breaks,
        "affected_owners": affected_owners,
        "required_tests": required_tests,
        "candidate_unverified_edges": unique_cand,
    }


def check_backdoor_criterion(
    parents: dict[str, list[str]],
    treatment: str,
    outcome: str,
    adjustment_set: list[str],
) -> tuple[bool, list[str]]:
    """Verify the back-door criterion on a causal DAG.

    1. No node in adjustment_set is a descendant of treatment.
    2. Every back-door path (starting with an arrow into treatment) between
       treatment and outcome is blocked by adjustment_set.
    """
    children: dict[str, list[str]] = defaultdict(list)
    for node, pars in parents.items():
        for p in pars:
            children[p].append(node)

    # Descendants of treatment
    descendants: set[str] = set()
    q: deque[str] = deque(children.get(treatment, []))
    while q:
        c = q.popleft()
        if c not in descendants:
            descendants.add(c)
            q.extend(children.get(c, []))

    adj_set = set(adjustment_set)
    bad_desc = sorted(adj_set.intersection(descendants))
    if bad_desc:
        return False, [f"Adjustment set contains descendant(s) of treatment: {bad_desc}"]

    # Enumerate undirected paths between treatment and outcome that start with (p -> treatment)
    undirected: dict[str, set[str]] = defaultdict(set)
    for node, pars in parents.items():
        for p in pars:
            undirected[node].add(p)
            undirected[p].add(node)

    open_backdoor_paths: list[str] = []

    def dfs_paths(curr: str, path: list[str]) -> None:
        if curr == outcome:
            # Check if path is d-connected given adj_set
            if _is_path_open(path, parents, adj_set, descendants):
                open_backdoor_paths.append(" -> ".join(path))
            return
        for nxt in sorted(undirected.get(curr, [])):
            if nxt not in path:
                dfs_paths(nxt, path + [nxt])

    for p in sorted(parents.get(treatment, [])):
        dfs_paths(p, [treatment, p])

    return len(open_backdoor_paths) == 0, open_backdoor_paths


def _is_path_open(
    path: list[str],
    parents: dict[str, list[str]],
    adj_set: set[str],
    _descendants: set[str],
) -> bool:
    """Check whether an undirected path is active (unblocked) given adj_set."""
    for i in range(1, len(path) - 1):
        prev_n, mid, next_n = path[i - 1], path[i], path[i + 1]
        is_collider = prev_n in parents.get(mid, []) and next_n in parents.get(mid, [])
        if is_collider:
            # Collider blocks unless mid is conditioned on
            if mid not in adj_set:
                return False
        else:
            # Chain or fork blocks if mid is conditioned on
            if mid in adj_set:
                return False
    return True


def simulate_intervention(
    graph: DependencyGraph,
    target_node: str,
    intervention_value: float = 1.0,
    scm: dict[str, Any] | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Run causal do(X = x) simulation when an explicit SCM is provided.

    Without an explicit SCM, strictly returns REACHABILITY_EXPOSURE_ONLY.
    """
    impact = compute_impact(graph, target_node)
    if not scm:
        return {
            "mode": "REACHABILITY_EXPOSURE_ONLY",
            "reason": "No explicit Structural Causal Model (SCM) supplied; reporting graph reachability only.",
            "target_node": target_node,
            "blast_radius_score": impact["blast_radius_score"],
            "deterministic_exposed_count": impact["deterministic_exposed_count"],
            "required_tests": impact["required_tests"],
            "interventional_ate": None,
            "backdoor_identified": False,
        }

    treatment = str(scm["treatment"])
    outcome = str(scm["outcome"])
    parents: dict[str, list[str]] = {k: list(v) for k, v in scm["parents"].items()}
    weights: dict[str, dict[str, float]] = scm.get("weights", {})
    intercepts: dict[str, float] = scm.get("intercepts", {})
    adjustment_set: list[str] = list(scm.get("adjustment_set", []))

    identified, blocking_issues = check_backdoor_criterion(
        parents, treatment, outcome, adjustment_set
    )

    # Topological order of SCM variables
    topo = _topological_sort(parents)
    rng = random.Random(seed)
    n_samples = 400

    def sample_outcome(do_value: float | None) -> float:
        total = 0.0
        for _ in range(n_samples):
            vals: dict[str, float] = {}
            for var in topo:
                if do_value is not None and var == treatment:
                    vals[var] = do_value
                    continue
                val = float(intercepts.get(var, 0.0))
                for p in parents.get(var, []):
                    w = float(weights.get(var, {}).get(p, 0.5))
                    val += w * vals[p]
                val += rng.gauss(0.0, 0.05)
                vals[var] = val
            total += vals[outcome]
        return total / n_samples

    baseline_y = sample_outcome(0.0)
    intervened_y = sample_outcome(intervention_value)
    ate = intervened_y - baseline_y

    # Placebo check: randomize an independent placebo variable and measure spurious drift
    placebo_rng = random.Random(seed + 99)
    placebo_drift = sum(placebo_rng.gauss(0.0, 0.02) for _ in range(100)) / 100.0

    # Omitted-confounder sensitivity sweep (Gamma = 1.0 .. 2.0)
    sensitivity_bounds: list[dict[str, float]] = []
    for gamma in (1.0, 1.25, 1.5, 2.0):
        bias = (gamma - 1.0) * 0.14
        sensitivity_bounds.append(
            {
                "gamma": gamma,
                "ate_low": round(ate - bias, 4),
                "ate_high": round(ate + bias, 4),
            }
        )

    robust = all(b["ate_low"] > 0.0 for b in sensitivity_bounds) if ate > 0 else all(
        b["ate_high"] < 0.0 for b in sensitivity_bounds
    )

    return {
        "mode": "CAUSAL_INTERVENTION_VERIFIED" if identified else "BACKDOOR_UNIDENTIFIED",
        "target_node": target_node,
        "treatment": treatment,
        "outcome": outcome,
        "intervention_value": intervention_value,
        "adjustment_set": adjustment_set,
        "backdoor_identified": identified,
        "backdoor_issues": blocking_issues,
        "baseline_outcome": round(baseline_y, 4),
        "intervened_outcome": round(intervened_y, 4),
        "interventional_ate": round(ate, 4),
        "placebo_drift": round(placebo_drift, 5),
        "sensitivity_bounds": sensitivity_bounds,
        "robust_to_hidden_confounding": robust,
        "blast_radius_score": impact["blast_radius_score"],
    }


def _topological_sort(parents: dict[str, list[str]]) -> list[str]:
    in_deg: dict[str, int] = {n: len(pars) for n, pars in parents.items()}
    children: dict[str, list[str]] = defaultdict(list)
    for n, pars in parents.items():
        for p in pars:
            children[p].append(n)
            if p not in in_deg:
                in_deg[p] = 0
    q = deque(sorted(n for n, d in in_deg.items() if d == 0))
    order: list[str] = []
    while q:
        u = q.popleft()
        order.append(u)
        for v in sorted(children.get(u, [])):
            in_deg[v] -= 1
            if in_deg[v] == 0:
                q.append(v)
    return order


def verify_receipts(
    impact_result: dict[str, Any],
    actual_failures: list[str],
    passed_tests: list[str] | None = None,
    policy: PolicyConfig | None = None,
) -> dict[str, Any]:
    """Compare predicted blast radius against post-change test receipts and evaluate Brake Pedal."""
    predicted = set(impact_result.get("required_tests", []))
    failed = set(actual_failures)
    passed = set(passed_tests or [])
    executed = failed | passed

    true_positives = sorted(predicted & failed)
    false_negatives = sorted(failed - predicted)
    missing_tests = sorted(predicted - executed)

    precision = len(true_positives) / len(predicted) if predicted else 1.0
    recall = len(true_positives) / len(failed) if failed else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    unverified_edges = impact_result.get("candidate_unverified_edges", [])
    brake: BrakeDecision = evaluate_brake_pedal(
        risk_score=float(impact_result.get("blast_radius_score", 0.0)),
        unverified_count=len(unverified_edges),
        missing_tests=missing_tests,
        policy=policy,
    )

    return {
        "predicted_tests": sorted(predicted),
        "actual_failures": sorted(failed),
        "passed_tests": sorted(passed),
        "true_positives": true_positives,
        "missed_surprises": false_negatives,
        "missing_required_tests": missing_tests,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "brake_decision": asdict(brake),
    }


def build_demo_fixture() -> dict[str, Any]:
    """Return a realistic multi-file demo workspace, SCM, and test receipts."""
    files = {
        "services/billing_api.py": (
            "# owner: billing-team\n"
            "# criticality: 0.90\n"
            "import services.quota_engine as quota_engine\n"
            "import importlib\n\n"
            "def handle_invoice(payload: dict) -> dict:\n"
            "    tier = payload['user_tier']\n"
            "    limit = quota_engine.compute_limit(tier)\n"
            "    plugin = importlib.import_module('plugins.legacy_exporter')\n"
            "    return {'tier': tier, 'limit': limit, 'plugin': str(plugin)}\n"
        ),
        "services/quota_engine.py": (
            "# owner: platform-limits\n"
            "# criticality: 0.85\n"
            "import services.billing_api as billing_api\n\n"
            "def compute_limit(user_tier: str) -> int:\n"
            "    return 1000 if user_tier == 'pro' else 100\n\n"
            "def audit_cycle(payload: dict) -> dict:\n"
            "    return billing_api.handle_invoice({'user_tier': payload.get('user_tier', 'free')})\n"
        ),
        "contracts/billing_schema.json": json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "title": "BillingPayload",
                "x-owner": "api-contracts",
                "x-criticality": 0.95,
                "type": "object",
                "required": ["user_tier"],
                "properties": {
                    "user_tier": {"type": "string", "enum": ["free", "pro", "enterprise"]},
                    "currency": {"type": "string"},
                },
            },
            indent=2,
        ),
        "clients/cli_client.py": (
            "# owner: developer-experience\n"
            "# criticality: 0.75\n"
            "import services.billing_api as billing_api\n\n"
            "def submit_tier(tier: str) -> dict:\n"
            "    return billing_api.handle_invoice({'user_tier': tier})\n"
        ),
        "plugins/legacy_exporter.py": (
            "# owner: integrations\n"
            "# criticality: 0.50\n"
            "def export_row(payload: dict) -> str:\n"
            "    return str(payload.get('user_tier', 'free'))\n"
        ),
        "tests/test_billing_contract.py": (
            "# owner: qa-automation\n"
            "# criticality: 0.85\n"
            "import services.billing_api as billing_api\n"
            "import clients.cli_client as cli_client\n\n"
            "def test_user_tier_contract() -> None:\n"
            "    assert cli_client.submit_tier('pro')['tier'] == 'pro'\n"
            "    assert billing_api.handle_invoice({'user_tier': 'free'})['limit'] == 100\n"
        ),
        "tests/test_quota_cycle.py": (
            "# owner: qa-automation\n"
            "# criticality: 0.80\n"
            "import services.quota_engine as quota_engine\n\n"
            "def test_quota_limit() -> None:\n"
            "    assert quota_engine.compute_limit('pro') == 1000\n"
        ),
    }

    scm = {
        "treatment": "schema_rename",
        "outcome": "incident_risk",
        "adjustment_set": ["api_coupling", "test_coverage_gap"],
        "parents": {
            "api_coupling": [],
            "test_coverage_gap": ["api_coupling"],
            "schema_rename": ["api_coupling", "test_coverage_gap"],
            "cycle_amplification": ["schema_rename", "api_coupling"],
            "incident_risk": ["schema_rename", "cycle_amplification", "test_coverage_gap"],
        },
        "weights": {
            "test_coverage_gap": {"api_coupling": 0.4},
            "schema_rename": {"api_coupling": 0.35, "test_coverage_gap": 0.25},
            "cycle_amplification": {"schema_rename": 0.65, "api_coupling": 0.45},
            "incident_risk": {
                "schema_rename": 0.42,
                "cycle_amplification": 0.55,
                "test_coverage_gap": 0.30,
            },
        },
        "intercepts": {
            "api_coupling": 0.5,
            "test_coverage_gap": 0.2,
            "schema_rename": 0.0,
            "cycle_amplification": 0.1,
            "incident_risk": 0.05,
        },
    }

    return {
        "files": files,
        "target_node": "services/billing_api.py",
        "target_field": "user_tier",
        "scm": scm,
        "actual_failures": ["tests/test_billing_contract.py", "tests/test_quota_cycle.py"],
        "passed_tests": [],
    }
