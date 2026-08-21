from __future__ import annotations

from pathlib import Path

from omega.models import ModelMetrics, ModelTurn, ToolCall
from omega.product_runtime import ProductRuntime
from omega.product_store import ProductStore
from omega.real_tools import RealToolRegistry, RootPermissionError


class NoteProvider:
    provider_id = "test-local"
    model = "test-model"

    def __init__(self):
        self.calls = 0

    def health(self):
        return {"available": True, "installed": True, "provider": self.provider_id, "model": self.model}

    def chat(self, messages, tools=None):
        self.calls += 1
        if tools and len(tools) == 1 and tools[0]["name"] == "apply_skill_patch":
            return ModelTurn("", [ToolCall("patch", "apply_skill_patch", {
                "node_id": "n0",
                "arguments": {"title": {"$input": "step0_title"}, "body": {"$template": "CORRECTED: ${step0_body}"}},
                "private_bindings": {},
                "description": "Save corrected local notes",
            })], ModelMetrics(provider=self.provider_id, model=self.model))
        if messages[-1]["role"] == "tool":
            return ModelTurn("Saved locally.", metrics=ModelMetrics(provider=self.provider_id, model=self.model))
        text = messages[-1]["content"]
        marker = " with body "
        title, body = text.removeprefix("Create note ").split(marker, 1)
        call = ToolCall("note-call", "notes_save", {"title": title, "body": body})
        return ModelTurn("", [call], ModelMetrics(provider=self.provider_id, model=self.model), {"role": "assistant", "content": "", "tool_calls": []})

    def pull(self, progress=None):
        return None


def test_store_persists_goals_permissions_and_messages(tmp_path: Path):
    path = tmp_path / "omega.db"
    store = ProductStore(path)
    store.set_permission("files.read", True)
    goal = store.upsert_goal({"title": "Ship the report", "next_action": "Review totals"})
    store.add_message("user", "Keep this")
    store.close()

    reopened = ProductStore(path)
    assert reopened.permission("files.read") == (True, False)
    assert reopened.goals()[0]["id"] == goal["id"]
    assert reopened.messages()[0]["content"] == "Keep this"
    reopened.close()


def test_real_files_are_root_bounded_and_rollback(tmp_path: Path):
    store = ProductStore(tmp_path / "state" / "omega.db")
    approved = tmp_path / "approved"
    approved.mkdir()
    source = approved / "source.txt"
    source.write_text("OMEGA", encoding="utf-8")
    store.add_root(approved)
    tools = RealToolRegistry(store, tmp_path / "cache")

    result, rollback = tools.call("files_move", {"source": str(source), "destination": str(approved / "moved.txt")})
    assert Path(result["path"]).read_text(encoding="utf-8") == "OMEGA"
    tools.rollback(rollback)
    assert source.is_file()

    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    try:
        tools.call("files_read", {"path": str(outside)})
        raise AssertionError("Root boundary was bypassed")
    except RootPermissionError:
        pass
    tools.close()
    store.close()


def test_learning_promotes_and_reuses_without_model(tmp_path: Path):
    provider = NoteProvider()
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", provider)

    first = runtime.chat("Create note Alpha with body First body")
    second = runtime.chat("Create note Beta with body Second body")
    assert first["cortex_calls"] == 2
    assert second["learned_skill"]
    calls_after_learning = provider.calls

    third = runtime.chat("Create note Gamma with body Third body")
    fourth = runtime.chat("Create note Delta with body Fourth body")
    assert third["cortex_calls"] == 0
    assert fourth["cortex_calls"] == 0
    assert provider.calls == calls_after_learning
    assert any(skill["state_label"] == "Ready" for skill in runtime.skills())

    runtime.close()


def test_model_provider_swap_preserves_verified_skill(tmp_path: Path):
    first_provider = NoteProvider()
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", first_provider)
    runtime.chat("Create note Alpha with body First body")
    runtime.chat("Create note Beta with body Second body")
    runtime.chat("Create note Gamma with body Third body")
    runtime.chat("Create note Delta with body Fourth body")
    runtime.close()

    second_provider = NoteProvider()
    reopened = ProductRuntime(tmp_path / "data", tmp_path / "cache", second_provider)
    result = reopened.chat("Create note Epsilon with body Fifth body")
    assert result["cortex_calls"] == 0
    assert second_provider.calls == 0
    reopened.close()


def test_correction_versions_validates_and_rolls_back(tmp_path: Path):
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", NoteProvider())
    runtime.chat("Create note Alpha with body First body")
    runtime.chat("Create note Beta with body Second body")
    runtime.chat("Create note Gamma with body Third body")
    runtime.chat("Create note Delta with body Fourth body")
    skill_id = runtime.skills()[0]["id"]

    corrected = runtime.correct_skill(skill_id, "Prefix every saved body with CORRECTED")
    assert corrected["version"] == 2
    assert all(item["ok"] for item in corrected["previews"])
    assert runtime.registry.active_skill(skill_id).nodes[0].args["body"]["$template"].startswith("CORRECTED")
    assert runtime.rollback_skill(skill_id)["version"] == 1
    runtime.close()


def test_backup_export_and_confirmed_reset(tmp_path: Path):
    runtime = ProductRuntime(tmp_path / "data", tmp_path / "cache", NoteProvider())
    runtime.store.upsert_goal({"title": "Preserve this goal", "next_action": "Back it up"})
    runtime.store.upsert_note("Recovery", "Persistent state")
    backup = runtime.create_backup()
    exported = runtime.export_state()
    assert Path(backup["path"]).is_file()
    assert Path(exported["path"]).is_file()
    assert backup["sha256"] and exported["sha256"]

    try:
        runtime.reset_personal_state("wrong confirmation")
        raise AssertionError("Reset accepted an invalid confirmation")
    except ValueError:
        pass
    assert runtime.store.goals()
    result = runtime.reset_personal_state("RESET OMEGA")
    assert result["reset"] is True
    assert runtime.store.goals() == []
    assert runtime.store.notes() == []
    runtime.close()
