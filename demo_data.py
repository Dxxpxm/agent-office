#!/usr/bin/env python3
"""Deterministic sample roster for the Agent Office demo floor."""

from __future__ import annotations

from typing import Any

from office_data import DEPARTMENTS

_ROLE = {d["id"]: d["role"] for d in DEPARTMENTS}
_STATUS_LABEL = {"working": "Working", "thinking": "Thinking", "waiting": "Standing by", "away": "Away"}


def _trail(items: list[tuple[str, str | None, str, str, int]]) -> list[dict[str, Any]]:
    return [
        {"kind": kind, "tool": tool, "summary": summary, "status": status, "at": at}
        for kind, tool, summary, status, at in items
    ]


def _agent(
    *, sid: str, name: str, department: str, title: str, task: str, status: str,
    activity: str, detail: str, updated_ago_s: int, started_ago_m: int, model: str,
    agent_mode: str, trail: list[tuple[str, str | None, str, str, int]],
    todos: list[tuple[str, str]] | None = None, now: int,
) -> dict[str, Any]:
    updated_at = now - updated_ago_s * 1000
    created_at = now - started_ago_m * 60 * 1000
    return {
        "id": sid,
        "name": name,
        "role": _ROLE[department],
        "department": department,
        "title": title,
        "task": task,
        "status": status,
        "status_label": _STATUS_LABEL[status],
        "is_live": status != "away",
        "activity": activity,
        "activity_detail": detail,
        "agent_mode": agent_mode,
        "model": model,
        "project_id": "demo",
        "project_name": "Demo floor",
        "worktree": "Built-in sample office",
        "created_at": created_at,
        "updated_at": updated_at,
        "duration_ms": max(0, updated_at - created_at),
        "tokens": {"input": 18240, "output": 3120, "reasoning": 940, "cache_read": 51200},
        "cost": 0.0,
        "trail": _trail(trail),
        "todos": [{"content": content, "status": todo_status} for content, todo_status in (todos or [])],
    }


