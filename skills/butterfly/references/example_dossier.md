# Worked Example: Renaming `user_tier` in `services/billing_api.py`

## Input
- Target node: `services/billing_api.py`
- Target field: `user_tier`
- Graph scan: `butterfly demo --format json`

## Expected Observations
1. **SCC Cycle Detected**: `services/billing_api.py <-> services/quota_engine.py`
2. **JointDependency Break**: `joint:billing_schema` links `services/billing_api.py`, `contracts/billing_schema.json`, `clients/cli_client.py`, and `tests/test_billing_contract.py`.
3. **Unverified Dynamic Edge**: `services/billing_api.py -> plugins/legacy_exporter.py` via `importlib.import_module`.
4. **Causal Sensitivity (`do(schema_rename=1.0)`)**: Back-door identified via `["api_coupling", "test_coverage_gap"]`, positive interventional ATE, and Rosenbaum Gamma bounds `[1.0..2.0]`.
5. **Brake Pedal**: `BRAKE_ENGAGED` when required tests remain unrun or unverified dynamic edges exceed risk threshold.
