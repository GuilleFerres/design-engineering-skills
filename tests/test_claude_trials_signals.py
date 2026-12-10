"""Real-signal tests for the real runner (I11), against a synthetic agent.

The runner selects the agent with shutil.which("claude"); each test puts a
synthetic `claude` first in PATH. It prints a marker, forks a descendant that
ignores SIGINT/SIGTERM and sleeps. Claude is never executed.
"""
import json
import os
import re
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import claude_trials as t
import skills
import trial_storage

CASE = "UI-REVIEW-POS"
MARKER = '{"type":"system","subtype":"init","marker":"synthetic-agent"}'

AGENT = r'''#!{python}
import os, signal, sys, time
scratch = os.environ["DES_SIGNAL_SCRATCH"]

def publish(name, value):
    tmp = os.path.join(scratch, name + ".tmp")
    with open(tmp, "w") as f:
        f.write(str(value))
    os.rename(tmp, os.path.join(scratch, name))

if "--help" in sys.argv:
    if os.environ.get("DES_SIGNAL_HANG_HELP"):
        publish("help.pid", os.getpid())
        time.sleep(600)
    print("\n".join("  " + f + " <value>" for f in {flags}))
    sys.exit(0)
if "--version" in sys.argv:
    print("0.0.0-synthetic")
    sys.exit(0)
sys.stdin.buffer.read()
pid = os.fork()
if pid == 0:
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
sys.stdout.write({marker!r} + "\n")
sys.stdout.flush()
publish("ready", 1)
time.sleep(600)
'''

# Storage policy rejects /tmp roots; the wrapper only redirects the root.
# Disabling the handler is the negative control, never a runner option.
WRAPPER = r'''
import contextlib, sys
from pathlib import Path
sys.path.insert(0, {scripts!r})
import trial_resources, trial_storage
trial_storage.configured_root = lambda value=None: Path(value)
if not {handler!r}:
    trial_resources.sigterm_as_interrupt = contextlib.nullcontext
import claude_trials
sys.argv = ["claude_trials.py"] + {argv!r}
raise SystemExit(claude_trials.main())
'''


