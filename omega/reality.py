from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any

from .product_store import ProductStore
from .registry import SkillRegistry


@dataclass(frozen=True)
class RealityDecision:
    action: str
    confidence: float
    reason: str
    verification: str | None = None


class WorldIntegrity:
    """Persistent bi-temporal facts and bounded invalidation for product decisions."""

    def __init__(self, store: ProductStore, registry: SkillRegistry):
        self.store = store
        self.registry = registry

    def assert_fact(self, key: str, value: Any, source: str = "local_observation") -> dict[str, Any]:
        previous = self.store.world_value(key)
        current = self.store.assert_world(key, value, source)
        changed = previous is not None and previous["value"] != value
        affected: list[dict[str, str]] = []
        if changed:
            for dependent in self.store.world_dependents(key):
                kind, dependent_id = dependent["dependent_kind"], dependent["dependent_id"]
                if kind == "skill":
                    try:
                        skill = self.registry.latest(dependent_id)
                        self.registry.set_status(dependent_id, skill.version, "stale")
                    except KeyError:
                        pass
                affected.append({"kind": kind, "id": dependent_id})
            self.store.log("reality", "Reality changed", {"key": key, "affected": affected}, "attention")
        return {"assertion": current, "changed": changed, "affected": affected}

    def register_assumptions(self, capability_id: str, assumptions: list[dict[str, Any]]) -> None:
        for assumption in assumptions:
            key = str(assumption.get("key", "")).strip()
            if key:
                self.store.add_world_dependency(key, "skill", capability_id)

    def check_assumptions(self, assumptions: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
        missing, mismatched = [], []
        for assumption in assumptions:
            key = str(assumption.get("key", "")).strip()
            if not key:
                continue
            actual = self.store.world_value(key)
            if actual is None:
                if assumption.get("required", True):
                    missing.append(key)
            elif "equals" in assumption and actual["value"] != assumption["equals"]:
                mismatched.append(key)
        return missing, mismatched


class RealityGate:
    """Returns ACT, VERIFY, or ABSTAIN. It never executes an action."""

    def __init__(self, store: ProductStore, integrity: WorldIntegrity):
        self.store = store
        self.integrity = integrity

    def decide(self, capability_id: str | None, assumptions: list[dict[str, Any]], irreversible: bool,
               verification_available: bool = True) -> RealityDecision:
        started = time.perf_counter_ns()
        missing, mismatched = self.integrity.check_assumptions(assumptions)
        if mismatched:
            decision = RealityDecision("ABSTAIN", 0.0, "assumption_mismatch:" + ",".join(mismatched))
        elif missing and verification_available:
            decision = RealityDecision("VERIFY", 0.5, "required_reality_unknown:" + ",".join(missing), "inspect_reality")
        elif missing:
            decision = RealityDecision("ABSTAIN", 0.0, "required_reality_unknown:" + ",".join(missing))
        elif irreversible and assumptions and verification_available:
            decision = RealityDecision("VERIFY", 0.9, "high_impact_requires_fresh_verification", "confirm_reality")
        else:
            decision = RealityDecision("ACT", 0.95 if assumptions else 0.8, "reality_contract_satisfied")
        elapsed_us = (time.perf_counter_ns() - started) / 1000.0
        self.store.log("reality", "Reality gate checked", {"capability_id": capability_id, "decision": decision.action, "latency_us": elapsed_us})
        return decision

    def predict(self, world_key: str, capability_id: str | None, expected: Any,
                confidence: float = 0.8, window_seconds: float = 120.0) -> dict[str, Any]:
        return self.store.add_prediction(world_key, capability_id, expected, window_seconds, confidence, "postcondition_check")

    def observe(self, prediction_id: str, actual: Any, duration_ms: float = 0.0) -> dict[str, Any]:
        prediction = next((item for item in self.store.predictions() if item["id"] == prediction_id), None)
        result = self.store.resolve_prediction(prediction_id, actual)
        if prediction:
            self.store.add_outcome(prediction.get("capability_id"), prediction_id, prediction["expected"], actual, result["status"] == "MATCH", duration_ms)
        self.store.log("reality", "Prediction reconciled", result, "ok" if result["status"] == "MATCH" else "attention")
        return result

    @staticmethod
    def contract_digest(assumptions: list[dict[str, Any]], postconditions: list[Any]) -> str:
        import json
        payload = json.dumps({"assumptions": assumptions, "postconditions": postconditions}, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
