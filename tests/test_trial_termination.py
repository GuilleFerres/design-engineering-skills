"""B01.5.5 T11: termination of the dedicated preflight, with synthetic agents only.

Claude is never run. The driver is the real `claude_preflight.run` with the capability gate and the manifest
patched (as in test_claude_preflight) and a short timeout. Each test states what it DEMONSTRATES; guarantees that
hold only because of `--die-with-parent` and `killpg`, and what a cgroup would add, are listed in
RUNNER-BOUNDARY.md 5.13. Tests that characterize a gap assert the gap, so a change in behavior is noticed.

Not safe in parallel (inter-process delivery lock) and each test needs a free `/agent/claude` process tag."""
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
TAG = b"/agent/claude"

DRIVER = textwrap.dedent('''
    import hashlib, json, sys, unittest.mock as mock
    from pathlib import Path
    sys.path.insert(0, sys.argv[1] + "/scripts")
    import claude_preflight as pre, claude_trials as trials, trial_bwrap_agent_delivery as delivery
    import trial_bwrap_launcher as launcher
    exe, out, timeout = Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])
    data = exe.read_bytes()
    manifest = {"schema_version": 1, "agents": {"9.9.9": {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "dependencies": {}}}}
    real_delivered, real_agent = delivery.delivered, launcher.agent
    with mock.patch.object(trials.agent_delivery, "load_manifest", return_value=manifest), \\
            mock.patch.object(trials.agent_delivery, "delivered", lambda p, v, **k: real_delivered(p, v, manifest=manifest)), \\
            mock.patch.object(pre.trial_capabilities, "gate", return_value=[]), \\
            mock.patch.object(launcher, "agent", lambda **k: real_agent(limits=launcher.AgentLimits(timeout_s=timeout), **k)):
        code, report = pre.run(exe, out)
    print(json.dumps({"code": code, "status": report["status"], "timed_out": [report.get("boundary", {}).get(n, {}).get("timed_out") for n in ("help", "version")],
                      "evidence": report.get("evidence_file")}), flush=True)
''')

HANG = "#!/usr/bin/python3\nimport time\ntime.sleep(600)\n"
# Detaches a grandchild into its own session that ignores the usual signals, then hangs itself.
ESCAPE = textwrap.dedent('''\
    #!/usr/bin/python3
    import os, signal, time
    if os.fork() == 0:
        os.setsid()
        if os.fork() == 0:
            for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
                signal.signal(s, signal.SIG_IGN)
            time.sleep(600)
        os._exit(0)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    time.sleep(600)
''')
# Leaves a detached background process and exits successfully on its own.
DAEMON = textwrap.dedent('''\
    #!/usr/bin/python3
    import os, sys, time
    if os.fork() == 0:
        os.setsid()
        time.sleep(600)
    print("9.9.9" if "--version" in sys.argv else "ok")
''')


def tagged():
    """Processes whose command line carries the agent path (the sandboxed agent and its descendants)."""
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if TAG in (entry / "cmdline").read_bytes():
                    found.append(int(entry.name))
            except OSError:
                pass
    return found


def scratch_dirs():
    return {p.name for p in Path(tempfile.gettempdir()).glob("des-preflight-*")}


