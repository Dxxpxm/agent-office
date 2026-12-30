# Agent Office

A local, read-only view of your OpenCode agents at work. Each OpenCode session is a
coworker at a desk in an office department, with the task they were given, the step
they are on right now, and a short trail of recent steps. Everything comes from the
same SQLite database OpenCode already uses on your machine.

![Agent Office demo floor](docs/screenshots/demo-desktop.png)

## Quick start (Windows)

1. Install [Python 3.11 or newer](https://www.python.org/downloads/) (no packages needed).
2. Double-click `start-office.bat`, or open a terminal in this folder and run:

   ```powershell
   python app.py
   ```

3. Your browser opens `http://127.0.0.1:8765`. Leave the terminal open; press
   `Ctrl+C` to stop.

No OpenCode sessions yet, or want to look around first? Open
`http://127.0.0.1:8765/?demo=1` (or run `python app.py --demo`).

## Options

```text
python app.py [--port 8765] [--db PATH] [--no-open] [--demo] [--health]
```

| Flag | What it does |
| --- | --- |
| `--port N` | Port on `127.0.0.1` (default `8765`). |
| `--db PATH` | OpenCode database to read. Defaults to `OPENCODE_DB`, then `~/.local/share/opencode/opencode.db`. |
| `--no-open` | Do not open the browser automatically. |
| `--demo` | Start on the built-in demo floor. |
| `--health` | Print a JSON schema report for the database and exit. |

The page refreshes itself every 2.5 seconds and keeps the project and coworker you
have selected. Use the project picker to switch between projects or view all of them,
and **All sessions** to browse every session in the current filter.

## What you are looking at

- **Eight departments** — Research, Engineering, Design, Front Office, Quality, Docs,
  Trading, Video. A session lands in one of them by explicit custom agent name or by
  keywords in its title and task; the default is Engineering.
- **Status** — Working (a tool is running or the session moved in the last 45s),
  Thinking (assistant is still streaming or the user just asked), Standing by
  (active within the last 15 minutes), Away (idle event or quiet for over 15 minutes).
- **Coworker names** are friendly aliases picked from a fixed list by a hash of the
  session ID, so the same session keeps the same name.
- **Click any coworker** for the full task, current activity, recent trail, checklist
  (if the session used the todo tool), model, project, time on task, tokens and cost.
- **Atrium board** shows how many sessions are at their desks in the current filter.

![Detail view](docs/screenshots/demo-detail.png)

## How it reads OpenCode

The server opens `opencode.db` read-only (`mode=ro`) with Python's built-in `sqlite3`
and never writes to it. It uses these tables:

| Table | Used for |
| --- | --- |
| `project` | Project list and worktree paths. |
| `session_v2` | Session title, agent, model, tokens, cost, timestamps. |
| `session_message` | Newest user task text, newest message type (assistant streaming, `idle`). |
| `session_part` | Newest tool/reasoning/text parts → current activity and recent trail. |
| `todo` | Checklist items for a session, if present. |

If `session_v2` is missing (older OpenCode databases), the legacy `session`,
`message` and `part` tables are tried instead.

The database is re-opened read-only for each refresh; nothing is cached or uploaded.
The server binds `127.0.0.1` only and the page makes no external requests.

## If an OpenCode update breaks the view

OpenCode's database layout is internal and may change. When it does, Agent Office
fails cleanly instead of showing a blank page:

1. **Read the message.** The page shows "Live floor unavailable" with the missing
   tables/columns, plus buttons to **Try again** or **Open demo floor**.
2. **Run the health check:**

   ```powershell
   python app.py --health
   ```

   It prints which schema (`v2` or `legacy`) was detected and what is missing.
3. **Inspect the new layout.** With Python installed, run:

   ```powershell
   python -c "import sqlite3, pathlib; c=sqlite3.connect(pathlib.Path.home()/'.local/share/opencode/opencode.db'); print('\n'.join(r[0]+': '+r[1] for r in c.execute(\"select name, sql from sqlite_master where type='table'\")))"
   ```

4. **Update the reader.** In `office_data.py`, adjust `_REQUIRED` (the tables and
   columns checked at startup) and the SQL in `get_office_snapshot()` /
   `_build_agent()`. The tests in `tests/test_office_data.py` build a small fixture
   database, so you can copy the new column names there and run
   `python -m unittest discover -s tests -v` until green. If the JSON field names
   change, update the mapping in `_build_agent()`; the frontend only relies on the
   snapshot shape documented in `docs/superpowers/specs/2026-12-30-agent-office-design.md`.
5. **Fall back to demo mode** while fixing (`?demo=1`) - it never touches the database.
6. **Restore an older copy** from this repository's history or GitHub if needed.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The suite uses temporary fixture databases only (never your real OpenCode data) and
covers status inference, department inference, legacy tables, schema errors, the
demo floor, HTTP routes, path traversal, and the missing-database recovery payload.
GitHub Actions runs the same command on every push.

## Privacy

- The server listens on `127.0.0.1` and has no accounts, telemetry, or remote calls.
- Your `opencode.db`, task text, and session data never enter this repository; only
  the synthetic demo screenshots and code are committed.
- The page escapes every database string before it reaches the DOM.
- To recover on a new machine, clone this private repository, install Python 3.11+,
  and run `python app.py`; it will read that machine's OpenCode database.

## Project layout

```text
app.py               local HTTP server and CLI
office_data.py       read-only OpenCode database reader
demo_data.py         deterministic sample roster
static/              index.html, styles.css, app.js, favicon.svg
tests/               unittest suite (fixtures only)
start-office.bat     Windows launcher
docs/                design, plan, demo screenshots
.github/workflows/   test workflow
```

Demo floor at a phone width:

<img src="docs/screenshots/demo-mobile.png" width="300" alt="Agent Office demo floor on a phone">
