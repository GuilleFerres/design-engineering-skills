import json
import os
import select
import signal
import subprocess
import sys
import time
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


def preflight(help_text):
    base = {"returncode": 0, "timed_out": False, "output_truncated": False, "profile": "agent:preflight",
            "digest": "a" * 64, "profile_digest": "c" * 64, "executable_sha256": "b" * 64, "limits_enforced": [],
            "limits_not_enforced": ["processes"]}
    return {"help": dict(base, stdout=help_text, stderr=""), "version": dict(base, stdout="2.1.333\n", stderr="")}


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
                 patch.object(t, "agent_version", return_value="2.1.333"), \
                 patch.object(t, "boundary_preflight", return_value=preflight(help_text)), \
                 patch.object(r, "run_group") as agent, patch.object(r, "supervise") as supervisor:
                self.assertEqual(t.execute(run, meta, case, args), "blocked")
                agent.assert_not_called()
                supervisor.assert_not_called()
            self.assertEqual((evidence / "stdout.jsonl").read_bytes(), b"")
            ex = skills.read_json(evidence / "execution.json")
            self.assertTrue(ex["resources"]["preflight_blocked"])
            self.assertEqual(ex["resources"]["turns"]["status"], "unknown")
            self.assertEqual(skills.read_json(evidence / "results.json")["runs"][0]["status"], "blocked")

    def test_runner_never_launches_tasks(self):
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
            with patch.dict(os.environ, {}, clear=True), patch.object(t.shutil, "which", return_value="/fake/claude"), \
                 patch.object(t, "preflight_gate", return_value=[]), patch.object(t, "agent_version", return_value="2.1.333"), \
                 patch.object(t, "boundary_preflight", return_value=preflight(help_text)), \
                 patch.object(r, "run_group") as agent, patch.object(r, "supervise") as supervisor:
                # D7: tasks are never launched, so there is no excess to hide; the run stays blocked.
                self.assertEqual(t.execute(run, meta, case, args), "blocked")
                agent.assert_not_called()
                supervisor.assert_not_called()
            ex = skills.read_json(evidence / "execution.json")
            self.assertEqual(ex["reason"], t.TASKS_DISABLED)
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


# Synthetic agent: marker on stdout, a descendant that ignores SIGINT/SIGTERM.
TREE = r'''
import os, signal, sys, time
scratch = sys.argv[1]
def publish(name, value):
    with open(os.path.join(scratch, name + ".tmp"), "w") as f:
        f.write(str(value))
    os.rename(os.path.join(scratch, name + ".tmp"), os.path.join(scratch, name))
if os.fork() == 0:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    publish("descendant.pid", os.getpid())
    time.sleep(600)
    os._exit(0)
while not os.path.exists(os.path.join(scratch, "descendant.pid")):
    time.sleep(0.01)
publish("child.pid", os.getpid())
sys.stdout.write('{"type":"system","subtype":"init"}\n')
sys.stdout.flush()
publish("ready", 1)
time.sleep(600)
'''

# Runs one shared helper in a process that receives the real signal.
HARNESS = r'''
import contextlib, json, os, sys
sys.path.insert(0, {scripts!r})
import trial_resources as r
scratch, helper, handler = {scratch!r}, {helper!r}, {handler!r}
argv = [sys.executable, "-c", {tree!r}, scratch]
guard = r.sigterm_as_interrupt() if handler else contextlib.nullcontext()
with guard, open(os.path.join(scratch, "out"), "wb") as out, open(os.path.join(scratch, "err"), "wb") as err:
    if helper == "supervise":
        rc, reason, info = r.supervise(argv, scratch, dict(os.environ), b"p", out, err, 300, 5)
        print(json.dumps({{"rc": rc, "reason": reason, "eof": info["stdout_eof_observed"]}}))
    else:
        try:
            r.run_group(argv, scratch, dict(os.environ), b"p", out, err, 300)
        except KeyboardInterrupt:
            print(json.dumps({{"reason": "interrupted"}}))
'''


