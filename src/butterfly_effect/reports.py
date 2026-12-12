"""Terminal, JSON, JSON-LD, Markdown, and dark-mode HTML Ripple & Causal Sensitivity Dossier."""

from __future__ import annotations

import html
import json
from typing import Any

from .storage import to_jsonld


def render_report(
    bundle: dict[str, Any],
    fmt: str = "text",
    no_color: bool = False,
) -> str:
    """Render an analysis bundle in text, json, jsonld, markdown, or html format."""
    fmt_low = fmt.lower()
    if fmt_low == "json":
        return json.dumps(bundle, indent=2, sort_keys=True, ensure_ascii=False)
    if fmt_low == "jsonld":
        return json.dumps(
            to_jsonld(bundle, record_type="RippleCausalDossier"),
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        )
    if fmt_low == "markdown":
        return _render_markdown(bundle)
    if fmt_low == "html":
        return _render_html_dossier(bundle)
    return _render_text(bundle, no_color=no_color)


def _c(code: str, text: str, no_color: bool) -> str:
    if no_color:
        return text
    return f"\033[{code}m{text}\033[0m"


def _render_text(bundle: dict[str, Any], no_color: bool) -> str:
    lines: list[str] = []
    title = _c("1;36", "BUTTERFLY EFFECT // RIPPLE & CAUSAL SENSITIVITY DOSSIER", no_color)
    lines.append(title)
    lines.append(_c("2", "One small change. A whole lot of consequences.", no_color))
    lines.append("")

    graph = bundle.get("graph") or {}
    if graph:
        lines.append(
            f"[SCAN] Graph {graph.get('version', 'n/a')} | "
            f"Nodes: {len(graph.get('nodes', {}))} | "
            f"Edges: {len(graph.get('edges', []))} | "
            f"SCC Cycles: {len(graph.get('cycles', []))} | "
            f"JointDependencies: {len(graph.get('hyperedges', []))}"
        )
        for cyc in graph.get("cycles", []):
            lines.append(_c("33", f"  [SCC CYCLE] {' <-> '.join(cyc)}", no_color))

    impact = bundle.get("impact") or {}
    if impact:
        score = impact.get("blast_radius_score", 0.0)
        color = "31" if score >= 0.7 else "33" if score >= 0.4 else "32"
        lines.append("")
        lines.append(
            _c(
                color,
                f"[BLAST RADIUS] Target: {impact.get('target_node')} "
                f"(field={impact.get('target_field') or '*'}) | "
                f"Score: {score:.2f} | Exposed: {impact.get('deterministic_exposed_count', 0)}",
                no_color,
            )
        )
        lines.append(f"  Affected Owners : {', '.join(impact.get('affected_owners', [])) or 'none'}")
        lines.append(f"  Required Tests  : {', '.join(impact.get('required_tests', [])) or 'none'}")
        for jb in impact.get("joint_breaks", []):
            lines.append(
                _c(
                    "35",
                    f"  [JOINT BREAK] {jb['hyperedge_id']} ({jb['shared_contract']}) -> {', '.join(jb['members'])}",
                    no_color,
                )
            )
        for cand in impact.get("candidate_unverified_edges", []):
            lines.append(
                _c(
                    "33",
                    f"  [UNVERIFIED] {cand['source']} -> {cand['target']} ({cand['evidence']})",
                    no_color,
                )
            )

    sim = bundle.get("simulation") or {}
    if sim:
        lines.append("")
        mode = sim.get("mode", "UNKNOWN")
        lines.append(_c("1;34", f"[WHAT IF?] Mode: {mode}", no_color))
        if mode == "REACHABILITY_EXPOSURE_ONLY":
            lines.append(f"  Note: {sim.get('reason')}")
        else:
            lines.append(
                f"  do({sim.get('treatment')}={sim.get('intervention_value')}) -> {sim.get('outcome')} | "
                f"ATE: {sim.get('interventional_ate')} | Back-door identified: {sim.get('backdoor_identified')}"
            )
            lines.append(
                f"  Placebo drift: {sim.get('placebo_drift')} | "
                f"Robust to hidden confounding: {sim.get('robust_to_hidden_confounding')}"
            )

    ver = bundle.get("verification") or {}
    if ver:
        brake = ver.get("brake_decision", {})
        blocked = brake.get("blocked", False)
        b_col = "1;31" if blocked else "1;32"
        lines.append("")
        lines.append(_c(b_col, f"[BRAKE PEDAL] {brake.get('status', 'UNKNOWN')}", no_color))
        lines.append(f"  Reason    : {brake.get('reason')}")
        lines.append(
            f"  Receipts  : precision={ver.get('precision')} recall={ver.get('recall')} f1={ver.get('f1')}"
        )

    return "\n".join(lines)


