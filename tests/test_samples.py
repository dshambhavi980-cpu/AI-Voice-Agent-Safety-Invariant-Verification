"""Synthetic samples must remain valid, diverse and reproducible."""

from copy import deepcopy
import unittest

from signaldesk.engine import audit_batch, audit_call
from signaldesk.samples import demo_calls, generated_calls


class SampleContractTests(unittest.TestCase):
    def test_demo_has_twelve_unique_valid_calls_and_all_statuses(self):
        calls = demo_calls()
        self.assertEqual(len(calls), 12)
        self.assertEqual(len({c["call_id"] for c in calls}), len(calls))
        self.assertEqual({r["status"] for r in audit_batch(calls)}, {"pass", "review", "violation"})

    def test_demo_returns_fresh_data(self):
        first = demo_calls()
        pristine = deepcopy(first)
        first[0]["events"][0]["at_ms"] = -1
        self.assertEqual(demo_calls(), pristine)

    def test_samples_do_not_contain_ground_truth_labels(self):
        for call in demo_calls() + list(generated_calls(30, seed=83)):
            self.assertNotIn("expected", call)
            self.assertNotIn("expected_status", call)
            self.assertNotIn("status", call)
            self.assertNotIn("findings", call)

    def test_generated_stream_has_exact_count_and_unique_ids(self):
        calls = list(generated_calls(1000, seed=42))
        self.assertEqual(len(calls), 1000)
        self.assertEqual(len({c["call_id"] for c in calls}), 1000)
        for call in calls:
            with self.subTest(call_id=call["call_id"]):
                audit_call(call)

    def test_seed_is_reproducible_and_varies_data(self):
        first = list(generated_calls(40, seed=31))
        self.assertEqual(first, list(generated_calls(40, seed=31)))
        self.assertNotEqual(first, list(generated_calls(40, seed=32)))
        self.assertGreater(len({str(c["events"]) for c in first}), 5)

    def test_zero_generated_calls(self):
        self.assertEqual(list(generated_calls(0)), [])


if __name__ == "__main__":
    unittest.main()
