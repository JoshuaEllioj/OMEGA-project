from __future__ import annotations

from pathlib import Path

from omega.capability_planner import CapabilityPlanner
from omega.ir import Node, SkillCapsule
from omega.product_runtime import ProductRuntime
from omega.product_store import ProductStore
from omega.reality import RealityGate, WorldIntegrity
from omega.registry import SkillRegistry

from test_product import NoteProvider


def test_world_history_and_dependency_invalidation(tmp_path: Path):
    store = ProductStore(tmp_path / "omega.db")
    registry = SkillRegistry(tmp_path / "skills")
    skill = SkillCapsule("portable-note", 1, nodes=[Node("n0", "TOOL_CALL", "notes_save")],
                         assumptions=[{"key": "tool_contract:notes_save", "equals": "1.0"}])
    registry.add(skill, "verified")
    integrity = WorldIntegrity(store, registry)
    integrity.register_assumptions(skill.id, skill.assumptions)
    integrity.assert_fact("tool_contract:notes_save", "1.0")
    assert RealityGate(store, integrity).decide(skill.id, skill.assumptions, False).action == "ACT"
    changed = integrity.assert_fact("tool_contract:notes_save", "2.0", "tool_upgrade")
    assert changed["changed"] is True
    assert registry.list_manifests()[0]["status"] == "stale"
    assert len(store.world_history("tool_contract:notes_save")) == 2
    store.close()


def test_prediction_obligation_reconciles(tmp_path: Path):
    store = ProductStore(tmp_path / "omega.db")
    registry = SkillRegistry(tmp_path / "skills")
    gate = RealityGate(store, WorldIntegrity(store, registry))
    prediction = gate.predict("skill:success", "skill-a", True)
    assert store.predictions("OPEN")[0]["id"] == prediction["id"]
    assert gate.observe(prediction["id"], False)["status"] == "MISMATCH"
    assert store.outcomes()[0]["matched"] == 0
    assert not store.predictions("OPEN")
    store.close()


def test_reality_gate_act_verify_and_abstain(tmp_path: Path):
    store = ProductStore(tmp_path / "omega.db")
    registry = SkillRegistry(tmp_path / "skills")
    integrity = WorldIntegrity(store, registry)
    gate = RealityGate(store, integrity)
    integrity.assert_fact("policy", "standard")
    assert gate.decide("a", [{"key": "policy", "equals": "standard"}], False).action == "ACT"
    assert gate.decide("b", [{"key": "missing"}], False).action == "VERIFY"
    assert gate.decide("c", [{"key": "policy", "equals": "restricted"}], False).action == "ABSTAIN"
    store.close()


def test_capability_planner_uses_verified_manifests_and_minimal_residual():
    manifests = [
        {"id": "ready", "status": "verified", "tools": ["read", "transform"], "composition": {"expansion": ["read", "transform"]}, "permissions": ["files.read"]},
        {"id": "unsafe", "status": "verified", "composition": {"expansion": ["write"]}, "permissions": ["files.write"]},
        {"id": "candidate", "status": "candidate", "composition": {"expansion": ["emit"]}, "permissions": []},
    ]
    result = CapabilityPlanner().plan(["read", "transform", "write", "emit"], {"files.read"}, manifests)
    assert result["reuse_fraction"] == 0.5
    assert result["residual_operations"] == ["write", "emit"]
    assert result["unsafe_candidates_rejected"] == 1
    assert result["bounded"] is True


def test_capability_planner_controlled_residual_accuracy_and_refactor_rollback():
    planner = CapabilityPlanner()
    correct = 0
    for index in range(120):
        target = [f"read-{index}", f"transform-{index}", f"write-{index}"]
        manifests = [
            {"id": f"safe-{index}", "status": "verified", "composition": {"expansion": target[:2]}, "permissions": ["files.read"]},
            {"id": f"unsafe-{index}", "status": "verified", "composition": {"expansion": target[2:]}, "permissions": ["files.write"]},
            {"id": f"candidate-{index}", "status": "candidate", "composition": {"expansion": target}, "permissions": []},
        ]
        plan = planner.plan(target, {"files.read"}, manifests)
        correct += int(plan["residual_operations"] == [target[2]])
    assert correct / 120 >= 0.90
    bank = [{"id": "a", "status": "verified", "tools": ["read"], "permissions": []},
            {"id": "b", "status": "verified", "tools": ["read"], "permissions": []}]
    proposal = planner.refactor_proposal(bank)
    assert proposal["transactional"] and not proposal["committed"]
    assert proposal["rollback"]["available"] and proposal["rollback"]["restore_manifests"] == bank


