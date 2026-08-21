from __future__ import annotations

import csv
import hashlib
import json
import mimetypes
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .product_store import ProductStore
from .tools import ToolContract


class ToolError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RootPermissionError(ToolError):
    def __init__(self, path: str | Path):
        super().__init__("OUTSIDE_APPROVED_ROOT", f"Path is outside approved folders: {path}")


@dataclass(frozen=True)
class ProductTool:
    contract: ToolContract
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any]], tuple[dict[str, Any], Any]]


def _contract(name: str, side_effect: str, permissions: list[str], reversible: bool, idempotent: bool = False) -> ToolContract:
    return ToolContract(
        name=name,
        version="1.0",
        input_schema={"type": "object"},
        output_schema={"type": "object"},
        side_effect=side_effect,
        permissions=permissions,
        idempotent=idempotent,
        reversible=reversible,
        errors=["INVALID_INPUT", "NOT_FOUND", "PERMISSION_DENIED", "TOOL_FAILED"],
    )


class RealToolRegistry:
    """Real local tools constrained by user-approved filesystem roots."""

    def __init__(self, store: ProductStore, cache_root: str | Path):
        self.store = store
        self.cache_root = Path(cache_root)
        self.cache_root.mkdir(parents=True, exist_ok=True)
        self._browser = None
        self._playwright = None
        self._page = None
        self.tools: dict[str, ProductTool] = {}
        self._register_tools()
        self.contracts = {name: tool.contract for name, tool in self.tools.items()}

    @staticmethod
    def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}

    def _add(self, name: str, description: str, parameters: dict[str, Any], side_effect: str, permissions: list[str], reversible: bool, handler: Callable[[dict[str, Any]], tuple[dict[str, Any], Any]], idempotent: bool = False) -> None:
        self.tools[name] = ProductTool(_contract(name, side_effect, permissions, reversible, idempotent), description, parameters, handler)

    def _register_tools(self) -> None:
        string = {"type": "string"}
        integer = {"type": "integer"}
        obj = {"type": "object"}
        self._add("files_list", "List files and folders inside an approved folder.", self._schema({"path": string, "recursive": {"type": "boolean"}}, ["path"]), "READ", ["files.read"], False, self._files_list, True)
        self._add("files_search", "Search file names and text files inside an approved folder.", self._schema({"path": string, "query": string, "content": {"type": "boolean"}}, ["path", "query"]), "READ", ["files.read"], False, self._files_search, True)
        self._add("files_read", "Read a UTF-8 text file inside an approved folder.", self._schema({"path": string, "max_chars": integer}, ["path"]), "READ", ["files.read"], False, self._files_read, True)
        self._add("files_copy", "Copy a file or folder within approved folders.", self._schema({"source": string, "destination": string}, ["source", "destination"]), "LOCAL_REVERSIBLE_WRITE", ["files.write"], True, self._files_copy)
        self._add("files_move", "Move or rename a file or folder within approved folders.", self._schema({"source": string, "destination": string}, ["source", "destination"]), "LOCAL_REVERSIBLE_WRITE", ["files.write"], True, self._files_move)
        self._add("files_create_folder", "Create a folder inside an approved folder.", self._schema({"path": string}, ["path"]), "LOCAL_REVERSIBLE_WRITE", ["files.write"], True, self._files_create_folder)
        self._add("files_delete", "Move a file or folder to OMEGA's recoverable recycle area.", self._schema({"path": string}, ["path"]), "IRREVERSIBLE_OR_HIGH_IMPACT", ["files.delete"], True, self._files_delete)
        self._add("files_hash", "Calculate a SHA-256 hash for a file.", self._schema({"path": string}, ["path"]), "READ", ["files.read"], False, self._files_hash, True)
        self._add("files_watch", "Return changes since the last snapshot of an approved folder.", self._schema({"path": string}, ["path"]), "READ", ["files.read"], False, self._files_watch)
        self._add("documents_extract", "Extract text and metadata from PDF, Markdown, or plain text documents.", self._schema({"path": string, "max_chars": integer}, ["path"]), "READ", ["documents.read"], False, self._documents_extract, True)
        self._add("tables_inspect", "Inspect CSV or XLSX columns, sheets, and row counts.", self._schema({"path": string, "sheet": string}, ["path"]), "READ", ["tables.read"], False, self._tables_inspect, True)
        self._add("tables_read", "Read rows from a CSV or XLSX table.", self._schema({"path": string, "sheet": string, "limit": integer}, ["path"]), "READ", ["tables.read"], False, self._tables_read, True)
        self._add("tables_append", "Append one row to a CSV or XLSX table.", self._schema({"path": string, "row": obj, "sheet": string}, ["path", "row"]), "LOCAL_REVERSIBLE_WRITE", ["tables.write"], True, self._tables_append)
        self._add("tables_update", "Update a row in a CSV or XLSX table by zero-based index.", self._schema({"path": string, "row_index": integer, "patch": obj, "sheet": string}, ["path", "row_index", "patch"]), "LOCAL_REVERSIBLE_WRITE", ["tables.write"], True, self._tables_update)
        self._add("notes_list", "List local OMEGA notes.", self._schema({}), "READ", ["notes.read"], False, self._notes_list, True)
        self._add("notes_save", "Create or update a local OMEGA note.", self._schema({"title": string, "body": string, "id": string}, ["title", "body"]), "LOCAL_REVERSIBLE_WRITE", ["notes.write"], True, self._notes_save)
        self._add("tasks_list", "List local OMEGA tasks.", self._schema({}), "READ", ["tasks.read"], False, self._tasks_list, True)
        self._add("tasks_save", "Create or update a local OMEGA task.", self._schema({"title": string, "state": string, "due_at": string, "detail": string, "id": string}, ["title"]), "LOCAL_REVERSIBLE_WRITE", ["tasks.write"], True, self._tasks_save)
        self._add("browser_navigate", "Open a web page in the controlled local browser.", self._schema({"url": string}, ["url"]), "READ", ["browser.read"], False, self._browser_navigate)
        self._add("browser_extract", "Read visible page text from the controlled browser.", self._schema({"selector": string, "max_chars": integer}), "READ", ["browser.read"], False, self._browser_extract)
        self._add("browser_fill", "Fill a form field in the controlled browser without submitting it.", self._schema({"selector": string, "value": string}, ["selector", "value"]), "EXTERNAL_REVERSIBLE_WRITE", ["browser.write"], True, self._browser_fill)
        self._add("browser_click", "Click an element in the controlled browser. Submission, purchase, publish, and account changes require confirmation.", self._schema({"selector": string, "high_impact": {"type": "boolean"}}, ["selector"]), "IRREVERSIBLE_OR_HIGH_IMPACT", ["browser.write"], False, self._browser_click)
        self._add("browser_screenshot", "Save a screenshot of the current controlled browser page.", self._schema({"path": string}, ["path"]), "LOCAL_REVERSIBLE_WRITE", ["browser.read", "files.write"], True, self._browser_screenshot)

    def model_tools(self) -> list[dict[str, Any]]:
        return [{"name": name, "description": tool.description, "parameters": tool.parameters} for name, tool in self.tools.items()]

    def contract(self, name: str) -> ToolContract:
        return self.tools[name].contract

    def call(self, name: str, args: dict[str, Any], dry_run: bool = False) -> tuple[dict[str, Any], Any]:
        if name not in self.tools:
            raise ToolError("UNKNOWN_TOOL", f"Unknown tool: {name}")
        if dry_run:
            return {"dry_run": True, "tool": name, "args": args}, None
        started = time.perf_counter()
        try:
            result, rollback = self.tools[name].handler(args)
            self.store.log("tool", name.replace("_", " ").title(), {"arguments": self._redact(args), "duration_ms": round((time.perf_counter() - started) * 1000, 2)})
            return result, rollback
        except ToolError:
            raise
        except (OSError, ValueError, KeyError, IndexError) as exc:
            raise ToolError("TOOL_FAILED", str(exc)) from exc

    @staticmethod
    def _redact(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: ("[secure]" if any(word in key.lower() for word in ("password", "secret", "token")) else RealToolRegistry._redact(item)) for key, item in value.items()}
        if isinstance(value, list):
            return [RealToolRegistry._redact(item) for item in value]
        return value

    def _safe_path(self, raw: str | Path, must_exist: bool = False) -> Path:
        path = Path(raw).expanduser().resolve()
        roots = [Path(item).resolve() for item in self.store.roots()]
        if not any(path == root or root in path.parents for root in roots):
            raise RootPermissionError(path)
        if must_exist and not path.exists():
            raise ToolError("NOT_FOUND", f"Path does not exist: {path}")
        return path

    def _files_list(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        root = self._safe_path(args["path"], True)
        iterator = root.rglob("*") if args.get("recursive", False) else root.iterdir()
        items = []
        for path in iterator:
            try:
                stat = path.stat()
                items.append({"path": str(path), "name": path.name, "kind": "folder" if path.is_dir() else "file", "size": stat.st_size if path.is_file() else None, "modified": stat.st_mtime})
            except OSError:
                continue
            if len(items) >= 1000:
                break
        return {"items": items, "truncated": len(items) >= 1000}, None

    def _files_search(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        root = self._safe_path(args["path"], True)
        needle = str(args["query"]).casefold()
        matches = []
        for path in root.rglob("*"):
            if len(matches) >= 250:
                break
            name_hit = needle in path.name.casefold()
            content_hit = False
            if args.get("content") and path.is_file() and path.stat().st_size <= 2_000_000 and path.suffix.lower() in {".txt", ".md", ".csv", ".json", ".py", ".ts", ".tsx"}:
                content_hit = needle in path.read_text(encoding="utf-8", errors="ignore").casefold()
            if name_hit or content_hit:
                matches.append({"path": str(path), "name_match": name_hit, "content_match": content_hit})
        return {"matches": matches}, None

    def _files_read(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        path = self._safe_path(args["path"], True)
        maximum = max(1, min(int(args.get("max_chars", 200_000)), 1_000_000))
        content = path.read_text(encoding="utf-8", errors="replace")
        return {"path": str(path), "content": content[:maximum], "truncated": len(content) > maximum}, None

    def _files_copy(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str]]:
        source = self._safe_path(args["source"], True)
        destination = self._safe_path(args["destination"])
        if destination.exists():
            raise ToolError("ALREADY_EXISTS", f"Destination already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination) if source.is_dir() else shutil.copy2(source, destination)
        return {"path": str(destination)}, ("remove_created", str(destination))

    def _files_move(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str, str]]:
        source = self._safe_path(args["source"], True)
        destination = self._safe_path(args["destination"])
        if destination.exists():
            raise ToolError("ALREADY_EXISTS", f"Destination already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        return {"path": str(destination)}, ("move_back", str(destination), str(source))

    def _files_create_folder(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str]]:
        path = self._safe_path(args["path"])
        existed = path.exists()
        path.mkdir(parents=True, exist_ok=True)
        return {"path": str(path), "created": not existed}, ("remove_created", str(path)) if not existed else None

    def _files_delete(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str, str]]:
        source = self._safe_path(args["path"], True)
        recycle = self.cache_root / "recycle" / f"{int(time.time())}-{uuid.uuid4().hex[:8]}-{source.name}"
        recycle.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(recycle))
        return {"recycled": str(source), "recovery_path": str(recycle)}, ("move_back", str(recycle), str(source))

    def _files_hash(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        path = self._safe_path(args["path"], True)
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return {"path": str(path), "algorithm": "sha256", "digest": digest.hexdigest()}, None

    def _files_watch(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        root = self._safe_path(args["path"], True)
        current = {str(path): path.stat().st_mtime_ns for path in root.rglob("*") if path.is_file()}
        key = "watch:" + hashlib.sha256(str(root).encode()).hexdigest()
        previous = self.store.setting(key, {})
        self.store.set_setting(key, current)
        return {"created": sorted(set(current) - set(previous)), "removed": sorted(set(previous) - set(current)), "modified": sorted(path for path in set(current) & set(previous) if current[path] != previous[path])}, None

    def _documents_extract(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        path = self._safe_path(args["path"], True)
        maximum = max(1, min(int(args.get("max_chars", 300_000)), 1_000_000))
        if path.suffix.lower() == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError as exc:
                raise ToolError("DEPENDENCY_MISSING", "PDF support is not installed") from exc
            reader = PdfReader(str(path))
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
            metadata = {str(key): str(value) for key, value in (reader.metadata or {}).items()}
            return {"path": str(path), "kind": "pdf", "pages": len(reader.pages), "metadata": metadata, "text": text[:maximum], "truncated": len(text) > maximum}, None
        text = path.read_text(encoding="utf-8", errors="replace")
        stat = path.stat()
        return {"path": str(path), "kind": mimetypes.guess_type(path.name)[0] or "text/plain", "metadata": {"size": stat.st_size, "modified": stat.st_mtime}, "text": text[:maximum], "truncated": len(text) > maximum}, None

    def _table_rows(self, path: Path, sheet: str | None = None) -> tuple[list[dict[str, Any]], list[str], Any]:
        if path.suffix.lower() == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                rows = list(reader)
                return rows, list(reader.fieldnames or []), None
        if path.suffix.lower() == ".xlsx":
            try:
                from openpyxl import load_workbook
            except ImportError as exc:
                raise ToolError("DEPENDENCY_MISSING", "XLSX support is not installed") from exc
            workbook = load_workbook(path)
            worksheet = workbook[sheet] if sheet else workbook.active
            values = list(worksheet.iter_rows(values_only=True))
            headers = [str(item) if item is not None else f"column_{index + 1}" for index, item in enumerate(values[0] if values else [])]
            return [dict(zip(headers, row)) for row in values[1:]], headers, (workbook, worksheet)
        raise ToolError("UNSUPPORTED_FORMAT", "Table must be CSV or XLSX")

    def _tables_inspect(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        path = self._safe_path(args["path"], True)
        rows, headers, book = self._table_rows(path, args.get("sheet"))
        sheets = book[0].sheetnames if book else [path.stem]
        if book:
            book[0].close()
        return {"path": str(path), "columns": headers, "row_count": len(rows), "sheets": sheets}, None

    def _tables_read(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        path = self._safe_path(args["path"], True)
        rows, headers, book = self._table_rows(path, args.get("sheet"))
        if book:
            book[0].close()
        limit = max(1, min(int(args.get("limit", 200)), 2000))
        return {"path": str(path), "columns": headers, "rows": rows[:limit], "truncated": len(rows) > limit}, None

    def _backup(self, path: Path) -> Path:
        backup = self.cache_root / "rollback" / f"{uuid.uuid4().hex}-{path.name}"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
        return backup

    def _write_rows(self, path: Path, rows: list[dict[str, Any]], headers: list[str], book: Any = None) -> None:
        if path.suffix.lower() == ".csv":
            temp = path.with_suffix(path.suffix + ".omega.tmp")
            with temp.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=headers)
                writer.writeheader()
                writer.writerows(rows)
            os.replace(temp, path)
            return
        workbook, worksheet = book
        worksheet.delete_rows(1, worksheet.max_row)
        worksheet.append(headers)
        for row in rows:
            worksheet.append([row.get(header) for header in headers])
        workbook.save(path)
        workbook.close()

    def _tables_append(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str, str]]:
        path = self._safe_path(args["path"], True)
        backup = self._backup(path)
        rows, headers, book = self._table_rows(path, args.get("sheet"))
        row = dict(args["row"])
        for key in row:
            if key not in headers:
                headers.append(key)
        rows.append(row)
        self._write_rows(path, rows, headers, book)
        return {"path": str(path), "row_index": len(rows) - 1}, ("restore_backup", str(backup), str(path))

    def _tables_update(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str, str]]:
        path = self._safe_path(args["path"], True)
        backup = self._backup(path)
        rows, headers, book = self._table_rows(path, args.get("sheet"))
        index = int(args["row_index"])
        rows[index].update(dict(args["patch"]))
        for key in args["patch"]:
            if key not in headers:
                headers.append(key)
        self._write_rows(path, rows, headers, book)
        return {"path": str(path), "row_index": index, "row": rows[index]}, ("restore_backup", str(backup), str(path))

    def _notes_list(self, _args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        return {"notes": self.store.notes()}, None

    def _notes_save(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        return self.store.upsert_note(str(args["title"]), str(args["body"]), args.get("id")), None

    def _tasks_list(self, _args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        return {"tasks": self.store.tasks()}, None

    def _tasks_save(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        return self.store.upsert_task(str(args["title"]), str(args.get("state", "open")), args.get("due_at"), str(args.get("detail", "")), args.get("id")), None

    def _ensure_browser(self):
        if self._page is not None:
            return self._page
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise ToolError("DEPENDENCY_MISSING", "Controlled browser support is not installed") from exc
        self._playwright = sync_playwright().start()
        edge_paths = [Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe", Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe"]
        executable = next((str(path) for path in edge_paths if path.is_file()), None)
        self._browser = self._playwright.chromium.launch(headless=True, executable_path=executable) if executable else self._playwright.chromium.launch(headless=True)
        self._page = self._browser.new_page(viewport={"width": 1440, "height": 900})
        return self._page

    def _browser_navigate(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        url = str(args["url"])
        if not url.startswith(("http://", "https://")):
            raise ToolError("INVALID_INPUT", "Only HTTP and HTTPS URLs are allowed")
        page = self._ensure_browser()
        response = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        return {"url": page.url, "title": page.title(), "status": response.status if response else None}, None

    def _browser_extract(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        page = self._ensure_browser()
        selector = args.get("selector") or "body"
        text = page.locator(selector).inner_text(timeout=15_000)
        maximum = max(1, min(int(args.get("max_chars", 100_000)), 500_000))
        return {"url": page.url, "title": page.title(), "text": text[:maximum], "truncated": len(text) > maximum}, None

    def _browser_fill(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str, str]]:
        page = self._ensure_browser()
        selector = str(args["selector"])
        locator = page.locator(selector)
        before = locator.input_value()
        locator.fill(str(args["value"]))
        return {"selector": selector, "filled": True}, ("browser_fill", selector, before)

    def _browser_click(self, args: dict[str, Any]) -> tuple[dict[str, Any], None]:
        page = self._ensure_browser()
        selector = str(args["selector"])
        page.locator(selector).click(timeout=15_000)
        return {"selector": selector, "url": page.url}, None

    def _browser_screenshot(self, args: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, str]]:
        path = self._safe_path(args["path"])
        if path.exists():
            raise ToolError("ALREADY_EXISTS", f"Destination already exists: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_browser().screenshot(path=str(path), full_page=True)
        return {"path": str(path)}, ("remove_created", str(path))

    def rollback(self, token: Any) -> None:
        if not token:
            return
        kind, *parts = token
        if kind == "remove_created":
            path = Path(parts[0])
            shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
        elif kind == "move_back":
            current, original = map(Path, parts)
            if current.exists():
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(current), str(original))
        elif kind == "restore_backup":
            backup, destination = map(Path, parts)
            if backup.exists():
                shutil.copy2(backup, destination)
                backup.unlink(missing_ok=True)
        elif kind == "browser_fill":
            selector, value = parts
            self._ensure_browser().locator(selector).fill(value)

    def close(self) -> None:
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
        self._page = self._browser = self._playwright = None
