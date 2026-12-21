"""B01.5.5 T11: termination of the dedicated preflight, with synthetic agents only.

Claude is never run. The driver is the real `claude_preflight.run` with the capability gate and the manifest
patched (as in test_claude_preflight) and a short timeout. Each test states what it DEMONSTRATES; guarantees that
hold only because of `--die-with-parent` and `killpg`, and what a cgroup would add, are listed in
RUNNER-BOUNDARY.md 5.13. Interruption and abrupt death are recorded explicitly (5.16); SIGKILL cannot run handlers or finally blocks.

Not safe in parallel (inter-process delivery lock) and each test needs a free `/agent/claude` process tag."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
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

    # --- interruption and abrupt death are recorded (T17, RUNNER-BOUNDARY.md 5.16) --------------------------------

    def records(self):
        return sorted(self.out.glob("preflight-real-*.started")) if self.out.exists() else []

    def test_sigterm_and_sigint_seal_an_interrupted_report_and_clean_up(self):
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(signal=sig.name):
                shutil.rmtree(self.out, ignore_errors=True)
                process = self.start(HANG)
                self.assertTrue(self.wait_for_agent())
                process.send_signal(sig)
                output, _ = process.communicate(timeout=60)
                self.assertTrue(self.gone())
                self.assertEqual(scratch_dirs() - self.before, set(), "the scratch directory is removed")
                self.assertEqual(json.loads(output)["status"], "interrupted")
                (report_file,), (started,) = self.evidence(), self.records()
                report = json.loads(report_file.read_text())
                self.assertEqual((report["status"], report["signal"]), ("interrupted", sig.name))
                self.assertEqual(report["run_id"], json.loads(started.read_text())["run_id"])
                self.assertIn("no es válido", report["reason"])
                self.assertEqual(report_file.stat().st_mode & 0o777, 0o600)
                self.assertEqual(list(self.out.glob("*.tmp-*")), [])

    def test_sigkill_leaves_only_the_start_record_and_recovery_seals_it_as_incomplete(self):
        # SIGKILL cannot be caught: no handler or finally block runs. What survives is the start record written
        # before anything else; the next run (or `recover`) turns it into an explicit `incomplete` report.
        process = self.start(HANG)
        self.assertTrue(self.wait_for_agent())
        process.send_signal(signal.SIGKILL)
        process.communicate(timeout=30)
        self.assertTrue(self.gone())
        self.assertEqual(self.evidence(), [], "no final report can exist")
        (started,) = self.records()
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        self.assertEqual(pre.recover(self.out), [started.name[:-len(pre.STARTED_SUFFIX)] + ".json"])
        (report_file,) = self.evidence()
        report = json.loads(report_file.read_text())
        self.assertEqual((report["status"], report["executed"], report["launch_attempted"]), ("incomplete", "unknown", "unknown"))
        self.assertEqual(report["started_record_sha256"], hashlib.sha256(started.read_bytes()).hexdigest())
        self.assertEqual(pre.recover(self.out), [], "recovery is idempotent and never overwrites")
        self.remove_new_scratch()   # SIGKILL may leave the scratch directory: reported, never claimed clean

    def test_the_next_run_recovers_an_earlier_incomplete_one_and_says_so(self):
        process = self.start(HANG)
        self.assertTrue(self.wait_for_agent())
        process.send_signal(signal.SIGKILL)
        process.communicate(timeout=30)
        self.assertTrue(self.gone())
        self.remove_new_scratch()
        agent = "#!/usr/bin/python3\nimport sys\nprint('9.9.9' if '--version' in sys.argv else '  --model <value>')\n"
        output, _ = self.start(agent).communicate(timeout=60)
        reports = [json.loads(p.read_text()) for p in self.evidence()]
        # the synthetic agent prints no valid --help, so the new run itself is `failed`; what matters is the recovery
        self.assertEqual(sorted(r["status"] for r in reports), ["failed", "incomplete"])
        current = next(r for r in reports if r["status"] == "failed")
        self.assertEqual(len(current["recovered_previous"]), 1)

    def test_a_start_record_of_a_live_runner_is_not_sealed(self):
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        self.out.mkdir(mode=0o700)
        live = {"run_id": "x", "pid": os.getpid(), "pid_start_ticks": pre._process_start(os.getpid()),
                "boot_id": pre._boot_id(), "started_at": "2026-12-21T00:00:00Z", "agent_version": "9.9.9"}
        stale = dict(live, run_id="y", pid_start_ticks=1)          # the pid was reused by another process
        other_boot = dict(live, run_id="z", boot_id="not-this-boot")
        for name, record in (("a", live), ("b", stale), ("c", other_boot)):
            (self.out / f"preflight-real-{name}.started").write_text(json.dumps(record))
        sealed = pre.recover(self.out)
        self.assertEqual(sorted(sealed), ["preflight-real-b.json", "preflight-real-c.json"])
        (self.out / "preflight-real-d.started").write_text("not json")      # unreadable: sealed too, never trusted
        self.assertEqual(pre.recover(self.out), ["preflight-real-d.json"])

    def test_malformed_start_records_are_sealed_and_never_block_or_stay_live_forever(self):
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        self.out.mkdir(mode=0o700)
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        base = {"run_id": "x", "pid": dead.pid, "boot_id": pre._boot_id(), "started_at": "t", "agent_version": "9.9.9"}
        cases = {"list": ["not", "an", "object"], "number": 7, "null": None,
                 "no-ticks": base, "null-ticks": dict(base, pid_start_ticks=None)}
        for name, record in cases.items():
            (self.out / f"preflight-real-{name}.started").write_text(json.dumps(record))
        self.assertEqual(sorted(pre.recover(self.out)), sorted(f"preflight-real-{n}.json" for n in cases))

    def test_a_start_record_that_is_a_directory_or_names_a_non_text_run_is_still_sealed(self):
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        self.out.mkdir(mode=0o700)
        (self.out / "preflight-real-dir.started").mkdir()
        (self.out / "preflight-real-run.started").write_text(json.dumps({"run_id": {"x": 1}, "pid": 1}))
        sealed = sorted(pre.recover(self.out))
        self.assertEqual(sealed, ["preflight-real-dir.json", "preflight-real-run.json"])
        report = json.loads((self.out / "preflight-real-run.json").read_text())
        self.assertEqual(report["run_id"], "preflight-real-run.started")
        self.assertIsNone(json.loads((self.out / "preflight-real-dir.json").read_text())["started_record_sha256"])

    def test_a_signal_that_races_the_handler_does_not_break_the_report(self):
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        saved = {n: signal.signal(n, signal.SIG_DFL) for n in pre.SIGNALS}
        self.addCleanup(lambda: [signal.signal(n, h) for n, h in saved.items()])
        with mock.patch.object(pre.signal, "signal", side_effect=OSError("Signal 1 ignored due to race condition")):
            with self.assertRaises(pre.Interrupted):
                pre._raise_interrupted(signal.SIGTERM, None)

    def test_a_second_signal_does_not_cut_the_cleanup_short(self):
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        saved = {n: signal.signal(n, signal.SIG_DFL) for n in pre.SIGNALS}
        self.addCleanup(lambda: [signal.signal(n, h) for n, h in saved.items()])
        with self.assertRaises(pre.Interrupted):
            pre._raise_interrupted(signal.SIGTERM, None)
        self.assertEqual([signal.getsignal(n) for n in pre.SIGNALS], [signal.SIG_IGN] * len(pre.SIGNALS))

    def test_a_report_is_never_overwritten(self):
        sys.path.insert(0, str(SCRIPTS))
        import claude_preflight as pre
        self.out.mkdir(mode=0o700)
        target = self.out / "preflight-real-q.json"
        pre._write_new(target, b"first")
        with self.assertRaises(FileExistsError):
            pre._write_new(target, b"second")
        self.assertEqual(target.read_bytes(), b"first")
        self.assertEqual(list(self.out.glob("*.tmp-*")), [])


if __name__ == "__main__":
    unittest.main()
