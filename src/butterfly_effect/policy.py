"""Safety policy, path containment, digest-bound ActionIntent, and Brake Pedal gating."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class PolicyConfig:
    """Read-only by default policy configuration for Butterfly Effect."""

    allow_writes: bool = False
    max_unverified_risk: float = 0.70
    require_receipts_for_high_risk: bool = True
    allowed_roots: tuple[str, ...] = ()


@dataclass(frozen=True)
class ActionIntent:
    """Digest-bound authorization token for any state-mutating or host-install action."""

    action: str
    target: str
    payload_digest: str
    approved: bool = False
    issued_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    @staticmethod
    def compute_digest(payload: bytes | str) -> str:
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
        return hashlib.sha256(raw).hexdigest()

    def verify(self, payload: bytes | str) -> bool:
        return self.approved and self.payload_digest == self.compute_digest(payload)


@dataclass(frozen=True)
class BrakeDecision:
    """Result of evaluating the Reality Check & Brake Pedal gate."""

    blocked: bool
    status: str
    reason: str
    risk_score: float
    unverified_count: int
    requires_intent: bool


def ensure_contained_path(target: str | Path, root: str | Path) -> Path:
    """Resolve target and verify it stays strictly inside root."""
    resolved_root = Path(root).resolve()
    resolved_target = (
        Path(target).resolve()
        if Path(target).is_absolute()
        else (resolved_root / target).resolve()
    )
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise PermissionError(
            f"Path containment violation: '{resolved_target}' escapes root '{resolved_root}'."
        ) from exc
    return resolved_target


def evaluate_brake_pedal(
    risk_score: float,
    unverified_count: int,
    missing_tests: list[str],
    policy: PolicyConfig | None = None,
) -> BrakeDecision:
    """Decide whether to block a high-risk unverified change."""
    cfg = policy or PolicyConfig()
    if risk_score >= cfg.max_unverified_risk and (unverified_count > 0 or missing_tests):
        return BrakeDecision(
            blocked=True,
            status="BRAKE_ENGAGED",
            reason=(
                f"Risk score {risk_score:.2f} exceeds threshold {cfg.max_unverified_risk:.2f} "
                f"with {unverified_count} unverified edge(s) and {len(missing_tests)} unrun required test(s)."
            ),
            risk_score=round(risk_score, 4),
            unverified_count=unverified_count,
            requires_intent=True,
        )
    if missing_tests and cfg.require_receipts_for_high_risk and risk_score >= 0.45:
        return BrakeDecision(
            blocked=True,
            status="BRAKE_ENGAGED",
            reason=f"Required verification tests not yet run: {', '.join(missing_tests)}.",
            risk_score=round(risk_score, 4),
            unverified_count=unverified_count,
            requires_intent=True,
        )
    return BrakeDecision(
        blocked=False,
        status="CLEAR_TO_PROCEED",
        reason="All deterministic checks and verification receipts satisfy policy thresholds.",
        risk_score=round(risk_score, 4),
        unverified_count=unverified_count,
        requires_intent=False,
    )