def exited(fd, timeout):
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return bool(poller.poll(timeout * 1000))


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Linux pidfd required")
class RunnerSignalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="des-signal-")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.scratch = base / "scratch"
        self.bin = base / "bin"
        self.work = base / "work"
        for path in (self.scratch, self.bin, self.work):
            path.mkdir(mode=0o700)
        self.store = base / "store"
        agent = self.bin / "claude"
        agent.write_text(AGENT.format(python=sys.executable, flags=repr(t.FLAGS + ("--max-turns",)),
                                      marker=MARKER))
        agent.chmod(0o700)
        self.pidfds = {}

    def tearDown(self):
        for fd in self.pidfds.values():
            if not exited(fd, 0):
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            os.close(fd)

    def wait_for(self, proc, name, timeout=120):
        end = time.monotonic() + timeout
        while not (self.scratch / name).exists():
            if proc.poll() is not None:
                out, err = proc.communicate()
                self.fail(f"runner exited early ({proc.returncode}): {out}\n{err}")
            self.assertLess(time.monotonic(), end, "synthetic agent never became ready")
            time.sleep(0.02)

    def pin(self, name):
        pid = int((self.scratch / name).read_text())
        self.pidfds[name] = os.pidfd_open(pid)

    def scenario(self, deliver, max_calls=None, handler=True, hang_help=False):
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDECODE", "CLAUDE_CONFIG_DIR", trial_storage.ENV)}
        env.update(PATH=str(self.bin) + os.pathsep + env.get("PATH", ""), TMPDIR=str(self.work),
                   DES_SIGNAL_SCRATCH=str(self.scratch))
        if hang_help:
            env["DES_SIGNAL_HANG_HELP"] = "1"
        argv = ["run", "--case", CASE, "--storage-dir", str(self.store), "--model", "synthetic",
                "--environment", "synthetic-signal-test", "--confirm-isolation", "--timeout", "300"]
        if max_calls is not None:
            argv += ["--max-tool-calls", str(max_calls)]
        code = WRAPPER.format(scripts=str(SCRIPTS), handler=handler, argv=argv)
        proc = subprocess.Popen([sys.executable, "-c", code], cwd=self.work, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            if hang_help:
                self.wait_for(proc, "help.pid")
                self.pin("help.pid")
            else:
                self.wait_for(proc, "ready")
                self.pin("child.pid")
                self.pin("descendant.pid")
            if deliver == "sigterm":
                os.kill(proc.pid, signal.SIGTERM)  # Like a service manager: runner only.
            else:
                os.killpg(proc.pid, signal.SIGINT)  # Like Ctrl+C: the runner's group.
            proc.wait(timeout=120)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        # Measure before cleanup; an orphan may still hold the runner's pipes.
        gone = {name: exited(fd, 5) for name, fd in self.pidfds.items()}
        self.tearDown()
        self.pidfds = {}
        out, err = proc.communicate(timeout=30)
        trial = Path(re.search(r"(?m)^Ensayo: (.+)$", out).group(1))
        stages = [doc["stage"] for doc in trial_storage.history(trial)[0]]
        evidence = trial / "evidence"
        execution = skills.read_json(evidence / "execution.json") if (evidence / "execution.json").exists() else None
        results = skills.read_json(evidence / "results.json") if (evidence / "results.json").exists() else None
        stdout = (evidence / "stdout.jsonl").read_text() if (evidence / "stdout.jsonl").exists() else ""
        return {"rc": proc.returncode, "out": out, "err": err, "gone": gone, "stages": stages,
                "execution": execution, "results": results, "stdout": stdout}

    def assert_orderly(self, r, reason, max_calls=None):
        context = json.dumps({k: r[k] for k in ("rc", "err", "gone", "stages")}, ensure_ascii=False)
        self.assertEqual(r["rc"], 1, context)
        self.assertIn("Estado de ejecución: blocked", r["out"], context)
        self.assertEqual(r["gone"], {"child.pid": True, "descendant.pid": True}, context)
        self.assertEqual(r["stages"], ["allocated", "prepared", "blocked"], context)
        self.assertEqual(r["execution"]["status"], "blocked")
        self.assertEqual(r["execution"]["reason"], reason)
        if max_calls is None:
            self.assertIsNone(r["execution"]["returncode"])  # Interrupted before any exit status.
        else:
            self.assertEqual(r["execution"]["resources"]["supervisor"]["stop_reason"], "interrupted")
        self.assertEqual(r["results"]["runs"][0]["status"], "blocked")
        self.assertEqual(r["stdout"], MARKER + "\n")  # Partial evidence preserved.

    def test_sigterm_without_max_calls(self):
        self.assert_orderly(self.scenario("sigterm"), "Interrumpido por el operador")

    def test_sigint_group_without_max_calls(self):
        self.assert_orderly(self.scenario("sigint"), "Interrumpido por el operador")

    def test_sigterm_with_max_calls(self):
        self.assert_orderly(self.scenario("sigterm", max_calls=5), "Supervisor: interrupted", 5)

    def test_sigint_group_with_max_calls(self):
        self.assert_orderly(self.scenario("sigint", max_calls=5), "Supervisor: interrupted", 5)

    def test_sigterm_during_preflight_checkpoints_incomplete(self):
        r = self.scenario("sigterm", hang_help=True)
        context = json.dumps({k: r[k] for k in ("rc", "err", "gone", "stages")}, ensure_ascii=False)
        # The interruption escapes execute(); main seals "incomplete" and re-raises.
        self.assertEqual(r["stages"], ["allocated", "prepared", "incomplete"], context)
        self.assertEqual(r["rc"], -signal.SIGINT, context)  # Unhandled KeyboardInterrupt.
        self.assertIn("KeyboardInterrupt", r["err"], context)
        self.assertEqual(r["gone"], {"help.pid": True}, context)
        self.assertIsNone(r["execution"])

    def assert_crash(self, r):
        context = json.dumps({k: r[k] for k in ("rc", "err", "gone", "stages")}, ensure_ascii=False)
        self.assertEqual(r["rc"], -signal.SIGTERM, context)
        self.assertEqual(r["stages"], ["allocated", "prepared"], context)
        self.assertIsNone(r["execution"])
        self.assertIsNone(r["results"])
        # Killed without cleanup: the agent tree is orphaned, not stopped.
        self.assertEqual(r["gone"], {"child.pid": False, "descendant.pid": False}, context)

    def test_negative_control_default_sigterm_without_max_calls(self):
        self.assert_crash(self.scenario("sigterm", handler=False))

    def test_negative_control_default_sigterm_with_max_calls(self):
        self.assert_crash(self.scenario("sigterm", max_calls=5, handler=False))

if __name__ == "__main__":
    unittest.main()