class TerminationTests(unittest.TestCase):
    def setUp(self):
        if tagged():
            self.skipTest("another sandboxed agent is running")
        self.tmp = Path(tempfile.mkdtemp(prefix="des-term-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.before = scratch_dirs()
        self.addCleanup(self.remove_new_scratch)
        self.exe = self.tmp / "versions" / "9.9.9"
        self.exe.parent.mkdir()
        self.out = self.tmp / "evidence"
        self.children = []
        self.addCleanup(self.reap)

    def remove_new_scratch(self):
        for name in scratch_dirs() - self.before:
            __import__("shutil").rmtree(Path(tempfile.gettempdir()) / name, ignore_errors=True)

    def reap(self):
        for process in self.children:
            if process.poll() is None:
                process.kill()
                process.wait()
        for pid in tagged():  # never leave a sandbox behind even if a test failed
            os.kill(pid, signal.SIGKILL)

    def start(self, source, timeout=30):
        self.exe.write_text(source)
        self.exe.chmod(0o755)
        process = subprocess.Popen([sys.executable, "-c", DRIVER, str(ROOT), str(self.exe), str(self.out), str(timeout)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.children.append(process)
        return process

    def wait_for_agent(self, limit=15):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if tagged():
                time.sleep(0.5)  # let the descendants appear
                return True
            time.sleep(0.05)
        return False

    def gone(self, limit=6):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if not tagged():
                return True
            time.sleep(0.1)
        return False

    def evidence(self):
        return sorted(self.out.glob("preflight-real-*.json")) if self.out.exists() else []

    # --- demonstrated guarantees ------------------------------------------------------------------

    def test_a_hanging_agent_is_killed_at_the_timeout_and_the_attempt_is_reported(self):
        process = self.start(HANG, timeout=3)
        self.assertTrue(self.wait_for_agent())
        output, _ = process.communicate(timeout=30)
        report = json.loads(output)
        self.assertEqual((report["code"], report["status"], report["timed_out"][0]), (1, "failed", True))
        self.assertTrue(self.gone(), "no process may survive the timeout")
        self.assertEqual(len(self.evidence()), 1, "the attempt leaves its report")
        self.assertEqual(scratch_dirs() - self.before, set(), "scratch directories are removed on the normal path")

    def test_detached_descendants_that_ignore_signals_do_not_survive_the_timeout(self):
        # setsid, a second fork and ignored SIGTERM/SIGHUP/SIGINT: the process-group kill alone would miss them;
        # what removes them is the PID namespace dying with its init (bwrap), not the group kill (see 5.13).
        process = self.start(ESCAPE, timeout=3)
        self.assertTrue(self.wait_for_agent())
        self.assertGreaterEqual(len(tagged()), 2, "the detached grandchild is really running")
        process.communicate(timeout=30)
        self.assertTrue(self.gone(), "detached descendants must die with the sandbox")

    def test_a_background_process_left_by_an_agent_that_exits_does_not_outlive_it(self):
        process = self.start(DAEMON)
        output, _ = process.communicate(timeout=60)
        self.assertTrue(self.gone(), "a daemonized descendant must not outlive the preflight")
        self.assertEqual(json.loads(output)["status"], "failed", "the synthetic daemon agent prints no valid --help")

    def test_sigkill_to_the_runner_takes_the_sandbox_and_its_descendants_down(self):
        process = self.start(ESCAPE)
        self.assertTrue(self.wait_for_agent())
        process.send_signal(signal.SIGKILL)
        process.communicate(timeout=30)
        self.assertEqual(process.returncode, -signal.SIGKILL)
        self.assertTrue(self.gone(), "--die-with-parent must take the sandbox down when the runner is killed")

    def test_sigterm_to_the_runner_takes_the_sandbox_and_its_descendants_down(self):
        process = self.start(ESCAPE)
        self.assertTrue(self.wait_for_agent())
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)
        self.assertTrue(self.gone(), "no sandboxed process may survive SIGTERM to the runner")

    def test_sigint_to_the_runner_takes_the_sandbox_and_its_descendants_down(self):
        process = self.start(ESCAPE)
        self.assertTrue(self.wait_for_agent())
        process.send_signal(signal.SIGINT)
        process.communicate(timeout=30)
        self.assertTrue(self.gone(), "no sandboxed process may survive SIGINT to the runner")

    def test_a_normal_run_leaves_no_descriptors_processes_or_scratch(self):
        agent = "#!/usr/bin/python3\nimport sys\nprint('9.9.9' if '--version' in sys.argv else '  --model <value>')\n"
        process = self.start(agent)
        output, _ = process.communicate(timeout=60)
        self.assertEqual(json.loads(output)["evidence"] is not None, True)
        self.assertEqual(tagged(), [])
        self.assertEqual(scratch_dirs() - self.before, set())

    # --- characterized gaps (asserted so that a change is noticed) -------------------------------------

    def test_an_interrupted_runner_leaves_no_report_and_may_leave_scratch(self):
        # GAP: SIGTERM and SIGINT are not handled by the dedicated command. The sandbox dies (above) but the
        # attempt leaves no evidence file, and the runner's scratch directory is not cleaned on SIGTERM.
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=sig.name):
                process = self.start(HANG)
                self.assertTrue(self.wait_for_agent())
                process.send_signal(sig)
                process.communicate(timeout=30)
                self.assertTrue(self.gone())
                self.assertEqual(self.evidence(), [], "no report is written when the runner is interrupted")
                if sig == signal.SIGTERM:
                    self.assertTrue(scratch_dirs() - self.before, "SIGTERM leaves the scratch directory behind")
                self.remove_new_scratch()
                self.before = scratch_dirs()


if __name__ == "__main__":
    unittest.main()
