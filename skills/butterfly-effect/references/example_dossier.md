# Worked Example: Renaming `user_tier` in `services/billing_api.py`

Run `butterfly demo --format json` to inspect the full 4-stage JSON output:
- `graph`: Tarjan SCCs (`services/billing_api.py <-> services/quota_engine.py`) and `JointDependency` hyperedge `joint:billing_schema`.
- `impact`: deterministic exposed nodes vs `candidate_unverified_edges`.
- `simulation`: `CAUSAL_INTERVENTION_VERIFIED` with back-door adjustment set `["api_coupling", "test_coverage_gap"]` and Rosenbaum Gamma sensitivity bounds.
- `verification`: precision/recall/F1 against test receipts and `brake_decision`.
