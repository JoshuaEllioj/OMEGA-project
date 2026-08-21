from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import secrets
import signal
import sys
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from .product_runtime import ProductRuntime


def _windows_roots() -> tuple[Path, Path]:
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "OMEGA"
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "OMEGA"
    return roaming, local


class OmegaHandler(BaseHTTPRequestHandler):
    server_version = "OMEGA/1.0"

    @property
    def runtime(self) -> ProductRuntime:
        return self.server.runtime  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        logging.getLogger("omega.http").info(format, *args)

    def _authorized(self) -> bool:
        expected = self.server.auth_token  # type: ignore[attr-defined]
        supplied = self.headers.get("Authorization", "")
        return secrets.compare_digest(supplied, f"Bearer {expected}")

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 20 * 1024 * 1024:
            raise ValueError("Request is too large")
        if not length:
            return {}
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("JSON object required")
        return payload

    def _guard(self, action) -> None:
        if not self._authorized():
            self._send(HTTPStatus.UNAUTHORIZED, {"error": {"code": "UNAUTHORIZED", "message": "Authentication required"}})
            return
        try:
            self._send(HTTPStatus.OK, action())
        except KeyError as exc:
            self._send(HTTPStatus.NOT_FOUND, {"error": {"code": "NOT_FOUND", "message": str(exc).strip("'")}})
        except (ValueError, TypeError) as exc:
            self._send(HTTPStatus.BAD_REQUEST, {"error": {"code": "INVALID_REQUEST", "message": str(exc)}})
        except Exception as exc:
            logging.getLogger("omega").exception("Request failed")
            code = getattr(exc, "code", "OPERATION_FAILED")
            self._send(HTTPStatus.CONFLICT, {"error": {"code": code, "message": str(exc)}})

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path

        def action() -> Any:
            if path == "/api/status":
                return self.runtime.status()
            if path == "/api/today":
                return self.runtime.today()
            if path == "/api/messages":
                return {"messages": self.runtime.store.messages()}
            if path == "/api/skills":
                return {"skills": self.runtime.skills()}
            if path == "/api/goals":
                return {"goals": self.runtime.store.goals()}
            if path == "/api/activity":
                return {"activity": self.runtime.store.activity()}
            if path == "/api/settings":
                return {"approved_roots": self.runtime.store.roots(), "permissions": self.runtime.store.permissions(), "provider": {"id": self.runtime.provider.provider_id, "model": self.runtime.provider.model}, "work_insights": self.runtime.work_insights.summary()}
            if path == "/api/world":
                return {"assertions": self.runtime.store.world_history(), "predictions": self.runtime.store.predictions()}
            if path == "/api/opportunities":
                return self.runtime.work_insights.summary()
            raise KeyError("Endpoint not found")

        self._guard(action)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path

        def action() -> Any:
            body = self._body()
            if path == "/api/chat":
                return self.runtime.chat(str(body.get("message", "")), body.get("attachments") or [], body.get("task_id"))
            if path == "/api/chat/cancel":
                return self.runtime.cancel(str(body["task_id"]))
            if path == "/api/confirm":
                return self.runtime.confirm(str(body["id"]), bool(body.get("approve")), bool(body.get("standing")))
            if path == "/api/onboarding/complete":
                return self.runtime.complete_onboarding()
            if path == "/api/model/install":
                return self.runtime.install_model()
            if path == "/api/engine/install":
                return self.runtime.install_engine()
            if path == "/api/model/provider":
                return self.runtime.set_provider(str(body["provider_id"]), str(body["model"]), str(body["base_url"]))
            if path == "/api/roots":
                return self.runtime.add_root(str(body["path"]))
            if path == "/api/roots/remove":
                return self.runtime.remove_root(str(body["path"]))
            if path == "/api/permissions":
                return self.runtime.set_permission(str(body["scope"]), bool(body.get("granted")), bool(body.get("standing")))
            if path == "/api/recovery/backup":
                return self.runtime.create_backup()
            if path == "/api/recovery/export":
                return self.runtime.export_state()
            if path == "/api/recovery/reset":
                return self.runtime.reset_personal_state(str(body.get("confirmation", "")))
            if path == "/api/goals":
                return self.runtime.create_goal(body)
            if path == "/api/world":
                return self.runtime.assert_world(str(body["key"]), body.get("value"), str(body.get("source", "user_correction")))
            if path == "/api/work-insights":
                return self.runtime.set_work_insights(bool(body.get("enabled")))
            if path == "/api/capabilities/plan":
                return self.runtime.plan_capability([str(item) for item in body.get("operations", [])], [str(item) for item in body.get("allowed_permissions", [])])
            if path == "/api/skills/import/inspect":
                return self.runtime.inspect_skill_import(str(body["path"]))
            if path == "/api/skills/import/install":
                return self.runtime.install_skill_import(str(body["path"]), body.get("bindings") or {})
            if path == "/api/skills/import/revoke":
                return self.runtime.revoke_skill_import(str(body["skill_id"]), int(body["version"]))
            if path == "/api/attachments":
                name = Path(str(body.get("name") or "attachment")).name
                raw = base64.b64decode(str(body["content_base64"]), validate=True)
                if len(raw) > 15 * 1024 * 1024:
                    raise ValueError("Attachment exceeds the 15 MB local limit")
                folder = self.runtime.cache_root / "attachments"
                folder.mkdir(parents=True, exist_ok=True)
                if str(folder.resolve()) not in self.runtime.store.roots():
                    self.runtime.add_root(str(folder))
                target = folder / f"{secrets.token_hex(6)}-{name}"
                target.write_bytes(raw)
                return {"name": name, "path": str(target), "size": len(raw)}
            match = __import__("re").fullmatch(r"/api/skills/([^/]+)/(correct|rollback|disable|export)", path)
            if match:
                skill_id, operation = map(urllib.parse.unquote, match.groups())
                if operation == "correct":
                    return self.runtime.correct_skill(skill_id, str(body.get("correction", "")))
                if operation == "rollback":
                    return self.runtime.rollback_skill(skill_id)
                if operation == "disable":
                    return self.runtime.disable_skill(skill_id)
                return self.runtime.export_skill(skill_id)
            raise KeyError("Endpoint not found")

        self._guard(action)


class OmegaServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], runtime: ProductRuntime, auth_token: str):
        self.runtime = runtime
        self.auth_token = auth_token
        super().__init__(address, OmegaHandler)


def _logging(cache_root: Path) -> None:
    log_root = cache_root / "logs"
    log_root.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_root / "omega-core.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def main() -> None:
    default_data, default_cache = _windows_roots()
    parser = argparse.ArgumentParser(description="OMEGA local core")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--token", default=os.environ.get("OMEGA_AUTH_TOKEN") or secrets.token_urlsafe(32))
    parser.add_argument("--data-root", default=str(default_data))
    parser.add_argument("--cache-root", default=str(default_cache))
    args = parser.parse_args()
    if args.host != "127.0.0.1":
        raise SystemExit("OMEGA only listens on 127.0.0.1")
    cache_root = Path(args.cache_root)
    _logging(cache_root)
    runtime = ProductRuntime(args.data_root, cache_root)
    server = OmegaServer((args.host, args.port), runtime, args.token)

    def stop(_signum=None, _frame=None) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, stop)
    print(json.dumps({"ready": True, "host": args.host, "port": server.server_port}), flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        runtime.close()
        server.server_close()


if __name__ == "__main__":
    main()
