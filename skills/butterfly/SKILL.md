---
name: butterfly
description: Trace how a single code, schema, or config change ripples across dependency cycles, JointDependency hyperedges, causal DAGs, and verification tests. Use when assessing blast radius, SCC cycles, or do-calculus sensitivity before merging changes.
---

# Butterfly Effect (`/butterfly`)

> *One small change. A whole lot of consequences.*

Butterfly Effect maps how a seemingly tiny edit (renaming a payload field, altering a function signature, or tweaking a schema) propagates through Python AST imports, JSON Schema / OpenAPI contracts, Strongly Connected Components (SCCs), and causal interventions.

## Quick Commands

- CLI: `butterfly demo` or `butterfly impact --root . --target services/billing_api.py --field user_tier`
- Slash command: `/butterfly`
- HTML Dossier: `butterfly demo --format html --output dossier.html`
- MCP server: `butterfly mcp`

## Four-Stage Workflow

1. **Ripple Scan & Domino Audit (`scan`)**: Extracts Python AST imports/calls/field keys and JSON Schema / config bindings into a versioned Dependency Knowledge Graph + `JointDependency` hypergraph, condensing cycles via Tarjan's SCC algorithm.
2. **Blast Radius (`impact`)**: Separates deterministic transitive exposure (criticality-weighted reach, affected owners, required tests) from `unverified` candidate dynamic edges.
3. **What If? (`simulate`)**: Checks back-door identification on an explicit Structural Causal Model (SCM), computes `do(X = x)` interventional effect propagation, and runs placebo + Rosenbaum sensitivity bounds. Without an SCM, strictly labels output `REACHABILITY_EXPOSURE_ONLY`.
4. **Reality Check & Brake Pedal (`verify`)**: Compares predicted blast radius against post-change test receipts and engages the Brake Pedal if high-risk unverified changes or unrun required tests remain.

## Bundled Resources

- `scripts/run_butterfly.py`: Helper runner locating the repo `src/` and invoking Butterfly Effect cleanly.
- `references/example_dossier.md`: Worked input/output example for a schema-field rename across an SCC cycle.
- `assets/sample_scm.json`: Ready-to-use Structural Causal Model JSON template for `butterfly simulate --scm`.
