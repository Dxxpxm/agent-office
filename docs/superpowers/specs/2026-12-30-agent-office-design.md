# Agent Office — design

## Intent

A local, read-only web view of what your OpenCode agents are doing right now:
each session is a person at a desk in a department, with the task they were
given and the step they are on. It should feel like looking across a real
office floor, not reading a log file.

## Goals

- Show real OpenCode sessions from the local SQLite database, live.
- Make active work obvious: who is working, what they are doing, what they were asked.
- Let you click any coworker for the full task, current step, recent trail and todos.
- Let you browse every session in an archive, filtered by project.
- Survive an empty or changed database without a blank screen; keep a demo floor.
- One command to run on Windows: `python app.py`. No third-party packages.
- Keep a copy on GitHub, with tests and a short recovery guide for future updates.

## Non-goals

- No writing to OpenCode's database, no sending prompts, no starting/stopping agents.
- No accounts, telemetry, cloud service, or remote access. Server binds to 127.0.0.1 only.
- No exact reconstruction of tool outputs or assistant answers; summaries only.

## Constraints

- Python 3.11+ standard library only; modern evergreen browser; no CDN or network assets.
- All database content is untrusted text: escape on the client, never inject as HTML.
- Read-only SQLite URI (`mode=ro`). The repo never contains `opencode.db` or user data.

## Approaches considered

1. **Static demo page** — quick, but fake; rejected.
2. **OpenCode plugin embedded in the app UI** — tightly coupled to internal UI APIs and
   more fragile across updates; rejected.
3. **Local Python server + single-page SVG floor plan** (chosen) — reads the same
   SQLite file the app uses, works in any browser, zero dependencies, easy to back up.

## Data

Tables used: `project`, `session_v2`, `session_message`, `session_part`, `todo`.
If `session_v2` is missing, older `session` / `message` / `part` tables are tried
with a best-effort mapping; anything else raises a readable schema error.

Per session we derive:

- **Task**: newest user message (`text`), whitespace-normalised; fallback to session title.
- **Department**: explicit custom agent name first, otherwise keyword scoring over title
  and task. Eight rooms: Research, Engineering, Design, Front Office, Quality, Docs,
  Trading, Video. Default is Engineering.
- **Status** (heuristic from timestamps and newest part):
  - `working` — a tool part is running/pending, or last update < 30s.
  - `thinking` — active and newest assistant message is still streaming.
  - `waiting` — active but no visible step for 2–15 minutes.
  - `away` — newest message is an `idle` event, or last update > 15 minutes ago.
- **Activity**: friendly label for the newest part, e.g. shell → "Running a command".
- **Trail**: newest 6 parts: tool name + short input summary, status, timestamp.
- **Coworker name**: stable first name picked from a fixed list by session-id hash.
- Counts, tokens, cost, model, timestamps, project, and todos come straight from the DB.

Snapshot filters: all projects or one project. Default is the project of the most
recently updated session. Floor shows up to each room's capacity (newest/live first);
archive lists every session in the filter.

## Server

`python app.py [--port 8765] [--db PATH] [--no-open] [--demo]`

- `GET /` and static files (`/static/app.js`, `/static/styles.css`).
- `GET /api/office?project=<id|all>&demo=1` → JSON snapshot.
- `GET /api/health` → schema check + database display path.
- `--demo` starts in demo mode by default (stored in `window.__OFFICE_DEMO__` via `/`).
- Errors are JSON with a readable message and a `hint`; UI shows a recovery panel with
  Retry and Open demo floor.

## Interface

**Look**: an illustrated architectural floor plan pinned on a deep-spruce desk.
Warm paper canvas, pastel-tinted rooms with distinct accent colours, oak desks,
laptops, little people and sticky-note task bubbles. One bold element: the floor
plan itself; the chrome around it stays quiet. Display type Bahnschrift, body Segoe
UI, data Cascadia Mono, all with system fallbacks.

**Floor**: SVG viewBox 1280×840. Research / Front Office / Docs on the left, Engineering
bullpen centre, Trading and Atrium (live board) on the bottom, Design / Quality / Video
on the right. Active coworkers animate (typing bob, blinking laptop, pulsing status);
away coworkers are dimmed and show their bubble only on hover/focus/selection.
Clicking or keyboard-activating a coworker selects them and opens the sidebar.

**Sidebar**: roster of live/recent people when nothing is selected; details when
selected — task, current step, metadata, trail, todos. **Archive** is a native
`<dialog>` listing every session in the current project filter. Header holds brand,
source chip (Live / Demo floor / Reconnecting), project picker, and Archive button.

**Quality floor**: responsive down to mobile (floor scrolls horizontally rather than
shrinking text to dust), visible focus, `prefers-reduced-motion` respected, text
escaped, no external requests.

## Demo mode

Deterministic sample roster covering every department (9 live, 1 away) built in
`demo_data.py`; used by `?demo=1`, `--demo`, and the recovery panel when the database
cannot be read. The UI clearly labels it "Demo floor".

## Maintenance

README covers run, configuration, data mapping, and "if OpenCode updates breaks the
view". `python app.py --health` prints a schema report. Unit tests build throwaway
SQLite fixtures and cover live/idle status, inference, trail summaries, schema drift,
demo data, and HTTP endpoints. GitHub Actions runs tests on push/PR.

## Decisions made here

- Private GitHub repository `Dxxpxm/agent-office`; standalone folder so unrelated
  workspace files and API keys never enter git history.
- Demo data ships in-repo; real data never does.
