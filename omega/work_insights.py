from __future__ import annotations

from collections import defaultdict
from statistics import mean
from typing import Any

from .product_store import ProductStore


class WorkInsights:
    """Opt-in structured telemetry that emits candidates and never executes them."""

    MIN_CASES = 3

    def __init__(self, store: ProductStore):
        self.store = store

    @property
    def enabled(self) -> bool:
        return bool(self.store.setting("work_insights_enabled", False))

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        self.store.set_setting("work_insights_enabled", bool(enabled))
        self.store.log("work", "Work insights updated", {"enabled": bool(enabled)})
        return {"enabled": bool(enabled), "mode": "shadow", "can_execute": False}

    def record(self, event: dict[str, Any]) -> str | None:
        if not self.enabled:
            return None
        safe = dict(event)
        safe["metadata"] = {key: value for key, value in (safe.get("metadata") or {}).items() if key in {"tool", "result_class", "side_effect"}}
        return self.store.add_work_event(safe)

    def mine(self) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for event in self.store.work_events():
            grouped[event["workflow"]].append(event)
        output = []
        for workflow, events in grouped.items():
            cases = {event["case_id"] for event in events}
            if len(cases) < self.MIN_CASES:
                continue
            deterministic = mean(event["deterministic"] for event in events)
            judgement = mean(event["judgement"] for event in events)
            errors = mean(event["error"] for event in events)
            active_ms = mean(event["active_ms"] for event in events)
            mode = "DO_NOT_AUTOMATE" if judgement >= 0.65 and deterministic < 0.3 else "HUMAN+OMEGA" if judgement >= 0.4 or deterministic < 0.78 else "VERIFIED_SKILL"
            score = max(0.0, active_ms / 60000.0 + errors * 18.0) * min(1.0, len(cases) / 8.0)
            confidence = min(0.99, 0.45 + 0.08 * (len(cases) ** 0.5))
            item = self.store.upsert_opportunity({"id": "workflow:" + workflow, "workflow": workflow, "mode": mode,
                "target": "repeated_workflow", "score": score, "confidence": confidence,
                "evidence": {"cases": len(cases), "events": len(events), "deterministic_rate": deterministic,
                             "judgement_rate": judgement, "error_rate": errors, "mean_active_ms": active_ms}, "status": "candidate"})
            output.append(item)
        return sorted(output, key=lambda item: item["score"], reverse=True)

    def summary(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "mode": "shadow", "can_execute": False,
                "events": len(self.store.work_events()) if self.enabled else 0,
                "opportunities": self.mine() if self.enabled else []}