def test_work_insights_is_opt_in_shadow_only(tmp_path: Path):
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", NoteProvider())
    event = {"workflow": "weekly-note", "activity": "save", "active_ms": 120000, "deterministic": True, "judgement": False}
    assert runtime.work_insights.record(event) is None
    runtime.set_work_insights(True)
    for index in range(3):
        runtime.work_insights.record({**event, "case_id": str(index)})
    summary = runtime.work_insights.summary()
    assert summary["mode"] == "shadow" and summary["can_execute"] is False
    assert summary["opportunities"][0]["mode"] == "VERIFIED_SKILL"
    runtime.close()


def test_signed_portable_skill_requires_target_assurance(tmp_path: Path):
    runtime = ProductRuntime(tmp_path / "source", tmp_path / "cache", NoteProvider())
    skill = SkillCapsule("share-note", 1, "Share a note workflow", inputs={"title": {"type": "string"}, "body": {"type": "string"}},
        nodes=[Node("n0", "TOOL_CALL", "notes_save", {"title": {"$input": "title"}, "body": {"$input": "body"}})],
        permissions=["notes.write"], status="verified")
    runtime.registry.add(skill, "verified")
    exported = runtime.export_skill(skill.id)
    inspected = runtime.inspect_skill_import(exported["path"])
    assert inspected["passed"] is True
    installed = runtime.install_skill_import(exported["path"])
    assert installed["promoted"] is True
    assert installed["certificate"]["status"] == "READY"
    runtime.close()


def test_explicit_learning_creates_candidate_after_one_success(tmp_path: Path):
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", NoteProvider())
    result = runtime.chat("Create note Learn this workflow with body First verified result")
    assert result["learned_skill"]
    assert runtime.registry.latest(result["learned_skill"]).status == "candidate"
    runtime.close()


def test_world_event_unblocks_goal_without_chat_or_model(tmp_path: Path):
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", NoteProvider())
    goal = runtime.create_goal({"title": "Ship when policy is ready", "state": "active", "next_action": "Package release",
                                "assumptions": [{"key": "release_policy", "equals": "ready"}]})
    first = runtime.background_tick()
    assert runtime.store.goals()[0]["state"] == "blocked" and first["cortex_calls"] == 0
    runtime.assert_world("release_policy", "ready", "local_event")
    second = runtime.background_tick()
    refreshed = next(item for item in runtime.store.goals() if item["id"] == goal["id"])
    assert refreshed["state"] == "active" and refreshed["blocked_reason"] == ""
    assert second["cortex_calls"] == 0 and second["actions_executed"] == 0
    runtime.close()


def test_import_ambiguity_permission_gain_and_revocation_fail_closed(tmp_path: Path):
    source = ProductRuntime(tmp_path / "source", tmp_path / "source-cache", NoteProvider())
    target = ProductRuntime(tmp_path / "target", tmp_path / "target-cache", NoteProvider())
    v1 = SkillCapsule("portable-controlled", 1, "Portable controlled workflow",
                      nodes=[Node("n0", "EMIT", args={"ok": True})], private_bindings={"account": "local-account"})
    source.registry.add(v1, "verified")
    exported_v1 = source.export_skill(v1.id)
    ambiguous = target.install_skill_import(exported_v1["path"], {"account": ["one", "two"]})
    assert not ambiguous["promoted"] and not ambiguous["stages"]["BIND"]["passed"]
    installed = target.install_skill_import(exported_v1["path"], {"account": "one"})
    assert installed["promoted"] and installed["certificate"]["status"] == "READY"

    v2 = SkillCapsule("portable-controlled", 2, "Permission gaining update",
                      nodes=[Node("n0", "TOOL_CALL", "notes_save", {"title": "Update", "body": "Blocked"})],
                      permissions=["notes.write"], private_bindings={"account": "local-account"})
    source.registry.add(v2, "verified")
    exported_v2 = source.export_skill(v2.id)
    try:
        target.install_skill_import(exported_v2["path"], {"account": "one"})
        raise AssertionError("permission-gaining update was accepted")
    except ValueError as exc:
        assert "gain permissions" in str(exc)

    revoked = target.revoke_skill_import(v1.id, 1)
    assert revoked["status"] == "REVOKED"
    assert target.registry.latest(v1.id).status == "deprecated"
    source.close(); target.close()
