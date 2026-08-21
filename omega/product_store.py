from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable


class ProductStore:
    """Crash-safe persistent product state with a deliberately small public API."""

    SCHEMA_VERSION = 2

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("pragma journal_mode=WAL")
        self._db.execute("pragma synchronous=FULL")
        self._migrate()

    def _migrate(self) -> None:
        with self._lock, self._db:
            self._db.executescript(
                """
                create table if not exists meta(key text primary key, value text not null);
                create table if not exists messages(
                    id text primary key, ts real not null, role text not null,
                    content text not null, metadata text not null
                );
                create table if not exists activity(
                    id text primary key, ts real not null, kind text not null,
                    title text not null, detail text not null, status text not null
                );
                create table if not exists settings(key text primary key, value text not null);
                create table if not exists approved_roots(path text primary key, added_at real not null);
                create table if not exists permissions(
                    scope text primary key, granted integer not null,
                    standing integer not null default 0, updated_at real not null
                );
                create table if not exists notes(
                    id text primary key, title text not null, body text not null,
                    updated_at real not null
                );
                create table if not exists tasks(
                    id text primary key, title text not null, state text not null,
                    due_at text, detail text not null, updated_at real not null
                );
                create table if not exists goals(
                    id text primary key, title text not null, state text not null,
                    next_action text not null, deadline text, blocked_reason text not null,
                    updated_at real not null
                );
                create table if not exists traces(
                    id text primary key, ts real not null, family text not null,
                    request text not null, inputs text not null, actions text not null,
                    success integer not null, cortex_calls integer not null
                );
                create table if not exists skill_runtime(
                    skill_id text primary key, trigger text not null,
                    input_map text not null, shadow_successes integer not null default 0,
                    uses integer not null default 0, failures integer not null default 0,
                    last_used real
                );
                create table if not exists pending_actions(
                    id text primary key, created_at real not null, task_id text not null,
                    tool text not null, args text not null, reason text not null
                );
                create table if not exists world_assertions(
                    id text primary key, key text not null, value text not null,
                    valid_from real not null, valid_until real, observed_at real not null,
                    source text not null, status text not null, supersedes text
                );
                create index if not exists world_assertions_current
                    on world_assertions(key,status);
                create table if not exists world_dependencies(
                    premise text not null, dependent_kind text not null,
                    dependent_id text not null, created_at real not null,
                    primary key(premise,dependent_kind,dependent_id)
                );
                create table if not exists prediction_obligations(
                    id text primary key, world_key text not null, capability_id text,
                    expected text not null, window_start real not null,
                    window_end real not null, confidence real not null,
                    verification_source text not null, status text not null,
                    observed text, created_at real not null, resolved_at real
                );
                create table if not exists work_events(
                    id text primary key, ts real not null, workflow text not null,
                    case_id text not null, activity text not null, active_ms real not null,
                    wait_ms real not null, error integer not null, rework integer not null,
                    interruption integer not null, cortex_calls integer not null,
                    deterministic integer not null, judgement integer not null,
                    metadata text not null
                );
                create index if not exists work_events_workflow on work_events(workflow,ts);
                create table if not exists work_opportunities(
                    id text primary key, workflow text not null, mode text not null,
                    target text not null, score real not null, confidence real not null,
                    evidence text not null, status text not null, created_at real not null,
                    updated_at real not null
                );
                create table if not exists capability_certificates(
                    capability_id text not null, version integer not null,
                    target_id text not null, source_digest text not null,
                    certificate text not null, status text not null, created_at real not null,
                    primary key(capability_id,version,target_id)
                );
                create table if not exists outcome_measurements(
                    id text primary key, capability_id text, prediction_id text,
                    predicted text not null, actual text not null, matched integer not null,
                    duration_ms real not null, created_at real not null
                );
                """
            )
            goal_columns = {row[1] for row in self._db.execute("pragma table_info(goals)")}
            for name, definition in {
                "desired_state": "text not null default '{}'",
                "current_state": "text not null default '{}'",
                "dependencies": "text not null default '[]'",
                "assumptions": "text not null default '[]'",
                "triggers": "text not null default '[]'",
            }.items():
                if name not in goal_columns:
                    self._db.execute(f"alter table goals add column {name} {definition}")
            self._db.execute(
                "insert or replace into meta(key,value) values('schema_version',?)",
                (str(self.SCHEMA_VERSION),),
            )

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _decode(value: str) -> Any:
        return json.loads(value)

    def setting(self, key: str, default: Any = None) -> Any:
        row = self._db.execute("select value from settings where key=?", (key,)).fetchone()
        return default if row is None else self._decode(row[0])

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock, self._db:
            self._db.execute(
                "insert or replace into settings(key,value) values(?,?)",
                (key, self._json(value)),
            )

    def add_message(self, role: str, content: str, metadata: dict[str, Any] | None = None) -> str:
        item_id = str(uuid.uuid4())
        with self._lock, self._db:
            self._db.execute(
                "insert into messages values(?,?,?,?,?)",
                (item_id, time.time(), role, content, self._json(metadata or {})),
            )
        return item_id

    def messages(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "select * from messages order by ts desc limit ?", (max(1, min(limit, 1000)),)
        ).fetchall()
        return [
            {**dict(row), "metadata": self._decode(row["metadata"])} for row in reversed(rows)
        ]

    def log(self, kind: str, title: str, detail: dict[str, Any] | None = None, status: str = "ok") -> str:
        item_id = str(uuid.uuid4())
        with self._lock, self._db:
            self._db.execute(
                "insert into activity values(?,?,?,?,?,?)",
                (item_id, time.time(), kind, title, self._json(detail or {}), status),
            )
        return item_id

    def activity(self, limit: int = 250) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "select * from activity order by ts desc limit ?", (max(1, min(limit, 1000)),)
        ).fetchall()
        return [{**dict(row), "detail": self._decode(row["detail"])} for row in rows]

    def add_root(self, path: str | Path) -> str:
        resolved = str(Path(path).expanduser().resolve())
        if not Path(resolved).is_dir():
            raise NotADirectoryError(resolved)
        with self._lock, self._db:
            self._db.execute(
                "insert or replace into approved_roots(path,added_at) values(?,?)",
                (resolved, time.time()),
            )
        self.log("permission", "Approved folder added", {"path": resolved})
        return resolved

    def remove_root(self, path: str | Path) -> None:
        resolved = str(Path(path).expanduser().resolve())
        with self._lock, self._db:
            self._db.execute("delete from approved_roots where path=?", (resolved,))
        self.log("permission", "Approved folder removed", {"path": resolved})

    def roots(self) -> list[str]:
        return [row[0] for row in self._db.execute("select path from approved_roots order by path")]

    def set_permission(self, scope: str, granted: bool, standing: bool = False) -> None:
        if standing and not granted:
            raise ValueError("Standing authorization requires a granted permission")
        with self._lock, self._db:
            self._db.execute(
                "insert or replace into permissions values(?,?,?,?)",
                (scope, int(granted), int(standing), time.time()),
            )
        self.log("permission", "Permission updated", {"scope": scope, "granted": granted, "standing": standing})

    def permission(self, scope: str) -> tuple[bool, bool]:
        row = self._db.execute(
            "select granted,standing from permissions where scope=?", (scope,)
        ).fetchone()
        return (False, False) if row is None else (bool(row[0]), bool(row[1]))

    def permissions(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._db.execute("select * from permissions order by scope")]

    def upsert_goal(self, goal: dict[str, Any]) -> dict[str, Any]:
        item = {
            "id": goal.get("id") or str(uuid.uuid4()),
            "title": str(goal["title"]).strip(),
            "state": goal.get("state", "active"),
            "next_action": goal.get("next_action", ""),
            "deadline": goal.get("deadline"),
            "blocked_reason": goal.get("blocked_reason", ""),
            "desired_state": self._json(goal.get("desired_state") or {}),
            "current_state": self._json(goal.get("current_state") or {}),
            "dependencies": self._json(goal.get("dependencies") or []),
            "assumptions": self._json(goal.get("assumptions") or []),
            "triggers": self._json(goal.get("triggers") or []),
            "updated_at": time.time(),
        }
        if not item["title"]:
            raise ValueError("Goal title is required")
        with self._lock, self._db:
            self._db.execute(
                "insert or replace into goals(id,title,state,next_action,deadline,blocked_reason,updated_at,desired_state,current_state,dependencies,assumptions,triggers) values(:id,:title,:state,:next_action,:deadline,:blocked_reason,:updated_at,:desired_state,:current_state,:dependencies,:assumptions,:triggers)",
                item,
            )
        self.log("goal", "Goal updated", {"goal_id": item["id"], "state": item["state"]})
        return item

    def goals(self) -> list[dict[str, Any]]:
        return [{**dict(row), "desired_state": self._decode(row["desired_state"]), "current_state": self._decode(row["current_state"]),
                 "dependencies": self._decode(row["dependencies"]), "assumptions": self._decode(row["assumptions"]),
                 "triggers": self._decode(row["triggers"])} for row in self._db.execute("select * from goals order by updated_at desc")]

    def upsert_note(self, title: str, body: str, item_id: str | None = None) -> dict[str, Any]:
        item = {"id": item_id or str(uuid.uuid4()), "title": title, "body": body, "updated_at": time.time()}
        with self._lock, self._db:
            self._db.execute("insert or replace into notes values(:id,:title,:body,:updated_at)", item)
        return item

    def notes(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._db.execute("select * from notes order by updated_at desc")]

    def upsert_task(self, title: str, state: str = "open", due_at: str | None = None, detail: str = "", item_id: str | None = None) -> dict[str, Any]:
        item = {"id": item_id or str(uuid.uuid4()), "title": title, "state": state, "due_at": due_at, "detail": detail, "updated_at": time.time()}
        with self._lock, self._db:
            self._db.execute("insert or replace into tasks values(:id,:title,:state,:due_at,:detail,:updated_at)", item)
        return item

    def tasks(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._db.execute("select * from tasks order by updated_at desc")]

    def add_trace(self, family: str, request: str, inputs: dict[str, Any], actions: list[dict[str, Any]], success: bool, cortex_calls: int) -> None:
        with self._lock, self._db:
            self._db.execute(
                "insert into traces values(?,?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), time.time(), family, request, self._json(inputs), self._json(actions), int(success), cortex_calls),
            )

    def traces(self, family: str) -> list[dict[str, Any]]:
        rows = self._db.execute("select * from traces where family=? and success=1 order by ts", (family,)).fetchall()
        return [{**dict(row), "inputs": self._decode(row["inputs"]), "actions": self._decode(row["actions"])} for row in rows]

    def set_skill_runtime(self, skill_id: str, trigger: str, input_map: dict[str, Any], shadow_successes: int = 0, uses: int = 0, failures: int = 0) -> None:
        with self._lock, self._db:
            self._db.execute(
                "insert or replace into skill_runtime values(?,?,?,?,?,?,?)",
                (skill_id, trigger, self._json(input_map), shadow_successes, uses, failures, time.time() if uses else None),
            )

    def skill_runtime(self) -> list[dict[str, Any]]:
        rows = self._db.execute("select * from skill_runtime").fetchall()
        return [{**dict(row), "input_map": self._decode(row["input_map"])} for row in rows]

    def update_skill_evidence(self, skill_id: str, success: bool, shadow: bool) -> None:
        column = "shadow_successes" if shadow and success else "uses" if success else "failures"
        with self._lock, self._db:
            self._db.execute(
                f"update skill_runtime set {column}={column}+1,last_used=? where skill_id=?",
                (time.time(), skill_id),
            )

    def add_pending(self, task_id: str, tool: str, args: dict[str, Any], reason: str) -> str:
        item_id = str(uuid.uuid4())
        with self._lock, self._db:
            self._db.execute(
                "insert into pending_actions values(?,?,?,?,?,?)",
                (item_id, time.time(), task_id, tool, self._json(args), reason),
            )
        return item_id

    def pending(self, item_id: str) -> dict[str, Any] | None:
        row = self._db.execute("select * from pending_actions where id=?", (item_id,)).fetchone()
        return None if row is None else {**dict(row), "args": self._decode(row["args"])}

    def remove_pending(self, item_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("delete from pending_actions where id=?", (item_id,))

    def assert_world(self, key: str, value: Any, source: str = "local_observation", valid_from: float | None = None) -> dict[str, Any]:
        now = time.time()
        start = now if valid_from is None else float(valid_from)
        item_id = str(uuid.uuid4())
        with self._lock, self._db:
            old = self._db.execute(
                "select id from world_assertions where key=? and status='ACTIVE' order by observed_at desc limit 1",
                (key,),
            ).fetchone()
            if old:
                self._db.execute(
                    "update world_assertions set status='SUPERSEDED',valid_until=? where id=?",
                    (start, old[0]),
                )
            self._db.execute(
                "insert into world_assertions values(?,?,?,?,?,?,?,?,?)",
                (item_id, key, self._json(value), start, None, now, source, "ACTIVE", old[0] if old else None),
            )
        return self.world_value(key) or {}

    def world_value(self, key: str) -> dict[str, Any] | None:
        row = self._db.execute(
            "select * from world_assertions where key=? and status='ACTIVE' order by observed_at desc limit 1",
            (key,),
        ).fetchone()
        return None if row is None else {**dict(row), "value": self._decode(row["value"])}

    def world_history(self, key: str | None = None, limit: int = 250) -> list[dict[str, Any]]:
        if key is None:
            rows = self._db.execute("select * from world_assertions order by observed_at desc limit ?", (limit,)).fetchall()
        else:
            rows = self._db.execute("select * from world_assertions where key=? order by observed_at desc limit ?", (key, limit)).fetchall()
        return [{**dict(row), "value": self._decode(row["value"])} for row in rows]

    def add_world_dependency(self, premise: str, dependent_kind: str, dependent_id: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "insert or replace into world_dependencies values(?,?,?,?)",
                (premise, dependent_kind, dependent_id, time.time()),
            )

    def world_dependents(self, premise: str) -> list[dict[str, Any]]:
        return [dict(row) for row in self._db.execute("select * from world_dependencies where premise=?", (premise,))]

    def add_prediction(self, world_key: str, capability_id: str | None, expected: Any, window_seconds: float, confidence: float, verification_source: str) -> dict[str, Any]:
        now = time.time()
        item = {"id": str(uuid.uuid4()), "world_key": world_key, "capability_id": capability_id, "expected": expected,
                "window_start": now, "window_end": now + max(0.0, window_seconds), "confidence": max(0.0, min(1.0, confidence)),
                "verification_source": verification_source, "status": "OPEN", "observed": None, "created_at": now, "resolved_at": None}
        encoded = {**item, "expected": self._json(expected), "observed": None}
        with self._lock, self._db:
            self._db.execute("insert into prediction_obligations values(:id,:world_key,:capability_id,:expected,:window_start,:window_end,:confidence,:verification_source,:status,:observed,:created_at,:resolved_at)", encoded)
        return item

    def resolve_prediction(self, prediction_id: str, observed: Any) -> dict[str, Any]:
        row = self._db.execute("select * from prediction_obligations where id=?", (prediction_id,)).fetchone()
        if row is None:
            raise KeyError(prediction_id)
        expected = self._decode(row["expected"])
        status = "UNOBSERVABLE" if observed is None else "MATCH" if observed == expected else "MISMATCH"
        with self._lock, self._db:
            self._db.execute("update prediction_obligations set observed=?,status=?,resolved_at=? where id=?", (self._json(observed), status, time.time(), prediction_id))
        return {"id": prediction_id, "status": status, "expected": expected, "observed": observed}

    def predictions(self, status: str | None = None) -> list[dict[str, Any]]:
        rows = self._db.execute("select * from prediction_obligations" + (" where status=?" if status else "") + " order by created_at desc", ((status,) if status else ())).fetchall()
        return [{**dict(row), "expected": self._decode(row["expected"]), "observed": None if row["observed"] is None else self._decode(row["observed"])} for row in rows]

    def add_work_event(self, event: dict[str, Any]) -> str:
        item_id = str(event.get("id") or uuid.uuid4())
        values = (item_id, float(event.get("ts", time.time())), str(event["workflow"]), str(event.get("case_id") or item_id),
                  str(event["activity"]), float(event.get("active_ms", 0)), float(event.get("wait_ms", 0)), int(bool(event.get("error"))),
                  int(bool(event.get("rework"))), int(bool(event.get("interruption"))), int(event.get("cortex_calls", 0)),
                  int(bool(event.get("deterministic"))), int(bool(event.get("judgement"))), self._json(event.get("metadata") or {}))
        with self._lock, self._db:
            self._db.execute("insert into work_events values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", values)
        return item_id

    def work_events(self, workflow: str | None = None, limit: int = 5000) -> list[dict[str, Any]]:
        if workflow:
            rows = self._db.execute("select * from work_events where workflow=? order by ts desc limit ?", (workflow, limit)).fetchall()
        else:
            rows = self._db.execute("select * from work_events order by ts desc limit ?", (limit,)).fetchall()
        return [{**dict(row), "metadata": self._decode(row["metadata"])} for row in rows]

    def upsert_opportunity(self, item: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        value = {"id": item.get("id") or str(uuid.uuid4()), "workflow": item["workflow"], "mode": item["mode"], "target": item["target"],
                 "score": float(item["score"]), "confidence": float(item["confidence"]), "evidence": self._json(item.get("evidence") or {}),
                 "status": item.get("status", "candidate"), "created_at": float(item.get("created_at", now)), "updated_at": now}
        with self._lock, self._db:
            self._db.execute("insert or replace into work_opportunities values(:id,:workflow,:mode,:target,:score,:confidence,:evidence,:status,:created_at,:updated_at)", value)
        return {**value, "evidence": self._decode(value["evidence"])}

    def opportunities(self) -> list[dict[str, Any]]:
        rows = self._db.execute("select * from work_opportunities order by score desc,updated_at desc").fetchall()
        return [{**dict(row), "evidence": self._decode(row["evidence"])} for row in rows]

    def save_certificate(self, capability_id: str, version: int, target_id: str, source_digest: str, certificate: dict[str, Any], status: str = "READY") -> None:
        with self._lock, self._db:
            self._db.execute("insert or replace into capability_certificates values(?,?,?,?,?,?,?)", (capability_id, version, target_id, source_digest, self._json(certificate), status, time.time()))

    def certificates(self) -> list[dict[str, Any]]:
        return [{**dict(row), "certificate": self._decode(row["certificate"])} for row in self._db.execute("select * from capability_certificates order by created_at desc")]

    def set_certificate_status(self, capability_id: str, version: int, status: str) -> None:
        with self._lock, self._db:
            self._db.execute("update capability_certificates set status=? where capability_id=? and version=?", (status, capability_id, version))

    def add_outcome(self, capability_id: str | None, prediction_id: str | None, predicted: Any, actual: Any, matched: bool, duration_ms: float) -> str:
        item_id = str(uuid.uuid4())
        with self._lock, self._db:
            self._db.execute("insert into outcome_measurements values(?,?,?,?,?,?,?,?)", (item_id, capability_id, prediction_id, self._json(predicted), self._json(actual), int(matched), float(duration_ms), time.time()))
        return item_id

    def outcomes(self) -> list[dict[str, Any]]:
        return [{**dict(row), "predicted": self._decode(row["predicted"]), "actual": self._decode(row["actual"])} for row in self._db.execute("select * from outcome_measurements order by created_at desc")]

    def backup_to(self, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            backup = sqlite3.connect(target)
            try:
                self._db.backup(backup)
            finally:
                backup.close()
        return target

    def export_state(self) -> dict[str, Any]:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "messages": self.messages(1000),
            "activity": self.activity(1000),
            "settings": {row["key"]: self._decode(row["value"]) for row in self._db.execute("select * from settings")},
            "approved_roots": self.roots(),
            "permissions": self.permissions(),
            "notes": self.notes(),
            "tasks": self.tasks(),
            "goals": self.goals(),
            "skill_runtime": self.skill_runtime(),
            "world_assertions": self.world_history(limit=1000),
            "prediction_obligations": self.predictions(),
            "work_opportunities": self.opportunities(),
            "capability_certificates": self.certificates(),
            "outcome_measurements": self.outcomes(),
        }

    def reset_personal_state(self) -> None:
        tables = (
            "messages", "activity", "approved_roots", "permissions", "notes", "tasks",
            "goals", "traces", "skill_runtime", "pending_actions", "world_assertions",
            "world_dependencies", "prediction_obligations", "work_events", "work_opportunities",
            "capability_certificates", "outcome_measurements",
        )
        with self._lock, self._db:
            for table in tables:
                self._db.execute(f"delete from {table}")
            self._db.execute(
                "insert or replace into settings(key,value) values(?,?)",
                ("onboarding_complete", self._json(False)),
            )

    def close(self) -> None:
        with self._lock:
            self._db.close()