def build_demo_snapshot(now_ms: int) -> dict[str, Any]:
    now = int(now_ms)
    agents = [
        _agent(
            sid="demo-maya", name="Maya", department="engineering",
            title="CSV export for reports",
            task="Add CSV export to the reports page, with a sensible filename and a test.",
            status="working", activity="Running a command", detail="pytest tests/test_reports.py -q",
            updated_ago_s=2, started_ago_m=14, model="opencode/gpt-5.4", agent_mode="build", now=now,
            trail=[
                ("tool", "shell", "pytest tests/test_reports.py -q", "running", now - 2000),
                ("tool", "edit", "src/reports/export.ts", "completed", now - 9000),
                ("tool", "read", "src/reports/ReportTable.tsx", "completed", now - 24000),
                ("reasoning", None, "Keep the CSV columns aligned with the visible table", "completed", now - 31000),
            ],
            todos=[("Add the CSV formatter", "completed"), ("Add the export button", "completed"),
                   ("Cover escaping and filenames with tests", "in_progress")],
        ),
        _agent(
            sid="demo-theo", name="Theo", department="engineering",
            title="Saved filters on the settings API",
            task="Move saved filters from localStorage to the new settings API.",
            status="thinking", activity="Thinking it through",
            detail="Weighing a migration path for filters people already saved",
            updated_ago_s=5, started_ago_m=8, model="opencode/gpt-5.4", agent_mode="build", now=now,
            trail=[
                ("reasoning", None, "Existing filters need a one-time import on first load", "completed", now - 5000),
                ("tool", "read", "src/settings/client.ts", "completed", now - 19000),
                ("tool", "grep", "readSavedFilters", "completed", now - 27000),
            ],
        ),
        _agent(
            sid="demo-priya", name="Priya", department="front-office",
            title="Q1 rollout plan",
            task="Draft the Q1 rollout plan and flag the risks that need a decision this week.",
            status="thinking", activity="Thinking it through",
            detail="Mapping launch dependencies and owners",
            updated_ago_s=8, started_ago_m=11, model="opencode/claude-sonnet-4-5", agent_mode="plan", now=now,
            trail=[
                ("reasoning", None, "Two launches share the same billing migration window", "completed", now - 8000),
                ("tool", "read", "docs/product/q1-goals.md", "completed", now - 33000),
                ("tool", "glob", "docs/plans/*.md", "completed", now - 47000),
            ],
            todos=[("Collect candidate launches", "completed"), ("Identify cross-team dependencies", "in_progress"),
                   ("Draft risks and decisions", "pending")],
        ),
        _agent(
            sid="demo-ines", name="Ines", department="research",
            title="Vector database shortlist",
            task="Compare three vector database options for the knowledge base and recommend one.",
            status="working", activity="Fetching a page", detail="https://example.com/pricing",
            updated_ago_s=4, started_ago_m=22, model="opencode/gemini-3-pro", agent_mode="explore", now=now,
            trail=[
                ("tool", "webfetch", "https://example.com/pricing", "running", now - 4000),
                ("tool", "websearch", "managed vector database pricing comparison", "completed", now - 15000),
                ("reasoning", None, "Filter by region and hybrid-search support first", "completed", now - 28000),
            ],
        ),
        _agent(
            sid="demo-cleo", name="Cleo", department="design",
            title="One-checklist onboarding",
            task="Redesign onboarding around a single checklist and prepare the empty and completed states.",
            status="working", activity="Writing a file", detail="design/onboarding-checklist.svg",
            updated_ago_s=3, started_ago_m=17, model="opencode/gpt-5.4", agent_mode="build", now=now,
            trail=[
                ("tool", "write", "design/onboarding-checklist.svg", "running", now - 3000),
                ("tool", "read", "design/tokens.json", "completed", now - 21000),
                ("reasoning", None, "Show progress as three small steps, not a percentage", "completed", now - 36000),
            ],
        ),
        _agent(
            sid="demo-omar", name="Omar", department="quality",
            title="Auth change review",
            task="Review the auth change for permission gaps and missing tests before it merges.",
            status="working", activity="Searching the code", detail="requireRole(",
            updated_ago_s=6, started_ago_m=9, model="opencode/claude-sonnet-4-5", agent_mode="review", now=now,
            trail=[
                ("tool", "grep", "requireRole(", "running", now - 6000),
                ("tool", "read", "src/auth/permissions.ts", "completed", now - 17000),
                ("tool", "shell", "git diff main...auth-hardening", "completed", now - 42000),
            ],
            todos=[("Read the diff and permission matrix", "completed"),
                   ("Check every route for a role guard", "in_progress"), ("Note missing tests", "pending")],
        ),
        _agent(
            sid="demo-felix", name="Felix", department="docs",
            title="API migration guide",
            task="Write the API migration guide for the v2 endpoints, with before/after examples.",
            status="working", activity="Writing a file", detail="docs/api-migration.md",
            updated_ago_s=7, started_ago_m=19, model="opencode/gpt-5.4", agent_mode="build", now=now,
            trail=[
                ("tool", "write", "docs/api-migration.md", "running", now - 7000),
                ("tool", "read", "openapi.yaml", "completed", now - 30000),
                ("tool", "grep", "/v1/", "completed", now - 55000),
            ],
        ),
        _agent(
            sid="demo-zara", name="Zara", department="trading",
            title="Portfolio drift check",
            task="Check portfolio drift against target weights before the market opens.",
            status="waiting", activity="Standing by",
            detail="Waiting for yesterday's closing prices to arrive",
            updated_ago_s=290, started_ago_m=6, model="opencode/gemini-3-pro", agent_mode="build", now=now,
            trail=[
                ("tool", "shell", "python scripts/fetch_prices.py --watchlist", "completed", now - 290_000),
                ("tool", "write", "trader/prices.json", "completed", now - 305_000),
            ],
            todos=[("Fetch closing prices", "in_progress"), ("Compare weights with targets", "pending"),
                   ("Flag positions past the 5 point band", "pending")],
        ),
        _agent(
            sid="demo-kenji", name="Kenji", department="video",
            title="Launch video, 90 second cut",
            task="Cut the launch video down to 90 seconds and keep the strongest demo moment.",
            status="working", activity="Running a command",
            detail="ffmpeg -i rough-cut.mp4 -filter_complex ...",
            updated_ago_s=9, started_ago_m=26, model="opencode/gpt-5.4", agent_mode="build", now=now,
            trail=[
                ("tool", "shell", "ffmpeg -i rough-cut.mp4 -filter_complex ...", "running", now - 9000),
                ("tool", "read", "video/transcript.json", "completed", now - 38000),
                ("reasoning", None, "The pricing beat can go; the live demo has to stay", "completed", now - 64000),
            ],
        ),
        _agent(
            sid="demo-ada", name="Ada", department="quality",
            title="Billing webhook retries",
            task="Verify the billing webhook retries three times and then lands in the dead-letter queue.",
            status="away", activity="Away from desk", detail="",
            updated_ago_s=42 * 60, started_ago_m=71, model="opencode/gpt-5.4", agent_mode="build", now=now,
            trail=[
                ("tool", "shell", "pytest tests/test_webhooks.py -q", "completed", now - 42 * 60_000),
                ("tool", "read", "src/billing/webhooks.ts", "completed", now - 47 * 60_000),
            ],
            todos=[("Reproduce a failed delivery", "completed"), ("Add the dead-letter test", "in_progress")],
        ),
    ]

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
        "source": "demo",
        "demo": True,
        "schema": "demo",
        "db_path": None,
        "generated_at": now,
        "selected_project": "demo",
        "projects": [{
            "id": "demo", "name": "Demo floor", "worktree": "Built-in sample office",
            "session_count": len(agents), "last_active": max(a["updated_at"] for a in agents),
        }],
        "departments": DEPARTMENTS,
        "counts": counts,
        "agents": agents,
    }