def exited(fd, timeout):
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return bool(poller.poll(timeout * 1000))


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Linux pidfd required")
class SharedSignalTests(unittest.TestCase):
    """Real SIGTERM/SIGINT against the shared helpers (I11, shared code)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="des-signal-")
        self.addCleanup(self.tmp.cleanup)
        self.scratch = Path(self.tmp.name)
        self.pidfds = []
        self.addCleanup(self.reap)

    def reap(self):
        for fd in self.pidfds:
            if not exited(fd, 0):
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            os.close(fd)
        self.pidfds = []

    def deliver(self, helper, how, handler=True):
        code = HARNESS.format(scripts=str(Path(r.__file__).parent), scratch=str(self.scratch),
                              helper=helper, handler=handler, tree=TREE)
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            end = time.monotonic() + 30
            while not (self.scratch / "ready").exists():
                self.assertIsNone(proc.poll(), proc.stderr.read() if proc.poll() is not None else "")
                self.assertLess(time.monotonic(), end, "synthetic tree never became ready")
                time.sleep(0.02)
            for name in ("child.pid", "descendant.pid"):
                self.pidfds.append(os.pidfd_open(int((self.scratch / name).read_text())))
            if how == "sigterm":
                os.kill(proc.pid, signal.SIGTERM)
            else:
                os.killpg(proc.pid, signal.SIGINT)
            proc.wait(timeout=30)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        gone = [exited(fd, 5) for fd in self.pidfds]
        self.reap()
        out, err = proc.communicate(timeout=30)
        return proc.returncode, out, err, gone

    def test_interruption_right_after_spawn_kills_the_group(self):
        # Verifier finding (I11): an interruption delivered after Popen has
        # spawned the child but before run_group's cleanup was armed left the
        # whole tree orphaned. Simulate it at the latest point inside Popen.
        scratch, pidfds = self.scratch, self.pidfds
        real = r.subprocess.Popen

        class LateInterrupt(real):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                end = time.monotonic() + 30
                while not (scratch / "ready").exists() and time.monotonic() < end:
                    time.sleep(0.02)
                for name in ("child.pid", "descendant.pid"):
                    pidfds.append(os.pidfd_open(int((scratch / name).read_text())))
                raise KeyboardInterrupt

        argv = [sys.executable, "-c", TREE, str(scratch)]
        with patch.object(r.subprocess, "Popen", LateInterrupt), \
                open(scratch / "out", "wb") as out, open(scratch / "err", "wb") as err:
            with self.assertRaises(KeyboardInterrupt):
                r.run_group(argv, str(scratch), dict(os.environ), b"p", out, err, 300)
        self.assertEqual([exited(fd, 5) for fd in self.pidfds], [True, True])

    def assert_group_killed(self, helper, how):
        rc, out, err, gone = self.deliver(helper, how)
        self.assertEqual((rc, err), (0, ""), out)
        self.assertEqual(json.loads(out)["reason"], "interrupted")
        self.assertEqual(gone, [True, True])
        self.assertEqual((self.scratch / "out").read_bytes(), b'{"type":"system","subtype":"init"}\n')

    def test_supervise_sigterm_kills_group(self):
        self.assert_group_killed("supervise", "sigterm")

    def test_supervise_sigint_group_kills_group(self):
        self.assert_group_killed("supervise", "sigint")

    def test_run_group_sigterm_kills_group(self):
        self.assert_group_killed("run_group", "sigterm")

    def test_run_group_sigint_group_kills_group(self):
        self.assert_group_killed("run_group", "sigint")

    def test_negative_control_supervise_default_sigterm(self):
        rc, out, err, gone = self.deliver("supervise", "sigterm", handler=False)
        self.assertEqual((rc, out), (-signal.SIGTERM, ""))
        self.assertEqual(gone, [False, False])  # Orphaned tree, no cleanup ran.

    def test_handler_restores_previous(self):
        before = signal.getsignal(signal.SIGTERM)
        with r.sigterm_as_interrupt():
            self.assertIsNot(signal.getsignal(signal.SIGTERM), before)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)

    def test_run_group_timeout_kills_descendant(self):
        with (self.scratch / "out").open("wb") as out, (self.scratch / "err").open("wb") as err:
            with self.assertRaises(subprocess.TimeoutExpired):
                r.run_group([sys.executable, "-c", TREE, str(self.scratch)], self.scratch,
                            dict(os.environ), b"p", out, err, 3)
        try:
            fd = os.pidfd_open(int((self.scratch / "descendant.pid").read_text()))
        except ProcessLookupError:
            return  # Already killed and reaped by the group kill.
        self.pidfds.append(fd)
        self.assertTrue(exited(fd, 5))

