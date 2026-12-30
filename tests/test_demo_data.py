import unittest

from demo_data import build_demo_snapshot

NOW = 1_800_000_000_000


class DemoDataTests(unittest.TestCase):
    def test_demo_snapshot_shape_and_counts(self):
        snap = build_demo_snapshot(NOW)
        self.assertEqual(snap["source"], "demo")
        self.assertTrue(snap["demo"])
        self.assertIsNone(snap["db_path"])
        self.assertEqual(len(snap["departments"]), 8)
        departments = {a["department"] for a in snap["agents"]}
        self.assertEqual(departments, {d["id"] for d in snap["departments"]})
        self.assertGreaterEqual(len(snap["agents"]), 10)
        live = [a for a in snap["agents"] if a["is_live"]]
        self.assertGreaterEqual(len(live), 8)
        self.assertEqual(snap["counts"]["live"], len(live))
        self.assertEqual(snap["counts"]["sessions"], len(snap["agents"]))
        for status in ("working", "thinking", "waiting", "away"):
            self.assertEqual(snap["counts"][status], sum(a["status"] == status for a in snap["agents"]))
        for agent in snap["agents"]:
            self.assertLess(agent["created_at"], NOW)
            self.assertLessEqual(agent["updated_at"], NOW)
            self.assertEqual(agent["status"] == "away", not agent["is_live"])
            self.assertTrue(agent["trail"])
            self.assertTrue(agent["task"])

    def test_demo_is_deterministic_and_relative_to_now(self):
        first = build_demo_snapshot(NOW)
        second = build_demo_snapshot(NOW)
        self.assertEqual(first, second)
        later = build_demo_snapshot(NOW + 5000)
        self.assertEqual(first["agents"][0]["id"], later["agents"][0]["id"])
        self.assertEqual(later["agents"][0]["updated_at"] - first["agents"][0]["updated_at"], 5000)

    def test_demo_names_are_unique(self):
        names = [a["name"] for a in build_demo_snapshot(NOW)["agents"]]
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
