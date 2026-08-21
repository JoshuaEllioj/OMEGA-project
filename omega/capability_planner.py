from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class PlanSegment:
    start: int
    end: int
    skill_id: str | None
    operations: tuple[str, ...]
    reused: bool


class CapabilityPlanner:
    """Bounded, manifest-only coverage planning with minimal safe residuals."""

    MAX_CANDIDATES = 128

    @staticmethod
    def _expansion(manifest: dict[str, Any]) -> tuple[str, ...]:
        declared = manifest.get("composition", {}).get("expansion")
        return tuple(declared or manifest.get("tools") or ())

    def plan(self, operations: list[str], allowed_permissions: set[str], manifests: list[dict[str, Any]]) -> dict[str, Any]:
        started = time.perf_counter_ns()
        verified = [m for m in manifests if m.get("status") in {"verified", "active"}]
        index: dict[str, list[dict[str, Any]]] = {}
        for manifest in verified:
            expansion = self._expansion(manifest)
            if expansion:
                index.setdefault(expansion[0], []).append(manifest)
        n = len(operations)
        dp: list[tuple[int, int, list[PlanSegment]] | None] = [None] * (n + 1)
        dp[0] = (0, 0, [])
        checks = rejected = 0
        for i in range(n):
            if dp[i] is None:
                continue
            residuals, neg_reuse, segments = dp[i]
            candidate = (residuals + 1, neg_reuse, segments + [PlanSegment(i, i + 1, None, (operations[i],), False)])
            if dp[i + 1] is None or candidate[:2] < dp[i + 1][:2]:
                dp[i + 1] = candidate
            for manifest in index.get(operations[i], ())[: self.MAX_CANDIDATES]:
                checks += 1
                expansion = self._expansion(manifest)
                end = i + len(expansion)
                if end > n or tuple(operations[i:end]) != expansion:
                    continue
                if not set(manifest.get("permissions", ())).issubset(allowed_permissions):
                    rejected += 1
                    continue
                proposal = (residuals, neg_reuse - len(expansion), segments + [PlanSegment(i, end, manifest["id"], expansion, True)])
                if dp[end] is None or proposal[:2] < dp[end][:2]:
                    dp[end] = proposal
        result = dp[n] or (n, 0, [PlanSegment(i, i + 1, None, (op,), False) for i, op in enumerate(operations)])
        residual = [op for segment in result[2] if not segment.reused for op in segment.operations]
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000.0
        return {"success": True, "segments": [asdict(item) for item in result[2]], "residual_operations": residual,
                "reuse_fraction": -result[1] / max(1, n), "candidate_checks": checks,
                "unsafe_candidates_rejected": rejected, "planning_ms": elapsed_ms, "bounded": checks <= n * self.MAX_CANDIDATES}

    def refactor_proposal(self, manifests: list[dict[str, Any]]) -> dict[str, Any]:
        verified = [m for m in manifests if m.get("status") in {"verified", "active"}]
        groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
        for item in verified:
            key = (self._expansion(item), tuple(sorted(item.get("permissions", ()))), tuple(sorted(item.get("dependencies", ()), key=str)))
            groups.setdefault(key, []).append(item)
        duplicates = [[entry["id"] for entry in group] for group in groups.values() if len(group) > 1]
        return {"transactional": True, "committed": False, "duplicate_groups": duplicates,
                "proof_required": "all known workflows retain behavior and permission envelopes",
                "rollback": {"available": True, "restore_manifests": manifests}}
