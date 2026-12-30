import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from app import create_server


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "missing.db"
        self.server = create_server("127.0.0.1", 0, self.db, demo=False)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def get(self, path: str):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def test_index_serves_app_shell_with_headers(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn("no-store", headers.get("Cache-Control", ""))
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        text = body.decode("utf-8")
        self.assertIn('id="app"', text)
        self.assertIn('/static/app.js', text)

    def test_demo_api_returns_demo_snapshot(self):
        status, headers, body = self.get("/api/office?demo=1")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        data = json.loads(body)
        self.assertTrue(data["ok"])
        self.assertEqual(data["source"], "demo")
        self.assertEqual(len(data["departments"]), 8)
        self.assertGreaterEqual(data["counts"]["live"], 8)

    def test_missing_db_returns_503_json_with_hint(self):
        status, _, body = self.get("/api/office")
        self.assertEqual(status, 503)
        data = json.loads(body)
        self.assertFalse(data["ok"])
        self.assertIn("not found", data["error"].lower())
        self.assertTrue(data["hint"])
        self.assertTrue(data["demo_available"])

    def test_health_reports_missing_db(self):
        status, _, body = self.get("/api/health")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_config_js_reflects_demo_flag(self):
        status, headers, body = self.get("/static/config.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers.get("Content-Type", ""))
        self.assertIn("__OFFICE_DEMO__ = false", body.decode("utf-8"))

    def test_path_traversal_is_rejected(self):
        status, _, _ = self.get("/static/../app.py")
        self.assertEqual(status, 404)
        status, _, _ = self.get("/static/%2e%2e/app.py")
        self.assertEqual(status, 404)

    def test_unknown_api_route_is_404_json(self):
        status, _, body = self.get("/api/nope")
        self.assertEqual(status, 404)
        self.assertFalse(json.loads(body)["ok"])


if __name__ == "__main__":
    unittest.main()
