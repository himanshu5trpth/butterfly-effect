<div align="center">
  <img src="assets/logo.png" alt="Butterfly Effect logo" width="220" />
  <h1>Butterfly Effect</h1>
  <p><em>One small change. A whole lot of consequences.</em></p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
    <a href="https://github.com/himanshu5trpth/butterfly-effect/releases"><img src="https://img.shields.io/badge/Version-0.1.0-teal.svg" alt="Version 0.1.0" /></a>
    <a href=".github/workflows/ci.yml"><img src="https://github.com/himanshu5trpth/butterfly-effect/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <a href="#platform-packages"><img src="https://img.shields.io/badge/Platforms-Claude%20%7C%20Antigravity%20%7C%20Codex%20%7C%20CLI-amber.svg" alt="Platforms" /></a>
  </p>
</div>

**Butterfly Effect** (`butterfly`) is a zero-dependency neurosymbolic impact and causal sensitivity analyzer. Rename one payload field or edit one helper function, and `butterfly` traces every static Python AST import, JSON Schema contract, `JointDependency` hyperedge, Strongly Connected Component (SCC) cycle, and `do(X = x)` causal intervention before your change hits production.

## Why it matters and who benefits

A tiny edit in one file rarely stays in one file. Dynamic imports hide behind `importlib`, cyclic module dependencies amplify small breakages, and shared JSON contracts silently break downstream clients.

- **Developers**: Get the exact minimal test list, affected team owners, and a Brake Pedal gate before merging risky edits.
- **Researchers**: Evaluate explicit Structural Causal Models (SCMs) with back-door identification, placebo checks, and Rosenbaum Gamma sensitivity bounds, or get an honest `REACHABILITY_EXPOSURE_ONLY` label when no SCM exists.
- **Students & Learners**: See how Tarjan's SCC condensation, hypergraphs, and Pearl's do-calculus work together on real codebases.
- **General & Ops Users**: Export dark-mode interactive HTML dossiers or canonical JSON-LD provenance records with zero external Python packages.

## How it works

![Butterfly Effect Quick Overview](assets/overview.png)

## See it run

![Butterfly Effect Demo](assets/demo.gif)

Full terminal output from the live demo run is saved in [assets/demo-transcript.txt](assets/demo-transcript.txt).

## Platform packages

| Platform | Discovery / Entry | Slash / Command | Manifest |
| --- | --- | --- | --- |
| **Claude** | Native plugin & skill | `/butterfly` | `.claude-plugin/plugin.json` |
| **Antigravity** | Marketplace & skill | `/butterfly` | `.agents/plugins/marketplace.json` |
| **ChatGPT / Codex** | OpenAI-compatible plugin + MCP | `butterfly mcp` | `plugin.json` |
| **CLI / Direct ZIP** | POSIX `sh` & Windows `.cmd` | `butterfly --help` | `pyproject.toml` |

## Install

### Claude
```bash
claude plugin marketplace add https://github.com/himanshu5trpth/butterfly-effect
claude plugin install butterfly-effect
```

### Antigravity
```bash
git clone https://github.com/himanshu5trpth/butterfly-effect.git
# Point Antigravity to .agents/plugins/marketplace.json or skills/butterfly/
```

### ChatGPT / Codex
```bash
git clone https://github.com/himanshu5trpth/butterfly-effect.git
cd butterfly-effect
python -m butterfly_effect.cli mcp
```

### Local pip or direct ZIP
```bash
git clone https://github.com/himanshu5trpth/butterfly-effect.git
cd butterfly-effect
pip install -e .
butterfly doctor
```

Or download the repository ZIP from GitHub, extract it, and run `./butterfly demo` (Linux/macOS) or `butterfly.cmd demo` (Windows).

## Quick start

```bash
# 1. Check runtime health (zero external dependencies)
butterfly doctor

# 2. Run the built-in billing-schema SCC + causal sensitivity demo
butterfly demo

# 3. Generate the dark-mode interactive HTML Dossier
butterfly demo --format html --output dossier.html

# 4. Scan your own workspace and trace a target file/field
butterfly impact --root . --target services/billing_api.py --field user_tier
```

## Detailed workflow

![Butterfly Effect Component Architecture](assets/architecture.png)

1. **Ripple Scan & Domino Audit (`scan`)**: Parses Python files with `ast` (imports, calls, field keys, dynamic dispatch) and JSON Schema / OpenAPI contracts into a versioned dependency knowledge graph and `JointDependency` hypergraph, then condenses dependency cycles with Tarjan's Strongly Connected Components (SCC) algorithm.
2. **Blast Radius (`impact`)**: Separates deterministic transitive exposure (criticality-weighted reach, affected owners, required tests) from `unverified` candidate dynamic edges.
3. **What If? (`simulate`)**: When an explicit Structural Causal Model (SCM) is supplied, checks the back-door criterion, computes interventional `do(X = x)` propagation, and runs placebo plus Rosenbaum Gamma sensitivity bounds. Without an SCM, outputs are strictly labeled `REACHABILITY_EXPOSURE_ONLY`.
4. **Reality Check & Brake Pedal (`verify`)**: Compares predicted blast radius against post-change test receipts (precision, recall, F1, missed surprises) and engages the Brake Pedal to block high-risk unverified changes.

## Commands and options

Global options: `--help`, `--version`, `--config <path>`, `--output <path>`, `--format {text,json,jsonld,markdown,html}`, `--verbose`, `--quiet`, `--dry-run`, `--no-color`, `--db <sqlite_path>`.

| Command | Purpose |
| --- | --- |
| `doctor` | Verify Python 3.11+ runtime and stdlib-only engine readiness |
| `demo` | Run the built-in billing-schema SCC, JointDependency, and causal sensitivity fixture |
| `inspect <path>` | Inspect a saved JSON/JSON-LD dossier or SQLite WAL event log |
| `scan` | Scan a workspace into a versioned dependency KG + SCC DAG |
| `impact` | Compute deterministic blast radius and unverified dynamic edges |
| `simulate` | Run `do(X=x)` causal simulation (or `REACHABILITY_EXPOSURE_ONLY` fallback) |
| `verify` | Compare predicted tests against actual failures and evaluate the Brake Pedal |
| `report` | Generate a full scan + impact + simulation + verification dossier |
| `export` | Export canonical JSON-LD with SHA-256 `contentDigest` |
| `mcp` | Start the stdio MCP 2026 JSON-RPC 2.0 server |
| `install-host` | Preview or write host MCP config (`claude`, `antigravity`, `codex`) |

## Testing

```bash
python -m unittest discover -s tests -v
```

## License

MIT License. Copyright (c) 2026 Himanshu Tripathi. See [LICENSE](LICENSE).
