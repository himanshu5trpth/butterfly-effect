"""Unit tests for the Butterfly Effect neurosymbolic engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from butterfly_effect.engine import (
    build_demo_fixture,
    check_backdoor_criterion,
    compute_impact,
    scan_sources,
    simulate_intervention,
    tarjan_scc,
    verify_receipts,
)


class EngineTests(unittest.TestCase):
    def test_tarjan_scc_detects_cycle_and_singletons(self) -> None:
        nodes = ["a", "b", "c", "d"]
        adj = {"a": ["b"], "b": ["a", "c"], "c": ["d"], "d": []}
        sccs = tarjan_scc(nodes, adj)
        self.assertIn(["a", "b"], sccs)
        self.assertIn(["c"], sccs)
        self.assertIn(["d"], sccs)

    def test_demo_fixture_scan_and_impact(self) -> None:
        fx = build_demo_fixture()
        graph = scan_sources(fx["files"], seed=42)
        self.assertTrue(graph.version.startswith("kg-"))
        self.assertTrue(any(len(c) > 1 for c in graph.cycles))
        self.assertGreaterEqual(len(graph.hyperedges), 1)

        impact = compute_impact(graph, fx["target_node"], fx["target_field"])
        self.assertGreater(impact["blast_radius_score"], 0.4)
        self.assertIn("tests/test_billing_contract.py", impact["required_tests"])
        self.assertIn("tests/test_quota_cycle.py", impact["required_tests"])
        self.assertGreaterEqual(len(impact["joint_breaks"]), 1)
        self.assertGreaterEqual(len(impact["candidate_unverified_edges"]), 1)
        self.assertEqual(
            impact["candidate_unverified_edges"][0]["status"], "unverified"
        )

    def test_simulate_without_scm_is_reachability_only(self) -> None:
        fx = build_demo_fixture()
        graph = scan_sources(fx["files"], seed=42)
        sim = simulate_intervention(graph, fx["target_node"], scm=None)
        self.assertEqual(sim["mode"], "REACHABILITY_EXPOSURE_ONLY")
        self.assertIsNone(sim["interventional_ate"])
        self.assertFalse(sim["backdoor_identified"])

    def test_simulate_with_scm_is_deterministic_and_verified(self) -> None:
        fx = build_demo_fixture()
        graph = scan_sources(fx["files"], seed=42)
        sim1 = simulate_intervention(graph, fx["target_node"], 1.0, fx["scm"], seed=42)
        sim2 = simulate_intervention(graph, fx["target_node"], 1.0, fx["scm"], seed=42)
        self.assertEqual(sim1["mode"], "CAUSAL_INTERVENTION_VERIFIED")
        self.assertTrue(sim1["backdoor_identified"])
        self.assertEqual(sim1["interventional_ate"], sim2["interventional_ate"])
        self.assertGreater(sim1["interventional_ate"], 0.5)
        self.assertEqual(len(sim1["sensitivity_bounds"]), 4)

    def test_backdoor_rejects_descendant_in_adjustment_set(self) -> None:
        parents = {
            "u": [],
            "x": ["u"],
            "m": ["x"],
            "y": ["m", "u"],
        }
        ok, issues = check_backdoor_criterion(parents, "x", "y", ["m", "u"])
        self.assertFalse(ok)
        self.assertTrue(any("descendant" in msg.lower() for msg in issues))

    def test_verify_receipts_and_brake_pedal(self) -> None:
        fx = build_demo_fixture()
        graph = scan_sources(fx["files"], seed=42)
        impact = compute_impact(graph, fx["target_node"], fx["target_field"])
        ver_pass = verify_receipts(impact, fx["actual_failures"], fx["passed_tests"])
        self.assertEqual(ver_pass["recall"], 1.0)
        self.assertEqual(ver_pass["missed_surprises"], [])
        self.assertTrue(ver_pass["brake_decision"]["blocked"])  # unverified dynamic edge + high risk


if __name__ == "__main__":
    unittest.main()
