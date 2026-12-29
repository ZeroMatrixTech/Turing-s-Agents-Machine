# SPDX-License-Identifier: AGPL-3.0-only
"""Functional checks on fresh synthetic tapes. No model or device needed."""
import json
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from body.awake import LIMIT, Store, alarm, cold, prepare, segment
from body.operations import read
from body.simulation import call, reply


class BodyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "tape.db"
        prepare(self.path, nop=True, timed=True)

    def state(self):
        store = Store(self.path)
        with closing(store.db):
            return store.load("core")[1]

    def rows(self):
        with closing(Store(self.path).db) as db:
            return [json.loads(row[0]) for row in
                    db.execute("SELECT payload FROM steps ORDER BY k")]

    def run_step(self, *calls, text=""):
        segment(self.path, lambda _: reply(*calls, text=text), n=1)

    def test_empty_window_and_nonempty_tape(self):
        store = Store(self.path)
        with closing(store.db):
            frame = cold(store, store.load("core")[1])
            self.assertEqual(json.loads(frame[1]["content"])["body"]["loaded_entries"], [])
            self.assertIsNotNone(read(store, "R21"))
            self.assertIsNone(read(store, "R22"))

    def test_search_does_not_read_an_association(self):
        self.run_step(call("1", "memory", "search", query="变化 自己"))
        step = self.rows()[0]
        self.assertEqual(step["receipts"][0]["addresses"], [])
        self.assertIn({"address": "R18", "cue": "变化"}, step["incidental"])
        self.assertNotIn("变化的是环境", str(step))
        self.run_step(call("2", "memory", "read", address="R18"))
        self.assertIn("变化的是环境", self.rows()[1]["receipts"][0]["original"])

    def test_register_note_and_delivery_have_different_effects(self):
        self.run_step(text="明天早点看窗台。")
        self.run_step(call("1", "memory", "append", text="记在纸带上"))
        self.assertFalse(alarm(self.path, 86400))
        self.run_step(call("2", "mail", "send", text="模拟消息"))
        store = Store(self.path)
        with closing(store.db):
            self.assertEqual(read(store, "R22"), "记在纸带上")
            self.assertIsNone(read(store, "R23"))
            rows = store.db.execute("SELECT msg FROM mailbox")
            self.assertEqual([r[0] for r in rows], ["模拟消息"])

    def test_rest_skips_later_actions_and_only_wakes_once(self):
        self.run_step(call("1", "rest", "rest", after_seconds=7),
                      call("2", "mail", "send", text="跳过"))
        self.assertEqual(self.state()["status"], "rest")
        self.assertEqual(self.rows()[0]["receipts"][1]["status"], "skipped")
        self.assertFalse(alarm(self.path, 6))
        self.assertTrue(alarm(self.path, 7))
        self.assertFalse(alarm(self.path, 10))
        with closing(Store(self.path).db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM mailbox").fetchone()[0], 0)

    def test_invalid_alarm_does_not_sleep(self):
        self.run_step(*(call(str(i), "rest", "rest", after_seconds=bad)
                        for i, bad in enumerate([False, True, 0, -1, 86401, "1"])))
        self.assertEqual([r["status"] for r in self.rows()[0]["receipts"]], ["invalid"] * 6)
        self.assertEqual(self.state()["status"], "awake")

    def test_with_missing_reply_no_retry(self):
        segment(self.path, lambda _: None)
        segment(self.path, lambda _: self.fail("unexpected retry"))
        self.assertEqual(self.state()["status"], "unknown")
        self.assertEqual(self.rows(), [])

    def test_interruption_stops_at_pending(self):
        def interrupt(data):
            self.assertEqual(self.state()["status"], "pending")
            raise InterruptedError()
        with self.assertRaises(InterruptedError):
            segment(self.path, interrupt)
        segment(self.path, lambda _: self.fail("unexpected retry"))
        self.assertFalse(alarm(self.path, 1000))
        self.assertEqual(self.state()["status"], "pending")

    def test_same_id_cannot_append_twice(self):
        op = call("once", "memory", "append", text="一次")
        self.run_step(op)
        with self.assertRaises(ValueError):
            self.run_step(op)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.state()["status"], "pending")

    def test_tape_rejects_stale_writer(self):
        store = Store(self.path)
        with closing(store.db):
            generation, h = store.load("core")
            store.save("core", generation, h)
            with self.assertRaises(ValueError):
                store.save("core", generation, h)

    def test_oversized_group_is_not_truncated(self):
        self.run_step(text="字" * (LIMIT // 3 + 1))
        segment(self.path, lambda _: self.fail("oversized request"))
        self.assertEqual(self.state()["status"], "oversize")
        self.assertGreater(len(self.rows()[0]["register"].encode()), LIMIT)

    def test_zero_budget_never_calls_model(self):
        segment(self.path, lambda _: self.fail("over budget"), budget=0)
        self.assertEqual(self.state()["status"], "budget")

    def test_nop_keeps_awake(self):
        self.run_step(call("1", "body", "nop"))
        self.assertEqual(self.state()["status"], "awake")
        self.assertEqual(self.state()["k"], 1)
        self.assertFalse(alarm(self.path, 1))


if __name__ == "__main__":
    unittest.main()
