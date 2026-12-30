#!/usr/bin/env python3
"""Agent Office: a local, read-only live view of OpenCode agents at work."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from demo_data import build_demo_snapshot
from office_data import SchemaError, check_schema, default_db_path, get_office_snapshot

ROOT = Path(__file__).resolve().parent
STATIC = (ROOT / "static").resolve()
MAX_BODY = 2 * 1024 * 1024  # snapshot JSON is well under this; guards runaway output
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


class OfficeHandler(BaseHTTPRequestHandler):
    server_version = "AgentOffice/1.0"

    def log_message(self, fmt, *args):  # quiet console; the server prints its own banner
        pass

    def _send(self, status: int, body: bytes, content_type: str, cache: str = "no-store", extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _not_found(self, message: str = "Not found"):
        self._json(404, {"ok": False, "error": message})

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        if path in ("/", "/index.html"):
            return self._serve_static("index.html")
        if path == "/api/office":
            return self._api_office(query)
        if path == "/api/health":
            return self._api_health(query)
        if path == "/favicon.ico":
            return self._serve_static("favicon.svg")
        if path == "/static/config.js":
            demo = "true" if getattr(self.server, "demo", False) else "false"
            body = f"window.__OFFICE_DEMO__ = {demo};\n".encode("utf-8")
            return self._send(200, body, "text/javascript; charset=utf-8")
        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/"):])
        if path.startswith("/api/"):
            return self._not_found("Unknown API route")
        return self._not_found()

    def _serve_static(self, relative: str):
        if not relative or "\x00" in relative:
            return self._not_found()
        candidate = (STATIC / relative).resolve()
        try:
            candidate.relative_to(STATIC)
        except ValueError:
            return self._not_found()
        if not candidate.is_file():
            return self._not_found()
        ctype = CONTENT_TYPES.get(candidate.suffix.lower(), "application/octet-stream")
        self._send(200, candidate.read_bytes(), ctype)

    def _api_office(self, query: dict):
        wants_demo = query.get("demo", ["0"])[0] in ("1", "true", "yes")
        use_demo = wants_demo or getattr(self.server, "demo", False)
        now = int(time.time() * 1000)
        if use_demo:
            return self._json(200, build_demo_snapshot(now))
        project = query.get("project", [None])[0] or None
        try:
            snapshot = get_office_snapshot(getattr(self.server, "db_path", None), project_id=project, now_ms=now)
        except SchemaError as exc:
            print(f"[agent-office] Could not build snapshot: {exc} {exc.detail or ''}", file=sys.stderr)
            return self._json(503, {
                "ok": False,
                "error": str(exc),
                "detail": exc.detail,
                "hint": "Open the demo floor at /?demo=1, run python app.py --health, then see README → "
                        "If OpenCode updates break the view.",
                "demo_available": True,
            })
        return self._json(200, snapshot)

    def _api_health(self, query: dict):
        if getattr(self.server, "demo", False) or query.get("demo", ["0"])[0] in ("1", "true"):
            return self._json(200, {"ok": True, "schema": "demo", "db": None, "error": None, "detail": None,
                                    "hint": None})
        return self._json(200, check_schema(getattr(self.server, "db_path", None)))


def create_server(host: str = "127.0.0.1", port: int = 8765, db_path: Path | str | None = None,
                  demo: bool = False) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), OfficeHandler)
    server.daemon_threads = True
    server.db_path = Path(db_path) if db_path else default_db_path()
    server.demo = demo
    return server


def main(argv: list[str] | None = None) -> int:
    # Windows consoles may use cp1252; never let a non-ASCII banner character crash startup.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Agent Office — see your OpenCode agents at work.")
    parser.add_argument("--port", type=int, default=8765, help="Port on 127.0.0.1 (default: 8765)")
    parser.add_argument("--db", help="Path to OpenCode's opencode.db (default: ~/.local/share/opencode/opencode.db)")
    parser.add_argument("--demo", action="store_true", help="Start on the built-in demo floor")
    parser.add_argument("--no-open", action="store_true", help="Do not open the browser automatically")
    parser.add_argument("--health", action="store_true", help="Print database schema health as JSON and exit")
    args = parser.parse_args(argv)

    db_path = Path(args.db).expanduser() if args.db else default_db_path()
    if args.health:
        health = check_schema(db_path)
        print(json.dumps(health, indent=2, ensure_ascii=False))
        return 0 if health["ok"] else 1

    try:
        server = create_server("127.0.0.1", args.port, db_path, demo=args.demo)
    except OSError as exc:
        print(f"Could not listen on 127.0.0.1:{args.port} ({exc}). Try another port: python app.py --port {args.port + 1}")
        return 1

    url = f"http://127.0.0.1:{server.server_address[1]}"
    source = "demo floor" if args.demo else f"live read-only · {db_path}"
    print(f"Agent Office  →  {url}")
    print(f"Source        →  {source}")
    print("Press Ctrl+C to stop.")
    if not args.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nClosed Agent Office.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
