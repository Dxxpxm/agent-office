import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from office_data import (
    SchemaError,
    check_schema,
    get_office_snapshot,
    infer_department,
)

NOW = 1_800_000_000_000
PROJECT_A = "proj-a"
PROJECT_B = "proj-b"


def make_db(path: Path, *, legacy: bool = False) -> None:
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.executescript(
        """
        CREATE TABLE project (id TEXT PRIMARY KEY, worktree TEXT, name TEXT, time_created INTEGER, time_updated INTEGER);
        CREATE TABLE todo (session_id TEXT, content TEXT, status TEXT, priority TEXT, position INTEGER, time_created INTEGER, time_updated INTEGER);
        """
    )
    session_extra = "" if legacy else ", time_idle INTEGER"
    cur.execute(
        f"""CREATE TABLE {'session' if legacy else 'session_v2'} (
            id TEXT PRIMARY KEY, project_id TEXT, parent_id TEXT, title TEXT, agent TEXT, model TEXT,
            cost REAL, tokens_input INTEGER, tokens_output INTEGER, tokens_reasoning INTEGER,
            tokens_cache_read INTEGER, time_created INTEGER, time_updated INTEGER{session_extra})"""
    )
    if legacy:
        cur.executescript(
            """
            CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, time_updated INTEGER, data TEXT);
            CREATE TABLE part (id TEXT PRIMARY KEY, session_id TEXT, message_id TEXT, time_created INTEGER, time_updated INTEGER, data TEXT);
            """
        )
    else:
        cur.executescript(
            """
            CREATE TABLE session_message (id TEXT PRIMARY KEY, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, time_updated INTEGER, data TEXT);
            CREATE TABLE session_part (message_id TEXT, session_id TEXT, ordinal INTEGER, type TEXT, time_created INTEGER, time_updated INTEGER, data TEXT,
                                       PRIMARY KEY (message_id, ordinal));
            """
        )
    cur.execute("INSERT INTO project VALUES (?,?,?,?,?)", (PROJECT_A, "C:/work/alpha-app", None, 1, NOW))
    cur.execute("INSERT INTO project VALUES (?,?,?,?,?)", (PROJECT_B, "C:/work/beta", None, 1, NOW - 100000))
    con.commit()
    con.close()


def insert_session(path: Path, *, sid: str, project: str = PROJECT_A, title: str = "A session",
                   agent: str = "build", created: int, updated: int, legacy: bool = False,
                   messages=(), parts=(), todos=(), tokens=(10, 20, 5, 3), cost=0.25):
    con = sqlite3.connect(path)
    cur = con.cursor()
    table = "session" if legacy else "session_v2"
    cur.execute(
        f"INSERT INTO {table} (id, project_id, title, agent, model, cost, tokens_input, tokens_output, "
        "tokens_reasoning, tokens_cache_read, time_created, time_updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, project, title, agent, json.dumps({"id": "test-model", "providerID": "opencode"}),
         cost, *tokens, created, updated),
    )
    for i, (mtype, ts, data) in enumerate(messages):
        if legacy:
            cur.execute("INSERT INTO message VALUES (?,?,?,?,?)",
                        (f"{sid}-m{i}", sid, ts, ts, json.dumps(data)))
        else:
            cur.execute("INSERT INTO session_message VALUES (?,?,?,?,?,?,?)",
                        (f"{sid}-m{i}", sid, mtype, i + 1, ts, ts, json.dumps(data)))
    for i, (mtype, ts, data) in enumerate(parts):
        mid = f"{sid}-m0"
        if legacy:
            cur.execute("INSERT INTO part VALUES (?,?,?,?,?,?)",
                        (f"{sid}-p{i}", sid, mid, ts, ts, json.dumps(data)))
        else:
            cur.execute("INSERT INTO session_part VALUES (?,?,?,?,?,?,?)",
                        (mid, sid, i, mtype, ts, ts, json.dumps(data)))
    for i, (content, status) in enumerate(todos):
        cur.execute("INSERT INTO todo VALUES (?,?,?,?,?,?,?)", (sid, content, status, "high", i, updated, updated))
    con.commit()
    con.close()


def user_msg(text: str):
    return {"text": text, "time": {"created": NOW}}


def streaming_assistant():
    return {"agent": "build", "time": {"created": NOW, "firstToken": NOW, "streamed": NOW}}


def tool_part(tool: str, status: str, inp: dict, title: str | None = None):
    state = {"status": status, "input": inp}
    if title:
        state["title"] = title
    return {"type": "tool", "name": tool, "state": state}


class OfficeDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "opencode.db"

    def test_working_session_with_running_shell_and_task(self):
        make_db(self.db)
        insert_session(
            self.db, sid="ses_work", created=NOW - 60000, updated=NOW - 2000,
            title="Build the report exporter",
            messages=[("user", NOW - 50000, user_msg("Please add CSV export to the reports page")),
                      ("assistant", NOW - 4000, streaming_assistant())],
            parts=[("tool", NOW - 1000, tool_part("shell", "running", {"command": "@'\nimport csv\nprint('x')"}))],
            todos=[("Add exporter", "in_progress"), ("Write tests", "pending")],
        )
        snap = get_office_snapshot(self.db, now_ms=NOW)
        self.assertEqual(snap["source"], "live")
        agent = snap["agents"][0]
        self.assertEqual(agent["status"], "working")
        self.assertEqual(agent["department"], "engineering")
        self.assertEqual(agent["task"], "Please add CSV export to the reports page")
        self.assertIn("import csv", agent["activity_detail"])
        self.assertEqual(agent["activity"], "Running a command")
        self.assertEqual(len(agent["todos"]), 2)
        self.assertEqual(agent["trail"][0]["status"], "running")
        self.assertEqual(snap["counts"]["working"], 1)
        self.assertEqual(snap["selected_project"], PROJECT_A)

    def test_streaming_assistant_is_thinking(self):
        make_db(self.db)
        insert_session(
            self.db, sid="ses_think", created=NOW - 30000, updated=NOW - 500,
            title="Research vector databases",
            messages=[("user", NOW - 20000, user_msg("Compare three vector databases")),
                      ("assistant", NOW - 500, streaming_assistant())],
            parts=[("reasoning", NOW - 500, {"type": "reasoning", "text": "Weighing recall against cost"})],
        )
        agent = get_office_snapshot(self.db, now_ms=NOW)["agents"][0]
        self.assertEqual(agent["status"], "thinking")
        self.assertEqual(agent["department"], "research")
        self.assertEqual(agent["activity"], "Thinking it through")

    def test_idle_event_and_stale_pending_tool_are_away(self):
        make_db(self.db)
        insert_session(
            self.db, sid="ses_away", created=NOW - 500000, updated=NOW - 30000,
            title="Old review",
            messages=[("user", NOW - 500000, user_msg("Review the auth change")),
                      ("idle", NOW - 30000, {"time": {"created": NOW - 30000}})],
            parts=[("tool", NOW - 35000, tool_part("read", "pending", {"filePath": "auth.py"}))],
        )
        agent = get_office_snapshot(self.db, now_ms=NOW)["agents"][0]
        self.assertEqual(agent["status"], "away")
        self.assertFalse(agent["is_live"])
        self.assertIn(agent["department"], {"engineering", "quality"})

    def test_stale_pending_tool_in_old_session_is_away(self):
        make_db(self.db)
        insert_session(
            self.db, sid="ses_stale", created=NOW - 5_000_000, updated=NOW - 4_000_000,
            title="Stuck tool",
            messages=[("user", NOW - 4_000_000, user_msg("Run the migration"))],
            parts=[("tool", NOW - 4_000_000, tool_part("shell", "pending", {"command": "alembic upgrade head"}))],
        )
        agent = get_office_snapshot(self.db, now_ms=NOW)["agents"][0]
        self.assertEqual(agent["status"], "away")

    def test_missing_user_text_falls_back_to_title_and_handles_bad_json(self):
        make_db(self.db)
        insert_session(self.db, sid="ses_empty", created=NOW - 900000, updated=NOW - 800000,
                       title="Untitled <script>alert(1)</script> task", messages=[], parts=[])
        agent = get_office_snapshot(self.db, now_ms=NOW)["agents"][0]
        self.assertEqual(agent["status"], "away")
        self.assertIn("<script>", agent["task"])
        self.assertEqual(agent["trail"], [])
        self.assertEqual(agent["name"].split()[0].isalpha(), True)

    def test_project_filter_and_counts(self):
        make_db(self.db)
        insert_session(self.db, sid="ses_a1", created=NOW - 60000, updated=NOW - 1000,
                       messages=[("user", NOW - 5000, user_msg("Fix the login bug"))])
        insert_session(self.db, sid="ses_a2", project=PROJECT_A, created=NOW - 600000, updated=NOW - 500000,
                       messages=[("user", NOW - 500000, user_msg("Write the README guide"))])
        insert_session(self.db, sid="ses_b1", project=PROJECT_B, created=NOW - 1000, updated=NOW - 500,
                       messages=[("user", NOW - 500, user_msg("Rebalance my portfolio"))])
        snap = get_office_snapshot(self.db, now_ms=NOW)
        self.assertEqual(snap["selected_project"], PROJECT_B)
        self.assertEqual([a["id"] for a in snap["agents"]], ["ses_b1"])
        self.assertEqual(snap["agents"][0]["department"], "trading")
        self.assertEqual({p["id"] for p in snap["projects"]}, {PROJECT_A, PROJECT_B})
        a_snap = get_office_snapshot(self.db, project_id=PROJECT_A, now_ms=NOW)
        self.assertEqual(a_snap["selected_project"], PROJECT_A)
        self.assertEqual({a["id"] for a in a_snap["agents"]}, {"ses_a1", "ses_a2"})
        all_snap = get_office_snapshot(self.db, project_id="all", now_ms=NOW)
        self.assertEqual(len(all_snap["agents"]), 3)
        self.assertEqual(all_snap["counts"]["sessions"], 3)

    def test_names_are_stable_across_refreshes(self):
        make_db(self.db)
        for i in range(4):
            insert_session(self.db, sid=f"ses_{i}", created=NOW - 5000, updated=NOW - 1000,
                           messages=[("user", NOW - 1000, user_msg(f"Implement feature {i}"))])
        first = [a["name"] for a in get_office_snapshot(self.db, now_ms=NOW)["agents"]]
        second = [a["name"] for a in get_office_snapshot(self.db, now_ms=NOW + 1000)["agents"]]
        self.assertEqual(first, second)

    def test_trail_is_newest_first_with_tool_summaries(self):
        make_db(self.db)
        insert_session(
            self.db, sid="ses_trail", created=NOW - 9000, updated=NOW - 1000,
            messages=[("user", NOW - 8000, user_msg("Fix the settings form"))],
            parts=[
                ("tool", NOW - 6000, tool_part("read", "completed", {"filePath": "C:/app/settings.tsx"})),
                ("tool", NOW - 5000, tool_part("edit", "completed", {"filePath": "C:/app/settings.tsx"})),
                ("reasoning", NOW - 4000, {"type": "reasoning", "text": "The form drops empty values"}),
                ("tool", NOW - 1000, tool_part("grep", "running", {"pattern": "defaultValue"})),
            ],
        )
        agent = get_office_snapshot(self.db, now_ms=NOW)["agents"][0]
        trail = agent["trail"]
        self.assertEqual(len(trail), 4)
        self.assertEqual(trail[0]["summary"], "defaultValue")
        self.assertEqual(trail[0]["tool"], "grep")
        self.assertEqual(trail[1]["kind"], "reasoning")
        self.assertIn("drops empty values", trail[1]["summary"])
        self.assertEqual(trail[2]["summary"], "C:/app/settings.tsx")

    def test_schema_error_on_missing_tables(self):
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE something (id TEXT)")
        con.commit()
        con.close()
        with self.assertRaises(SchemaError) as ctx:
            get_office_snapshot(self.db, now_ms=NOW)
        self.assertIn("session_v2", str(ctx.exception))
        health = check_schema(self.db)
        self.assertFalse(health["ok"])
        self.assertTrue(health["hint"])

    def test_legacy_tables_are_supported(self):
        make_db(self.db, legacy=True)
        insert_session(
            self.db, legacy=True, sid="ses_legacy", created=NOW - 60000, updated=NOW - 1000,
            title="Legacy session",
            messages=[("user", NOW - 50000, {"role": "user", "text": "Write tests for the parser"}),
                      ("assistant", NOW - 1000, {"role": "assistant", "time": {"created": NOW - 1000, "completed": NOW},
                                                 "finish": "tool-calls"})],
            parts=[("tool", NOW - 1000, tool_part("shell", "running", {"command": "pytest -q"}))],
        )
        snap = get_office_snapshot(self.db, now_ms=NOW)
        self.assertEqual(snap["schema"], "legacy")
        agent = snap["agents"][0]
        self.assertEqual(agent["status"], "working")
        self.assertEqual(agent["task"], "Write tests for the parser")
        self.assertEqual(agent["activity_detail"], "pytest -q")
        self.assertTrue(check_schema(self.db)["ok"])

    def test_infer_department_rules(self):
        self.assertEqual(infer_department("build", "Build an app", "Implement the settings page"), "engineering")
        self.assertEqual(infer_department("build", "Design", "Create a logo and brand palette"), "design")
        self.assertEqual(infer_department("reviewer", "x", "anything"), "quality")
        self.assertEqual(infer_department("build", "Stocks", "Rebalance portfolio and check earnings"), "trading")
        self.assertEqual(infer_department("build", "Docs", "Write the PDF report and slides"), "docs")
        self.assertEqual(infer_department("build", "Video", "Cut the YouTube video and captions"), "video")
        self.assertEqual(infer_department("build", "Plan", "Draft a roadmap and requirements"), "front-office")


if __name__ == "__main__":
    unittest.main()
