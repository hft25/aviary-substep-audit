import io
import itertools
import json
import unittest
from pathlib import Path

from audit import audit

EXAMPLES = Path(__file__).parent / "examples"


def replay(*rows, **overrides):
    header = dict(drones=2, pyb_hz=240, ctrl_hz=240, steps=len(rows))
    header.update(overrides)
    records = [header] + [dict(step=i, events=e) for i, e in enumerate(rows, 1)]
    return audit(map(json.dumps, records))


class AuditTests(unittest.TestCase):
    def test_all_orders_per_substep(self):
        for first, second in itertools.product(itertools.permutations(range(3)), repeat=2):
            row = [*first, "advance", *second, "advance"]
            self.assertEqual(replay(row, drones=3, ctrl_hz=120)["issues"], 0)

    def test_same_totals_different_boundaries(self):
        reports = []
        for path in ("valid.jsonl", "shifted.jsonl"):
            with (EXAMPLES / path).open(encoding="utf-8") as data:
                reports.append(audit(data))
        good, bad = reports
        self.assertEqual(good["issues"], 0)
        self.assertEqual(good["advances"], bad["advances"])
        self.assertEqual(good["updates"], bad["updates"])
        self.assertEqual(bad["issues"], 2)
        early, duplicate = bad["details"]
        self.assertEqual((early["code"], early["missing"]), ("early_advance", [1]))
        self.assertEqual((duplicate["code"], duplicate["drone"]), ("duplicate", 1))
        self.assertEqual((duplicate["step"], duplicate["substep"], duplicate["event"]), (1, 2, 5))

    def test_unknown_id_does_not_fill_slot(self):
        result = replay([0, -1, 2, "advance"])
        self.assertEqual([d["code"] for d in result["details"]],
                         ["unknown", "unknown", "early_advance"])

    def test_too_many_and_empty_advances(self):
        result = replay([0, 1, "advance", "advance"])
        self.assertEqual(result["issues"], 2)
        self.assertEqual(result["details"][0]["missing"], [0, 1])

    def test_unclosed_batch_does_not_leak_into_next_step(self):
        result = replay([0, 1], [0, 1, "advance"])
        self.assertEqual([d["code"] for d in result["details"]],
                         ["unclosed", "advance_count"])
        self.assertTrue(all(d["step"] == 1 for d in result["details"]))

    def test_no_events(self):
        self.assertEqual(replay([])["details"][0]["code"], "advance_count")

    def test_missing_last_step(self):
        self.assertEqual(replay([0, 1, "advance"], steps=2)["details"][0]["code"],
                         "step_count")

    def test_step_number(self):
        data = '{"drones":1,"ctrl_hz":1,"pyb_hz":1,"steps":1}\n{"step":2,"events":[]}'
        self.assertEqual(audit(io.StringIO(data))["details"][0]["code"], "step_order")

    def test_invalid_frequencies(self):
        for hz in (0, -1, True, 49, 48.0):
            with self.assertRaises(ValueError):
                replay([], ctrl_hz=hz)

    def test_corrupt_input(self):
        for text in ("", "{}", "null", "[]", "{"):
            with self.assertRaises(ValueError):
                audit(io.StringIO(text))
        for row in ([False], [1.0], ["1"], None):
            with self.assertRaisesRegex(ValueError, "line 2"):
                replay(row)

    def test_diagnostic_cap(self):
        result = replay([0] * 100 + [1, "advance"])
        self.assertEqual(result["issues"], 99)
        self.assertEqual(len(result["details"]), 20)
