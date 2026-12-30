# Agent Office Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local live floor-plan view of real OpenCode agent sessions and tasks, backed up on GitHub.

**Architecture:** Stdlib-only Python server reads OpenCode's SQLite DB read-only and returns one JSON snapshot; a static single-page app renders an SVG office, sidebar and archive.

**Tech Stack:** Python 3.11+ (`http.server`, `sqlite3`, `unittest`), vanilla HTML/CSS/JS/SVG.

**Spec:** `docs/superpowers/specs/2026-12-30-agent-office-design.md`

## Global Constraints

- No third-party packages, no CDN, no external network requests at runtime.
- Bind `127.0.0.1` only; SQLite opened read-only; never commit local data or keys.
- Escape every database-derived string before inserting into HTML.
- Tests: `python -m unittest discover -s tests -v` must pass.

## Review Focus

- DB text containing `<script>` or quotes must render as text, never markup.
- Schema missing/changed must yield a readable 503 JSON payload and demo fallback, never a traceback page.
- A session with no user text, missing parts, or stale pending tool must not crash or look active forever.
- Concurrent active sessions in different projects must be filtered and counted correctly.
- Demo mode must be clearly labelled and never mix demo agents with live counts.

---

### Task 1: Data layer

**Files:** Create `office_data.py`; Test `tests/test_office_data.py`.

**Interfaces:**
- `class SchemaError(Exception)` with `.detail`.
- `default_db_path() -> Path`, `display_path(path: Path) -> str`.
- `get_office_snapshot(db_path: Path, project_id: str | None = None, now_ms: int | None = None) -> dict`
- `check_schema(db_path: Path) -> dict` (no exception; `{"ok": bool, "error": str|None, "detail": str|None, "db": str}`).

- [ ] Write fixture tests: `make_db()` builds minimal `project`, `session_v2`, `session_message`, `session_part`, `todo` tables. Cover: active session with running shell part → `working`, streaming assistant → `thinking`, idle event → `away`, stale pending part → `away`; department keyword inference; task fallback to title; stable names; trail newest-first summaries; project filter and counts; missing table → `SchemaError`.
- [ ] Run tests → fail (module missing).
- [ ] Implement read-only connection, schema check, inference, snapshot builder. Constants: live window 900s, idle-event grace 25s.
- [ ] Run tests → pass; commit `feat: read OpenCode sessions into office snapshots`.

### Task 2: Demo floor

**Files:** Create `demo_data.py`; Test `tests/test_demo_data.py`.

**Interfaces:**
- `build_demo_snapshot(now_ms: int) -> dict` returns the same snapshot shape with `source="demo"`, `db_path=None`, 10 agents, all 8 departments, fixed project id `"demo"`.

- [ ] Test: every department has ≥1 agent; ≥8 live; counts match; timestamps relative to `now_ms`; `source == "demo"`.
- [ ] Implement static roster (names, tasks, statuses, trails, todos) with timestamps offset from `now_ms`.
- [ ] Run tests → pass; commit `feat: add deterministic demo floor`.

### Task 3: HTTP server

**Files:** Create `app.py`, `tests/test_server.py`.

**Interfaces:**
- `create_server(host, port, db_path, demo=False) -> ThreadingHTTPServer`; `main(argv=None) -> int`.
- Routes: `/`, `/static/*`, `/api/office`, `/api/health`.
- CLI: `--port`, `--db`, `--no-open`, `--demo`, `--health`.

- [ ] Tests: start server on port 0 in temp dir; GET `/` is 200 HTML with no-cache and CSP headers; `/api/office?demo=1` returns demo JSON; `/api/health` returns ok; missing DB → `/api/office` returns 503 JSON with `hint`; path traversal `/static/../app.py` is 404.
- [ ] Implement handler, JSON errors, static serving from `static/` only, default browser open skipped for `--no-open`/tests.
- [ ] Run tests → pass; commit `feat: serve the office locally`.

### Task 4: Floor, sidebar, archive

**Files:** Create `static/index.html`, `static/styles.css`, `static/app.js`.

- [ ] `index.html`: header (brand, source chip, project select, archive button), main floor panel with SVG + error panel, sidebar, archive `<dialog>`, script/link tags.
- [ ] `styles.css`: deep-spruce chrome + paper panels, department tokens, room/desk SVG styling, worker animations, responsive breakpoints, focus styles, reduced-motion block.
- [ ] `app.js`:
  - `fetchSnapshot()` with AbortController-free polling every 2.5s, keep selected project/id across refresh, show "Reconnecting" only after a failure.
  - `renderFloor()` builds 8 rooms from `LAYOUT`, slots agents (live first), draws desk/person/laptop/bubble/status, empty-room illustration, Atrium live board; agent clicks/Enter/Space select.
  - `renderSidebar()` roster vs details (task, step, meta, trail, todos).
  - `renderArchive()` lists all sessions; project picker; error panel Retry + `?demo=1`; all dynamic text goes through `esc()`.
- [ ] Verify with headless browser screenshots of demo and live views, at desktop and mobile widths; check console errors and a script-tag task injection in demo data.
- [ ] Commit `feat: paint the live office floor`.

### Task 5: Repo hygiene, docs, publish

**Files:** `README.md`, `start-office.bat`, `.gitignore`, `.github/workflows/tests.yml`, `docs/screenshots/floor-demo.png`.

- [ ] README: what it is, screenshot, quick start, options, how it reads OpenCode, recovery after OpenCode updates, tests, privacy.
- [ ] Add `.gitignore` (`__pycache__`, `.venv`, `*.db*`, `.env`), test workflow, Windows launcher.
- [ ] Run full test suite + live smoke check against the real DB; capture demo screenshot.
- [ ] `git init -b main`, local git identity, commit, `gh repo create Dxxpxm/agent-office --private --source . --push`.
- [ ] Verify remote repo and Actions run.