def _render_markdown(bundle: dict[str, Any]) -> str:
    graph = bundle.get("graph") or {}
    impact = bundle.get("impact") or {}
    sim = bundle.get("simulation") or {}
    ver = bundle.get("verification") or {}
    brake = ver.get("brake_decision", {})

    md = [
        "# Butterfly Effect — Ripple & Causal Sensitivity Dossier",
        "",
        "> *One small change. A whole lot of consequences.*",
        "",
        "## Summary",
        f"- **Graph Version**: `{graph.get('version', 'n/a')}`",
        f"- **Target**: `{impact.get('target_node', 'n/a')}` (field: `{impact.get('target_field') or '*'}`)",
        f"- **Blast Radius Score**: `{impact.get('blast_radius_score', 0.0)}`",
        f"- **SCC Cycles Crossed**: `{len(impact.get('scc_cycles_crossed', []))}`",
        f"- **JointDependency Breaks**: `{len(impact.get('joint_breaks', []))}`",
        f"- **Causal Mode**: `{sim.get('mode', 'n/a')}`",
        f"- **Brake Pedal**: `{brake.get('status', 'n/a')}`",
        "",
        "## Required Verification Tests",
    ]
    for t in impact.get("required_tests", []):
        md.append(f"- `{t}`")
    if not impact.get("required_tests"):
        md.append("- None")
    return "\n".join(md)


