import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from trial_bwrap_supervisor import ResourcePolicy, CaptureBudget


def event(*ids):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": key} for key in ids]}}).encode() + b"\n"


class CaptureBudgetTests(unittest.TestCase):
    def test_invalid_policy(self):
        for kwargs in ({"timeout_seconds": 0}, {"timeout_seconds": float("nan")},
                       {"timeout_seconds": True}, {"max_output_bytes": 0},
                       {"max_output_bytes": True}, {"max_calls": 0}, {"max_calls": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ResourcePolicy(**kwargs)

    def test_exact_limit_is_not_overflow(self):
        budget = CaptureBudget(ResourcePolicy(max_output_bytes=4))
        budget.feed("stdout", b"ab")
        budget.feed("stderr", b"cd")
        self.assertIsNone(budget.result()["reason"])
        budget.feed("stderr", b"e")
        self.assertEqual(budget.result()["reason"], "output_limit")
        self.assertEqual(budget.result()["overflow_stream"], "stderr")

    def test_combined_prefix_retained(self):
        budget = CaptureBudget(ResourcePolicy(max_output_bytes=4))
        budget.feed("stdout", b"abc")
        budget.feed("stderr", b"def")
        result = budget.result()
        self.assertEqual((result["stdout"], result["stderr"], result["retained_bytes"]),
                         (b"abc", b"d", 4))

    def test_sticky_reason_and_bounded_drain(self):
        budget = CaptureBudget(ResourcePolicy(max_output_bytes=3))
        budget.stop("timeout")
        budget.feed("stdout", b"abcdef")
        self.assertEqual(budget.result()["reason"], "timeout")
        self.assertEqual(budget.result()["stdout"], b"abc")

    def test_both_eof_required(self):
        budget = CaptureBudget(ResourcePolicy())
        budget.finish_stream("stdout")
        self.assertFalse(budget.result()["both_pipes_eof"])
        budget.finish_stream("stderr")
        self.assertTrue(budget.result()["both_pipes_eof"])

    def test_invalid_stream(self):
        budget = CaptureBudget(ResourcePolicy())
        with self.assertRaises(ValueError):
            budget.feed("unknown", b"x")
        with self.assertRaises(ValueError):
            budget.feed("stdout", b"")
        budget.finish_stream("stdout")
        with self.assertRaises(ValueError):
            budget.feed("stdout", b"x")

    def test_split_tool_event(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=1))
        data = event("one")
        budget.feed("stdout", data[:10])
        self.assertIsNone(budget.reason)
        budget.feed("stdout", data[10:])
        self.assertEqual(budget.reason, "tool_call_threshold")
        self.assertEqual(budget.result()["observed_unique_calls_until_stop"], 1)

    def test_parallel_calls_counted(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=2))
        budget.feed("stdout", event("a", "b", "c"))
        self.assertEqual(budget.result()["observed_unique_calls_until_stop"], 3)
        self.assertEqual(budget.reason, "tool_call_threshold")

    def test_stderr_not_parsed(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=1))
        budget.feed("stderr", event("one"))
        self.assertIsNone(budget.reason)
        self.assertEqual(budget.result()["observed_unique_calls_until_stop"], 0)

    def test_invalid_json_stops(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=2))
        budget.feed("stdout", b"invalid\n")
        self.assertEqual(budget.reason, "stream_invalid")

    def test_final_partial_line(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=1))
        budget.feed("stdout", event("one").rstrip(b"\n"))
        budget.finish_stream("stdout")
        self.assertEqual(budget.reason, "tool_call_threshold")

    def test_drained_calls_not_counted(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=1))
        budget.feed("stdout", event("one"))
        budget.feed("stdout", event("two"))
        self.assertEqual(budget.result()["observed_unique_calls_until_stop"], 1)
        self.assertFalse(budget.result()["count_complete"])

    def test_overflow_does_not_claim_complete_count(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=5, max_output_bytes=10))
        budget.feed("stdout", event("one"))
        budget.finish_stream("stdout")
        self.assertEqual(budget.reason, "output_limit")
        self.assertFalse(budget.result()["count_complete"])

    def test_success_not_enforcement(self):
        budget = CaptureBudget(ResourcePolicy(max_calls=5))
        budget.feed("stdout", event("one"))
        budget.finish_stream("stdout")
        budget.finish_stream("stderr")
        self.assertTrue(budget.result()["count_complete"])
        self.assertFalse(budget.result()["enforcement_verified"])
