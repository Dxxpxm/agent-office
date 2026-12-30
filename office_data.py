#!/usr/bin/env python3
"""Read-only snapshot of local OpenCode sessions, shaped for the Agent Office view."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

LIVE_WINDOW_MS = 15 * 60 * 1000
RUNNING_TOOL_WINDOW_MS = 60 * 1000
QUICK_STEP_MS = 45 * 1000
MAX_SESSIONS = 120
MAX_TASK_CHARS = 1400
MAX_TRAIL = 6

# shortcut: status and department are inferred from timestamps and keywords, not
# explicit OpenCode state. Re-check these windows if OpenCode changes its idle events.
class SchemaError(Exception):
    def __init__(self, message: str, detail: str | None = None):
        super().__init__(message)
        self.detail = detail


DEPARTMENTS: list[dict[str, str]] = [
    {"id": "research", "name": "Research", "role": "Researcher", "accent": "#4E7A45", "tint": "#DDE9D3"},
    {"id": "engineering", "name": "Engineering", "role": "Builder", "accent": "#2D6E99", "tint": "#D8E8F3"},
    {"id": "design", "name": "Design", "role": "Designer", "accent": "#A34C79", "tint": "#F2DDE7"},
    {"id": "front-office", "name": "Front Office", "role": "Coordinator", "accent": "#9A7421", "tint": "#F4E7C4"},
    {"id": "quality", "name": "Quality", "role": "Reviewer", "accent": "#B04C36", "tint": "#F6DCD6"},
    {"id": "docs", "name": "Docs", "role": "Technical writer", "accent": "#5B55A3", "tint": "#E4E2F5"},
    {"id": "trading", "name": "Trading", "role": "Trader", "accent": "#187C7C", "tint": "#D4ECEA"},
    {"id": "video", "name": "Video", "role": "Video editor", "accent": "#B4622A", "tint": "#F8E2CD"},
]
_DEPARTMENT_BY_ID = {d["id"]: d for d in DEPARTMENTS}

_EXPLICIT_AGENT_DEPARTMENT = {
    "orchestrator": "front-office",
    "planner": "front-office",
    "specifier": "front-office",
    "plan": "front-office",
    "designer": "design",
    "design": "design",
    "researcher": "research",
    "explore": "research",
    "reviewer": "quality",
    "tester": "quality",
    "security-auditor": "quality",
    "review": "quality",
    "documenter": "docs",
    "docs-writer": "docs",
    "trader": "trading",
    "video-editor": "video",
}

_DEPARTMENT_PATTERNS: dict[str, re.Pattern[str]] = {
    "research": re.compile(
        r"\bresearch\w*\b|\binvestigat\w*\b|\banaly[sz]\w*\b|\bcompare\b|\bcompetitor\w*\b"
        r"|\bmarket\b|\btrends?\b|\bfind out\b|\blook up\b|\bsources?\b|\bsearch for\b"
    ),
    "design": re.compile(
        r"\bdesign\w*\b|\bui\b|\bux\b|\blogo\w*\b|\bbrand\w*\b|\bmockups?\b|\bwireframe\w*\b"
        r"|\bpalette\b|\btypograph\w*\b|\bbanner\w*\b|\blayouts?\b|\bfigma\b|\bvisual\w*\b"
    ),
    "front-office": re.compile(
        r"\borchestrat\w*\b|\bspecs?\b|\bspecif\w*\b|\broadmaps?\b|\brequirements?\b"
        r"|\bworkflows?\b|\bstrateg\w*\b|\bbrainstorm\w*\b|\bscope\b|\bblueprint\b"
        r"|\bproposals?\b|\bcoordinate\b|\bplans?\b|\bplanning\b"
    ),
    "quality": re.compile(
        r"\breview\w*\b|\baudits?\b|\btest(?:s|ing)?\b|\bdebug\w*\b|\bsecur\w*\b|\bverif\w*\b"
        r"|\bvalidat\w*\b|\bquality\b|\bvulnerab\w*\b|\bbroken\b|\bfail(?:s|ing|ed|ure)?\b"
        r"|\bbugs?\b|\bqa\b|\bregressions?\b"
    ),
    "docs": re.compile(
        r"\bdocs?\b|\bdocument\w*\b|\breadme\b|\bguides?\b|\bmanual\b|\breports?\b|\bpdf\b"
        r"|\bdocx?\b|\bpptx?\b|\bslides?\b|\bpresentation\w*\b|\bspreadsheet\w*\b|\bexcel\b"
        r"|\bxlsx\b|\bmemo\b|\bletters?\b|\bwiki\b"
    ),
    "trading": re.compile(
        r"\bstocks?\b|\bportfolios?\b|\btrad(?:e|er|ing)\b|\bearnings\b|\b13f\b|\bsec\b"
        r"|\bfilings?\b|\binvest\w*\b|\btax(?:es)?\b|\bbroker\w*\b|\btickers?\b|\bdividends?\b"
        r"|\brebalance\b|\bwatchlist\b|\bcrypto\b|\bprices?\b"
    ),
    "video": re.compile(
        r"\bvideos?\b|\byoutube\b|\bdavinci\b|\bresolve\b|\bb-?roll\b|\bcaptions?\b"
        r"|\bsubtitles?\b|\bthumbnails?\b|\bshorts?\b|\bedit(?:ing|or)?\b|\brender\w*\b"
        r"|\bfootage\b|\bclips?\b|\btranscri\w*\b"
    ),
    "engineering": re.compile(
        r"\bimplement\w*\b|\bbuild\w*\b|\bcod(?:e|ing)\b|\bscripts?\b|\brepos?(?:sitory)?\b"
        r"|\bgithub\b|\bgit\b|\bapis?\b|\bapps?\b|\bwebsites?\b|\bpython\b|\bjavascript\b"
        r"|\btypescript\b|\bfix\w*\b|\brefactor\w*\b|\bdeploy\w*\b|\bcommit\w*\b|\bpush\w*\b"
        r"|\bautomate\w*\b|\bdashboards?\b|\bfeatures?\b|\bsoftware\b|\bprogram\w*\b"
        r"|\bterminal\b|\binstall\w*\b|\berrors?\b|\bkernel\b|\blinux\b|\bmake\b|\bcreate\b|\bwrite\b"
        r"|\badd\w*\b|\bexport\w*\b|\bpages?\b|\bcomponents?\b|\bforms?\b|\bbuttons?\b"
    ),
}

TOOL_LABELS = {
    "shell": "Running a command",
    "bash": "Running a command",
    "read": "Reading a file",
    "edit": "Editing a file",
    "write": "Writing a file",
    "glob": "Finding files",
    "grep": "Searching the code",
    "skill": "Loading a skill",
    "execute": "Running code",
    "task": "Delegating to an agent",
    "websearch": "Searching the web",
    "webfetch": "Fetching a page",
    "todowrite": "Updating the plan",
    "todoread": "Checking the plan",
    "question": "Asking a question",
    "apply_patch": "Applying a patch",
    "patch": "Applying a patch",
    "list": "Listing files",
}

NAME_POOL = [
    "Maya", "Theo", "Ada", "Linus", "Nia", "Omar", "Ines", "Kenji", "Priya", "Luca",
    "Zara", "Milo", "Sana", "Felix", "Cleo", "Arjun", "Tessa", "Hugo", "Mina", "Rafi",
    "Nora", "Idris", "Wren", "Pablo", "Yuki", "Greta", "Leila", "Otto", "Kai", "Anya",
    "Bruno", "Sofia",
]

_REQUIRED = {
    "v2": {
        "project": {"id", "worktree"},
        "session_v2": {
            "id", "project_id", "title", "agent", "model", "cost", "tokens_input", "tokens_output",
            "tokens_reasoning", "tokens_cache_read", "time_created", "time_updated",
        },
        "session_message": {"session_id", "type", "seq", "time_updated", "data"},
        "session_part": {"session_id", "type", "time_updated", "data"},
    },
    "legacy": {
        "project": {"id", "worktree"},
        "session": {
            "id", "project_id", "title", "agent", "model", "cost", "tokens_input", "tokens_output",
            "tokens_reasoning", "tokens_cache_read", "time_created", "time_updated",
        },
        "message": {"session_id", "time_updated", "data"},
        "part": {"session_id", "time_updated", "data"},
    },
}


def default_db_path() -> Path:
    env = os.environ.get("OPENCODE_DB")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".local" / "share" / "opencode" / "opencode.db"


def display_path(path: Path) -> str:
    try:
        rel = path.resolve().relative_to(Path.home().resolve())
        return "~/" + rel.as_posix()
    except ValueError:
        return path.as_posix()


def _connect_ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    return con


def _table_columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in con.execute(f'PRAGMA table_info("{table}")')}


def _detect_backend(con: sqlite3.Connection) -> str:
    tables = {row["name"] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    candidates = ["v2", "legacy"] if "session_v2" in tables else (["legacy"] if "session" in tables else [])
    if not candidates:
        raise SchemaError(
            "No OpenCode session tables found in this database (expected session_v2 or session).",
            "Expected session_v2 (or the older session table) alongside project, message and part tables. "
            "Point --db at your OpenCode opencode.db.",
        )
    missing: list[str] = []
    for backend in candidates:
        for table, columns in _REQUIRED[backend].items():
            if table not in tables:
                missing.append(f"{table} (table)")
            else:
                absent = columns - _table_columns(con, table)
                if absent:
                    missing.append(f"{table}.{', '.join(sorted(absent))}")
        if not missing:
            return backend
        if len(candidates) == 1:
            break
    raise SchemaError(
        "OpenCode's database layout has changed since this view was written.",
        "Missing or renamed: " + "; ".join(missing) + ". Run `python app.py --health` for a schema report.",
    )


def check_schema(db_path: Path | str | None = None) -> dict[str, Any]:
    path = Path(db_path) if db_path else default_db_path()
    result: dict[str, Any] = {
        "ok": False,
        "db": display_path(path),
        "schema": None,
        "error": None,
        "detail": None,
        "hint": None,
    }
    if not path.is_file():
        result["error"] = "OpenCode database not found."
        result["hint"] = f"Looked for {display_path(path)}. Pass --db PATH or set OPENCODE_DB."
        return result
    try:
        con = _connect_ro(path)
        try:
            result["schema"] = _detect_backend(con)
            result["ok"] = True
        finally:
            con.close()
    except SchemaError as exc:
        result["error"] = str(exc)
        result["detail"] = exc.detail
        result["hint"] = "Open the demo floor at /?demo=1, or update office_data.py / _REQUIRED for the new layout."
    except sqlite3.Error as exc:
        result["error"] = "Could not open the OpenCode database read-only."
        result["detail"] = str(exc)
        result["hint"] = "Close any tool locking the file, or pass a different --db PATH."
    return result


def _loads(raw: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}


def _clean(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _excerpt(text: Any, limit: int) -> str:
    cleaned = _clean(text)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def infer_department(agent: str | None, title: str | None, task: str | None) -> str:
    explicit = _EXPLICIT_AGENT_DEPARTMENT.get((agent or "").strip().lower())
    if explicit:
        return explicit
    hay_title = (title or "").lower()
    hay = hay_title + " " + (task or "").lower()
    best_id, best_score = "engineering", 0
    for dept in DEPARTMENTS:
        pattern = _DEPARTMENT_PATTERNS[dept["id"]]
        score = len(pattern.findall(hay)) + len(pattern.findall(hay_title))
        if score > best_score:
            best_id, best_score = dept["id"], score
    return best_id


def _coworker_name(session_id: str, used: set[str]) -> str:
    digest = hashlib.sha1(session_id.encode("utf-8")).digest()
    base = NAME_POOL[digest[0] % len(NAME_POOL)]
    name = base
    if name in used:
        name = f"{base} {chr(65 + digest[1] % 26)}."
    step = 2
    while name in used:
        name = f"{base} {chr(65 + digest[step % 8] % 26)}."
        step += 1
    used.add(name)
    return name


def _tool_base(tool: str) -> str:
    return re.split(r"__|\.", tool.lower())[-1]


def _shell_first_line(command: Any) -> str:
    lines = [line.strip() for line in str(command or "").splitlines() if line.strip()]
    noise = {"@'", "'@", '"@', "'@ | python -", "@' | python -"}
    for line in lines:
        if line not in noise and not line.startswith("'@ |"):
            return line
    return lines[0] if lines else ""


def _tool_summary(tool: str, state: dict[str, Any]) -> str:
    base = _tool_base(tool)
    inp = state.get("input")
    if not isinstance(inp, dict):
        inp = {}
    if base in ("shell", "bash"):
        value = _shell_first_line(inp.get("command"))
    elif base in ("read", "edit", "write", "apply_patch", "patch"):
        value = inp.get("filePath") or inp.get("path") or inp.get("file_path") or inp.get("patchText") or ""
    elif base in ("glob", "grep", "list"):
        value = inp.get("pattern") or inp.get("path") or ""
    elif base == "skill":
        value = inp.get("name") or inp.get("skill") or ""
    elif base == "task":
        value = inp.get("description") or inp.get("prompt") or ""
    elif base == "websearch":
        value = inp.get("query") or ""
    elif base == "webfetch":
        value = inp.get("url") or ""
    elif base in ("todowrite", "todoread"):
        todos = inp.get("todos")
        value = f"{len(todos)} tasks" if isinstance(todos, list) else ""
    elif base == "question":
        questions = inp.get("questions")
        value = ""
        if isinstance(questions, list) and questions and isinstance(questions[0], dict):
            value = questions[0].get("question") or questions[0].get("header") or ""
    else:
        value = state.get("title") or (json.dumps(inp, ensure_ascii=False) if inp else "")
    if not value:
        value = state.get("title") or tool
    return _excerpt(value, 120)


def _part_view(raw: Any, at: int) -> dict[str, Any] | None:
    data = _loads(raw)
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    if kind == "tool" or ("state" in data and ("name" in data or "tool" in data)):
        state = data.get("state") if isinstance(data.get("state"), dict) else {}
        tool = str(data.get("name") or data.get("tool") or "tool")
        status = str(state.get("status") or "completed")
        return {
            "kind": "tool", "tool": tool, "status": status,
            "summary": _tool_summary(tool, state), "at": at,
            "running": status in ("running", "pending"),
        }
    if kind == "reasoning":
        text = _excerpt(data.get("text"), 110)
        return {"kind": "reasoning", "tool": None, "status": "", "summary": text or "Thinking it through",
                "at": at, "running": False}
    if kind == "text":
        text = _excerpt(data.get("text"), 110)
        return {"kind": "text", "tool": None, "status": "", "summary": text or "Writing a reply",
                "at": at, "running": False}
    if kind in ("step-finish", "step-start", "snapshot", "patch"):
        return None
    return {"kind": str(kind or "other"), "tool": None, "status": "", "summary": str(kind or "step"),
            "at": at, "running": False}


def _user_text(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    text = data.get("text")
    if not isinstance(text, str):
        return ""
    return _clean(text)[:MAX_TASK_CHARS]


def _message_meta(row: sqlite3.Row, backend: str) -> tuple[str, bool, int]:
    data = _loads(row["data"])
    at = int(row["time_updated"] or 0)
    if backend == "v2":
        kind = str(row["type"] or "")
        completed = True
        if kind == "assistant":
            timing = data.get("time") if isinstance(data, dict) and isinstance(data.get("time"), dict) else {}
            completed = bool(timing.get("completed"))
        return kind, completed, at
    if not isinstance(data, dict):
        return "", True, at
    kind = str(data.get("role") or "")
    timing = data.get("time") if isinstance(data.get("time"), dict) else {}
    completed = bool(timing.get("completed") or data.get("finish") or data.get("error"))
    return kind, completed, at


def _project_name(worktree: Any) -> str:
    clean = str(worktree or "").strip().rstrip("/\\")
    if not clean or clean == "/":
        return "Global"
    name = re.split(r"[\\/]", clean)[-1]
    if re.fullmatch(r"[A-Za-z]:", name) or not name:
        return clean
    return name


def _model_name(raw: Any) -> str:
    data = _loads(raw)
    if not isinstance(data, dict):
        return str(raw or "unknown")
    model_id = data.get("id") or data.get("modelID") or "unknown"
    provider = data.get("providerID") or data.get("provider")
    return f"{provider}/{model_id}" if provider else str(model_id)


def _status_for(age_ms: int, msg_kind: str, msg_done: bool, msg_age_ms: int, running_tool: bool) -> str:
    if age_ms > LIVE_WINDOW_MS:
        return "away"
    if msg_kind == "idle":
        return "away"
    if running_tool:
        return "working"
    if msg_kind == "assistant" and not msg_done:
        return "thinking"
    if msg_kind == "user" and msg_age_ms <= 120_000:
        return "thinking"
    if age_ms <= QUICK_STEP_MS:
        return "working"
    return "waiting"


def _status_display(status: str) -> str:
    return {"working": "Working", "thinking": "Thinking", "waiting": "Standing by", "away": "Away"}[status]


def _build_agent(
    con: sqlite3.Connection, backend: str, row: sqlite3.Row, now: int, used_names: set[str],
    projects_by_id: dict[str, dict[str, Any]], has_todo: bool,
) -> dict[str, Any]:
    sid = str(row["id"])
    title = _clean(row["title"]) or "Untitled session"
    created_at = int(row["time_created"] or 0)
    session_updated = int(row["time_updated"] or 0)

    task = ""
    msg_kind, msg_done, msg_at = "", True, 0
    if backend == "v2":
        user_row = con.execute(
            "SELECT data FROM session_message WHERE session_id=? AND type='user' ORDER BY seq DESC LIMIT 1", (sid,)
        ).fetchone()
        if user_row:
            task = _user_text(_loads(user_row["data"]))
        msg_row = con.execute(
            "SELECT type, time_updated, data FROM session_message WHERE session_id=? ORDER BY seq DESC LIMIT 1", (sid,)
        ).fetchone()
        if msg_row:
            msg_kind, msg_done, msg_at = _message_meta(msg_row, backend)
        part_rows = con.execute(
            "SELECT data, time_updated FROM session_part WHERE session_id=? ORDER BY time_updated DESC LIMIT 12", (sid,)
        ).fetchall()
    else:
        msg_rows = con.execute(
            "SELECT data, time_updated FROM message WHERE session_id=? ORDER BY time_updated DESC LIMIT 30", (sid,)
        ).fetchall()
        for index, mrow in enumerate(msg_rows):
            data = _loads(mrow["data"])
            role = data.get("role") if isinstance(data, dict) else ""
            if index == 0:
                msg_kind, msg_done, msg_at = _message_meta(mrow, backend)
            if role == "user" and not task:
                task = _user_text(data)
        part_rows = con.execute(
            "SELECT data, time_updated FROM part WHERE session_id=? ORDER BY time_updated DESC LIMIT 12", (sid,)
        ).fetchall()

    task = task or title

    trail: list[dict[str, Any]] = []
    newest_part: dict[str, Any] | None = None
    running_part: dict[str, Any] | None = None
    last_part_at = 0
    for prow in part_rows:
        at = int(prow["time_updated"] or 0)
        view = _part_view(prow["data"], at)
        if not view:
            continue
        if not last_part_at:
            last_part_at = at
        entry = {k: view[k] for k in ("kind", "tool", "summary", "status", "at")}
        if newest_part is None:
            newest_part = entry
        if view["running"] and running_part is None and now - at <= RUNNING_TOOL_WINDOW_MS:
            running_part = entry
        if len(trail) < MAX_TRAIL:
            trail.append(entry)

    updated_at = max(session_updated, msg_at, last_part_at)
    age_ms = max(0, now - updated_at)
    msg_age_ms = max(0, now - msg_at) if msg_at else age_ms
    status = _status_for(age_ms, msg_kind, msg_done, msg_age_ms, running_part is not None)
    if not part_rows and not msg_at and age_ms > QUICK_STEP_MS:
        status = "away"  # a bare old session with no messages or parts is not on shift

    if status == "working":
        if running_part:
            tool = running_part["tool"] or "tool"
            activity = TOOL_LABELS.get(_tool_base(tool), f"Using {tool}")
            detail = running_part["summary"]
        else:
            activity, detail = "Moving to the next step", (newest_part["summary"] if newest_part else "")
    elif status == "thinking":
        activity = "Thinking it through"
        detail = newest_part["summary"] if newest_part and newest_part["kind"] in ("reasoning", "text") else (
            newest_part["summary"] if newest_part else ""
        )
    elif status == "waiting":
        activity, detail = "Standing by", (newest_part["summary"] if newest_part else "")
    else:
        activity, detail = "Away from desk", ""

    project = projects_by_id.get(str(row["project_id"]), {})
    dept_id = infer_department(row["agent"], title, task)
    dept = _DEPARTMENT_BY_ID[dept_id]
    model = _model_name(row["model"])

    todos: list[dict[str, str]] = []
    if has_todo:
        try:
            todos = [
                {"content": _clean(t["content"]), "status": str(t["status"] or "")}
                for t in con.execute(
                    "SELECT content, status FROM todo WHERE session_id=? ORDER BY position LIMIT 8", (sid,)
                )
            ]
        except sqlite3.Error:
            todos = []

    return {
        "id": sid,
        "name": _coworker_name(sid, used_names),
        "role": dept["role"],
        "department": dept_id,
        "title": title,
        "task": task,
        "status": status,
        "status_label": _status_display(status),
        "is_live": status != "away",
        "activity": activity,
        "activity_detail": detail,
        "agent_mode": str(row["agent"] or "unknown"),
        "model": model,
        "project_id": str(row["project_id"] or ""),
        "project_name": project.get("name", "Project"),
        "worktree": project.get("worktree", ""),
        "created_at": created_at,
        "updated_at": updated_at,
        "duration_ms": max(0, updated_at - created_at),
        "tokens": {
            "input": int(row["tokens_input"] or 0),
            "output": int(row["tokens_output"] or 0),
            "reasoning": int(row["tokens_reasoning"] or 0),
            "cache_read": int(row["tokens_cache_read"] or 0),
        },
        "cost": float(row["cost"] or 0.0),
        "trail": trail,
        "todos": todos,
    }


def get_office_snapshot(
    db_path: Path | str | None = None,
    project_id: str | None = None,
    now_ms: int | None = None,
) -> dict[str, Any]:
    path = Path(db_path) if db_path else default_db_path()
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    if not path.is_file():
        raise SchemaError("OpenCode database not found.", f"Looked for {display_path(path)}.")
    try:
        con = _connect_ro(path)
    except sqlite3.Error as exc:
        raise SchemaError("Could not open the OpenCode database read-only.", str(exc)) from exc
    try:
        backend = _detect_backend(con)
        has_todo = "todo" in {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        sess_table = "session_v2" if backend == "v2" else "session"

        project_rows = con.execute(
            f"""SELECT p.id, p.worktree, COUNT(s.id) AS session_count, MAX(COALESCE(s.time_updated, 0)) AS last_active
                FROM project p LEFT JOIN {sess_table} s ON s.project_id = p.id
                GROUP BY p.id ORDER BY last_active DESC, p.worktree"""
        ).fetchall()
        projects: list[dict[str, Any]] = []
        projects_by_id: dict[str, dict[str, Any]] = {}
        for prow in project_rows:
            worktree = str(prow["worktree"] or "")
            item = {
                "id": str(prow["id"]),
                "name": _project_name(worktree),
                "worktree": worktree,
                "session_count": int(prow["session_count"] or 0),
                "last_active": int(prow["last_active"] or 0),
            }
            projects_by_id[item["id"]] = item
            if item["session_count"] > 0:
                projects.append(item)

        project_ids = {p["id"] for p in projects}
        if project_id == "all":
            selected = "all"
        elif project_id in project_ids:
            selected = str(project_id)
        elif projects:
            selected = projects[0]["id"]
        else:
            selected = "all"

        base_sql = (
            "SELECT id, project_id, title, agent, model, cost, tokens_input, tokens_output, tokens_reasoning, "
            f"tokens_cache_read, time_created, time_updated FROM {sess_table}"
        )
        if selected == "all":
            session_rows = con.execute(
                f"{base_sql} ORDER BY COALESCE(time_updated, 0) DESC, id LIMIT ?", (MAX_SESSIONS,)
            ).fetchall()
        else:
            session_rows = con.execute(
                f"{base_sql} WHERE project_id=? ORDER BY COALESCE(time_updated, 0) DESC, id LIMIT ?",
                (selected, MAX_SESSIONS),
            ).fetchall()

        used_names: set[str] = set()
        agents = [
            _build_agent(con, backend, row, now, used_names, projects_by_id, has_todo) for row in session_rows
        ]
        agents.sort(key=lambda a: (not a["is_live"], -a["updated_at"], a["name"]))

        counts = {
            "sessions": len(agents),
            "live": sum(1 for a in agents if a["is_live"]),
            "working": sum(1 for a in agents if a["status"] == "working"),
            "thinking": sum(1 for a in agents if a["status"] == "thinking"),
            "waiting": sum(1 for a in agents if a["status"] == "waiting"),
            "away": sum(1 for a in agents if a["status"] == "away"),
        }
        return {
            "ok": True,
            "source": "live",
            "demo": False,
            "schema": backend,
            "db_path": display_path(path),
            "generated_at": now,
            "selected_project": selected,
            "projects": projects,
            "departments": DEPARTMENTS,
            "counts": counts,
            "agents": agents,
        }
    except SchemaError:
        raise
    except sqlite3.Error as exc:
        raise SchemaError("Could not read the OpenCode database while building the office floor.", str(exc)) from exc
    finally:
        con.close()