def _render_html_dossier(bundle: dict[str, Any]) -> str:
    graph = bundle.get("graph") or {}
    impact = bundle.get("impact") or {}
    sim = bundle.get("simulation") or {}
    ver = bundle.get("verification") or {}
    brake = ver.get("brake_decision", {})

    score = float(impact.get("blast_radius_score", 0.0))
    blocked = bool(brake.get("blocked", False))
    target_node = html.escape(str(impact.get("target_node", "n/a")))
    target_field = html.escape(str(impact.get("target_field") or "*"))
    graph_version = html.escape(str(graph.get("version", "n/a")))

    exposed_rows = []
    for nid, info in sorted((impact.get("exposed_nodes") or {}).items()):
        exposed_rows.append(
            f"<tr data-kind='{html.escape(str(info.get('kind', '')))}'>"
            f"<td><code>{html.escape(nid)}</code></td>"
            f"<td>{html.escape(str(info.get('kind', '')))}</td>"
            f"<td>{html.escape(str(info.get('owner', '')))}</td>"
            f"<td>{info.get('depth', 0)}</td>"
            f"<td>{float(info.get('criticality', 0.0)):.2f}</td>"
            f"</tr>"
        )

    sens_rows = []
    for b in sim.get("sensitivity_bounds", []):
        sens_rows.append(
            f"<tr><td>&Gamma; = {b['gamma']:.2f}</td>"
            f"<td>{b['ate_low']:.4f}</td>"
            f"<td>{b['ate_high']:.4f}</td></tr>"
        )

    cycle_badges = "".join(
        f"<span class='pill warn'>SCC Cycle: {html.escape(' <-> '.join(c))}</span>"
        for c in (impact.get("scc_cycles_crossed") or [])
    ) or "<span class='pill ok'>No SCC cycles crossed</span>"

    joint_cards = "".join(
        f"<div class='card-mini'><strong>{html.escape(j['hyperedge_id'])}</strong>"
        f"<div>Contract: <code>{html.escape(j['shared_contract'])}</code></div>"
        f"<div>Fields: <code>{html.escape(', '.join(j['shared_fields']))}</code></div>"
        f"<div>Members: {html.escape(', '.join(j['members']))}</div></div>"
        for j in (impact.get("joint_breaks") or [])
    ) or "<p class='muted'>No JointDependency hyperedge breaks detected.</p>"

    cand_items = "".join(
        f"<li><code>{html.escape(c['source'])}</code> &rarr; <code>{html.escape(c['target'])}</code> "
        f"<span class='pill warn'>unverified</span> <span class='muted'>({html.escape(c['evidence'])})</span></li>"
        for c in (impact.get("candidate_unverified_edges") or [])
    ) or "<li class='muted'>No unverified dynamic edges detected.</li>"

    ate_display = (
        f"{sim.get('interventional_ate'):.4f}"
        if isinstance(sim.get("interventional_ate"), (int, float))
        else "N/A (Reachability Only)"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Butterfly Effect — Ripple &amp; Causal Sensitivity Dossier</title>
<style>
  :root {{
    --bg: #0b1118;
    --panel: #121b26;
    --panel-alt: #162231;
    --border: #26364a;
    --text: #e6edf5;
    --muted: #8fa3b8;
    --teal: #2dd4bf;
    --amber: #f59e0b;
    --red: #ef4444;
    --green: #22c55e;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px;
    background: radial-gradient(circle at top right, #132233 0%, var(--bg) 55%);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    line-height: 1.5;
  }}
  .wrap {{ max-width: 1120px; margin: 0 auto; }}
  header {{
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid var(--border); padding-bottom: 18px; margin-bottom: 22px;
  }}
  h1 {{ margin: 0; font-size: 1.55rem; letter-spacing: 0.02em; color: var(--teal); }}
  .tagline {{ color: var(--muted); font-style: italic; font-size: 0.95rem; margin-top: 4px; }}
  .badge-ver {{
    background: var(--panel-alt); border: 1px solid var(--border);
    padding: 6px 12px; border-radius: 999px; font-size: 0.85rem; color: var(--amber);
  }}
  .kpis {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 14px; margin-bottom: 22px;
  }}
  .kpi {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    padding: 14px 16px;
  }}
  .kpi .label {{ font-size: 0.78rem; text-transform: uppercase; color: var(--muted); }}
  .kpi .val {{ font-size: 1.6rem; font-weight: 700; margin-top: 4px; }}
  .banner {{
    padding: 14px 18px; border-radius: 10px; margin-bottom: 22px;
    border: 1px solid {('#ef4444' if blocked else '#22c55e')};
    background: {('rgba(239,68,68,0.12)' if blocked else 'rgba(34,197,94,0.12)')};
  }}
  .grid-2 {{ display: grid; grid-template-columns: 1.3fr 1fr; gap: 18px; margin-bottom: 20px; }}
  @media (max-width: 860px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}
  .card {{
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 12px; padding: 18px; margin-bottom: 18px;
  }}
  .card h2 {{ margin: 0 0 12px 0; font-size: 1.05rem; color: var(--amber); }}
  .card-mini {{
    background: var(--panel-alt); border: 1px solid var(--border);
    border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; font-size: 0.9rem;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); font-weight: 600; font-size: 0.8rem; text-transform: uppercase; }}
  code {{ color: var(--teal); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.86em; }}
  .pill {{
    display: inline-block; padding: 3px 9px; border-radius: 999px;
    font-size: 0.78rem; margin-right: 6px; margin-bottom: 4px;
  }}
  .pill.warn {{ background: rgba(245,158,11,0.18); color: var(--amber); border: 1px solid rgba(245,158,11,0.4); }}
  .pill.ok {{ background: rgba(34,197,94,0.15); color: var(--green); border: 1px solid rgba(34,197,94,0.4); }}
  .filter-bar {{ margin-bottom: 10px; display: flex; gap: 8px; flex-wrap: wrap; }}
  .btn {{
    background: var(--panel-alt); color: var(--text); border: 1px solid var(--border);
    padding: 5px 11px; border-radius: 6px; cursor: pointer; font-size: 0.82rem;
  }}
  .btn.active {{ border-color: var(--teal); color: var(--teal); }}
  .muted {{ color: var(--muted); }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Butterfly Effect &mdash; Ripple &amp; Causal Sensitivity Dossier</h1>
      <div class="tagline">One small change. A whole lot of consequences.</div>
    </div>
    <div class="badge-ver">KG: {graph_version}</div>
  </header>

  <div class="banner">
    <strong>Brake Pedal: {html.escape(str(brake.get('status', 'CLEAR_TO_PROCEED')))}</strong>
    <div>{html.escape(str(brake.get('reason', 'No verification receipts evaluated yet.')))}</div>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="label">Target</div><div class="val" style="font-size:1.05rem;">{target_node}<br><span class="muted">field: {target_field}</span></div></div>
    <div class="kpi"><div class="label">Blast Radius</div><div class="val" style="color:var(--amber);">{score:.2f}</div></div>
    <div class="kpi"><div class="label">Exposed Nodes</div><div class="val" style="color:var(--teal);">{impact.get('deterministic_exposed_count', 0)}</div></div>
    <div class="kpi"><div class="label">Causal ATE</div><div class="val">{ate_display}</div></div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>Deterministic Blast Radius</h2>
      <div class="filter-bar">
        <button class="btn active" onclick="filterRows('all', this)">All</button>
        <button class="btn" onclick="filterRows('python_module', this)">Python</button>
        <button class="btn" onclick="filterRows('schema_contract', this)">Schema</button>
        <button class="btn" onclick="filterRows('test_suite', this)">Tests</button>
      </div>
      <table id="exposed-table">
        <thead><tr><th>Node</th><th>Kind</th><th>Owner</th><th>Depth</th><th>Crit</th></tr></thead>
        <tbody>{''.join(exposed_rows)}</tbody>
      </table>
    </div>

    <div>
      <div class="card">
        <h2>SCC Cycles &amp; JointDependencies</h2>
        <div style="margin-bottom:12px;">{cycle_badges}</div>
        {joint_cards}
      </div>

      <div class="card">
        <h2>Causal Sensitivity (do-Calculus)</h2>
        <p class="muted" style="margin-top:0;">Mode: <code>{html.escape(str(sim.get('mode', 'REACHABILITY_EXPOSURE_ONLY')))}</code></p>
        <table>
          <thead><tr><th>Sensitivity &Gamma;</th><th>ATE Low</th><th>ATE High</th></tr></thead>
          <tbody>{''.join(sens_rows) or '<tr><td colspan="3" class="muted">Reachability-only mode (no SCM supplied).</td></tr>'}</tbody>
        </table>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>Candidate Dynamic Edges (Unverified)</h2>
    <ul>{cand_items}</ul>
  </div>
</div>
<script>
function filterRows(kind, btn) {{
  document.querySelectorAll('.filter-bar .btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('#exposed-table tbody tr').forEach(row => {{
    row.style.display = (kind === 'all' || row.dataset.kind === kind) ? '' : 'none';
  }});
}}
</script>
</body>
</html>"""
