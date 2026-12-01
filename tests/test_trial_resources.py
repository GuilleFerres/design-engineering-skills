import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_resources as r
import claude_trials as t
import skills


def call(*ids):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": key, "name": "Read"} for key in ids]}}).encode() + b"\n"


class ResourceTests(unittest.TestCase):
    def test_turn_status(self):
        for requested, reported, expected in ((12, 16, "exceeded"), (12, 12, "within_requested"),
                (12, 0, "within_requested"), (12, None, "unknown"), (12, True, "unknown"),
                (12, -1, "unknown"), (0, 0, "unknown"), (True, 1, "unknown"), (12, 1.5, "unknown")):
            with self.subTest(requested=requested, reported=reported):
                result = r.turn_status(requested, reported)
                self.assertEqual(result["status"], expected)
                self.assertFalse(result["enforcement_verified"])

    def test_strict_unverified_even_flag(self):
        for mode in ("environment", "flag"):
            self.assertIsNotNone(r.preflight_reason(True, "2.1.333", mode, None))
            self.assertIsNone(r.preflight_reason(False, "2.1.333", mode, None))

    def test_counter_split_and_parallel(self):
        c = r.Counter(2)
        data = call("a", "b", "c")
        c.feed(data[:10])
        self.assertEqual(len(c.ids), 0)
        c.feed(data[10:])
        self.assertEqual(len(c.ids), 3)
        self.assertEqual(c.reason, "tool_call_threshold")

    def test_duplicate_invalid(self):
        c = r.Counter(5)
        c.feed(call("a") + call("a"))
        self.assertEqual(len(c.ids), 1)
        self.assertEqual(c.reason, "stream_invalid")

    def test_bad_stream(self):
        for data in (b"bad\n", b'{"type":"unknown"}\n', b'{"type":"assistant","message":null}\n', call("")):
            c = r.Counter(5)
            c.feed(data)
            self.assertEqual(c.reason, "stream_invalid")

    def test_oversized_line(self):
        with patch.object(r, "MAX_LINE", 10):
            c = r.Counter(5)
            c.feed(b"x" * 11)
            self.assertEqual(c.reason, "stream_line_too_large")

    def test_final_line_without_newline(self):
        c = r.Counter(1)
        c.feed(call("a").rstrip(b"\n"))
        self.assertIsNone(c.reason)
        c.finish()
        self.assertEqual(c.reason, "tool_call_threshold")

    def test_strict_runner_preserves_blocked_evidence(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(prefix="des-trial-") as tmp:
            run = Path(tmp)
            (run / "atlas").mkdir()
            evidence = run / "evidence"
            evidence.mkdir()
            t.write_json(evidence / "before.json", {})
            meta = {"case_id": "TEST", "fixture_revision": "f", "skill_revision": "s"}
            args = SimpleNamespace(config_dir=None, max_turns=12, budget=1, timeout=1,
                                   model="model", environment="env", strict_turn_limit=True,
                                   max_tool_calls=None)
            case = {"id": "TEST", "prompt": "synthetic"}
            help_text = "\n".join("  " + f + " <value>" for f in t.FLAGS)
            with patch.dict(os.environ, {}, clear=True), patch.object(t.shutil, "which", return_value="/fake/claude"), \
                 patch.object(t, "config_directory", return_value=run / "config"), \
                 patch.object(t.subprocess, "check_output", side_effect=[help_text, "2.1.333"]), \
                 patch.object(t.subprocess, "run") as agent, patch.object(r, "supervise") as supervisor:
                self.assertEqual(t.execute(run, meta, case, args), "blocked")
                agent.assert_not_called()
                supervisor.assert_not_called()
            self.assertEqual((evidence / "stdout.jsonl").read_bytes(), b"")
            ex = skills.read_json(evidence / "execution.json")
            self.assertTrue(ex["resources"]["preflight_blocked"])
            self.assertEqual(ex["resources"]["turns"]["status"], "unknown")
            self.assertEqual(skills.read_json(evidence / "results.json")["runs"][0]["status"], "blocked")

    def test_runner_excess_not_hidden(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(prefix="des-trial-") as tmp:
            run = Path(tmp)
            (run / "atlas").mkdir()
            evidence = run / "evidence"
            evidence.mkdir()
            t.write_json(evidence / "before.json", {})
            meta = {"case_id": "TEST", "fixture_revision": "f", "skill_revision": "s"}
            args = SimpleNamespace(config_dir=None, max_turns=12, budget=1, timeout=1,
                                   model="model", environment="env", strict_turn_limit=False,
                                   max_tool_calls=None)
            case = {"id": "TEST", "prompt": "synthetic", "required_checks": [], "forbidden_actions": []}
            help_text = "\n".join("  " + f + " <value>" for f in t.FLAGS)
            def fake_run(*args, **kwargs):
                kwargs["stdout"].write(b'{"type":"result","subtype":"success","is_error":false,"num_turns":16}\n')
                return SimpleNamespace(returncode=0)
            with patch.dict(os.environ, {}, clear=True), patch.object(t.shutil, "which", return_value="/fake/claude"), \
                 patch.object(t, "config_directory", return_value=run / "config"), \
                 patch.object(t.subprocess, "check_output", side_effect=[help_text, "2.1.333"]), \
                 patch.object(t.subprocess, "run", side_effect=fake_run):
                self.assertEqual(t.execute(run, meta, case, args), "executed")
            ex = skills.read_json(evidence / "execution.json")
            self.assertEqual(ex["resources"]["turns"]["status"], "exceeded")
            self.assertFalse(ex["resources"]["eligible_for_resource_comparison"])
            self.assertFalse(ex["turn_limit_verified"])


@unittest.skipUnless(os.name == "posix", "Supervisor POSIX")
class SupervisorTests(unittest.TestCase):
    def run_child(self, code, limit=3, timeout=2):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (root / "out").open("wb") as out, (root / "err").open("wb") as err:
                rc, reason, info = r.supervise([sys.executable, "-c", code], root, os.environ.copy(),
                                               b"synthetic", out, err, timeout, limit)
            return rc, reason, info, (root / "out").read_bytes(), (root / "err").read_bytes()

    def test_success_and_stderr(self):
        data = call("a") + b'{"type":"result","subtype":"success"}\n'
        rc, reason, info, out, err = self.run_child(
            "import sys; sys.stderr.buffer.write(b'x'*200000); sys.stdout.buffer.write(" + repr(data) + ")")
        self.assertEqual(rc, 0)
        self.assertIsNone(reason)
        self.assertTrue(info["count_complete"])
        self.assertEqual(out, data)
        self.assertEqual(len(err), 200000)

    def test_threshold_preserves_raw(self):
        data = call("a", "b")
        rc, reason, info, out, _ = self.run_child(
            "import sys,time; sys.stdout.buffer.write(" + repr(data) + "); sys.stdout.flush(); time.sleep(20)", limit=1)
        self.assertEqual(reason, "tool_call_threshold")
        self.assertEqual(info["observed_unique_calls_until_stop"], 2)
        self.assertFalse(info["count_complete"])
        self.assertEqual(out, data)
        self.assertNotEqual(rc, 0)

    def test_timeout_without_output(self):
        rc, reason, info, out, _ = self.run_child("import time; time.sleep(20)", timeout=.2)
        self.assertEqual(reason, "timeout")
        self.assertEqual(out, b"")
        self.assertNotEqual(rc, 0)

    def test_timeout_after_stdout_closed(self):
        rc, reason, info, out, _ = self.run_child("import os,time; os.close(1); time.sleep(20)", timeout=.2)
        self.assertEqual(reason, "timeout")
        self.assertNotEqual(rc, 0)

    def test_invalid_partial_evidence(self):
        rc, reason, info, out, _ = self.run_child(
            "import sys,time; sys.stdout.write('bad\\n'); sys.stdout.flush(); time.sleep(20)")
        self.assertEqual(reason, "stream_invalid")
        self.assertEqual(out, b"bad\n")
        self.assertFalse(info["count_complete"])

    def test_timeout_partial_line(self):
        rc, reason, info, out, _ = self.run_child(
            "import sys,time; sys.stdout.write('{'); sys.stdout.flush(); time.sleep(20)", timeout=.5)
        self.assertEqual(reason, "timeout")
        self.assertEqual(out, b"{")
