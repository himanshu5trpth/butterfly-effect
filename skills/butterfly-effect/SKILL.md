---
name: butterfly-effect
description: Neurosymbolic dependency impact, Tarjan SCC cycle condensation, JointDependency hypergraph auditing, and do-calculus causal sensitivity analysis. Use when evaluating how a code or schema change ripples across services and tests.
---

# Butterfly Effect (`butterfly`)

> *One small change. A whole lot of consequences.*

Use `butterfly` via CLI, `/butterfly`, or the stdio MCP server (`butterfly mcp`) to trace deterministic blast radius, separate unverified dynamic edges, and evaluate causal sensitivity before shipping changes.

## Commands

- `butterfly doctor`
- `butterfly demo --format html --output dossier.html`
- `butterfly scan --root .`
- `butterfly impact --root . --target <node> [--field <name>]`
- `butterfly simulate --root . --target <node> [--scm <path>]`
- `butterfly verify --root . --target <node> --actual-failures <tests...>`
- `butterfly mcp`
