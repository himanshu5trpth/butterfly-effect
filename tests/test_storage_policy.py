"""Unit tests for policy containment, ActionIntent, Brake Pedal, and SQLite WAL storage."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from butterfly_effect.policy import (
    ActionIntent,
    PolicyConfig,
    ensure_contained_path,
    evaluate_brake_pedal,
)
from butterfly_effect.storage import EventStore, compute_record_digest, to_jsonld


class StoragePolicyTests(unittest.TestCase):
    def test_path_containment_blocks_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "workspace"
            root.mkdir()
            inside = ensure_contained_path("sub/file.json", root)
            self.assertTrue(str(inside).startswith(str(root.resolve())))
            with self.assertRaises(PermissionError):
                ensure_contained_path("../outside.json", root)

    def test_action_intent_digest_binding(self) -> None:
        payload = '{"host": "claude"}'
        digest = ActionIntent.compute_digest(payload)
        intent = ActionIntent(
            action="install-host",
            target="claude.json",
            payload_digest=digest,
            approved=True,
        )
        self.assertTrue(intent.verify(payload))
        self.assertFalse(intent.verify('{"host": "tampered"}'))

    def test_brake_pedal_clear_and_engaged(self) -> None:
        cfg = PolicyConfig(max_unverified_risk=0.70)
        clear = evaluate_brake_pedal(0.25, 0, [], policy=cfg)
        self.assertFalse(clear.blocked)
        self.assertEqual(clear.status, "CLEAR_TO_PROCEED")

        engaged = evaluate_brake_pedal(0.82, 1, ["tests/test_a.py"], policy=cfg)
        self.assertTrue(engaged.blocked)
        self.assertEqual(engaged.status, "BRAKE_ENGAGED")

    def test_sqlite_wal_and_jsonld_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "events.sqlite3"
            store = EventStore(db)
            row_id = store.record_event("scan", "demo", {"nodes": 7, "cycles": 1})
            self.assertGreater(row_id, 0)
            events = store.list_events("scan")
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["payload"]["nodes"], 7)

            jld = to_jsonld({"a": 1, "b": 2}, record_type="TestRecord")
            self.assertEqual(jld["@type"], "TestRecord")
            self.assertEqual(
                jld["contentDigest"], f"sha256:{compute_record_digest({'a': 1, 'b': 2})}"
            )


if __name__ == "__main__":
    unittest.main()
