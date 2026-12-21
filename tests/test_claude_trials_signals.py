"""Real-signal tests for the real runner through the production boundary (I11, B01.5.3).

The runner now launches the agent only inside the production boundary and only for
the closed --help/--version preflight (D3, D7, D8). Each test installs a synthetic
agent as `versions/9.9.9` behind a `claude` symlink in PATH and replaces the
manifest in the runner's own process with one that pins that synthetic file.
Claude is never executed.
"""
import hashlib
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
VERSION = "9.9.9"

AGENT = r'''#!/usr/bin/python3
import sys, time
if "--help" in sys.argv:
    if {hang!r}:
        time.sleep(600)
    print("\n".join("  " + f + " <value>" for f in {flags}))
    sys.exit(0)
print("9.9.9 (synthetic)")
'''

# Storage policy rejects /tmp roots; the wrapper only redirects the root and pins the
# synthetic agent in the manifest. Disabling the handler is the negative control.
WRAPPER = r'''
import contextlib, json, subprocess, sys
from pathlib import Path
sys.path.insert(0, {scripts!r})
import trial_resources, trial_storage, trial_bwrap_agent_delivery as delivery
trial_storage.configured_root = lambda value=None: Path(value)
delivery.load_manifest = lambda path=None: {manifest!r}
if not {handler!r}:
    trial_resources.sigterm_as_interrupt = contextlib.nullcontext
spawned = []
original = subprocess.Popen.__init__
def recording(self, args, *a, **k):
    spawned.append(args[0] if isinstance(args, (list, tuple)) else args)
    original(self, args, *a, **k)
subprocess.Popen.__init__ = recording
import os
for name in ("system", "fork", "posix_spawn", "execv", "execve", "execvp", "popen"):
    original_os = getattr(os, name)
    def hook(*a, _name=name, _orig=original_os, **k):
        spawned.append("os." + _name)
        return _orig(*a, **k)
    setattr(os, name, hook)
import atexit
atexit.register(lambda: print("SPAWNED " + json.dumps(spawned), file=sys.stderr))
import claude_trials
if {enabled!r}:
    claude_trials.preflight_gate = lambda version: []
sys.argv = ["claude_trials.py"] + {argv!r}
raise SystemExit(claude_trials.main())
'''


def exited(fd, timeout):
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return bool(poller.poll(timeout * 1000))


def descendants(root):
    """Every live descendant of pid, by walking /proc parent links."""
    parents = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                parents[int(name)] = int(Path(f"/proc/{name}/stat").read_text().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                pass
    found, frontier = set(), {root}
    while frontier:
        frontier = {pid for pid, parent in parents.items() if parent in frontier} - found
        found |= frontier
    return found


def cmdline(pid):
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return b""


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Linux pidfd required")
class RunnerBoundarySignalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="des-signal-")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.bin, self.work, self.versions = base / "bin", base / "work", base / "versions"
        for path in (self.bin, self.work, self.versions):
            path.mkdir(mode=0o700)
        self.store = base / "store"
        self.pidfds = {}

    def tearDown(self):
        for fd in self.pidfds.values():
            if not exited(fd, 0):
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            os.close(fd)
        self.pidfds = {}

    def install(self, hang):
        text = AGENT.format(flags=repr(t.FLAGS + ("--max-turns",)), hang=hang)
        agent = self.versions / VERSION
        agent.write_text(text)
        agent.chmod(0o755)
        (self.bin / "claude").symlink_to(agent)
        data = text.encode()
        return {"schema_version": 1, "agents": {VERSION: {
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "dependencies": {}}}}

    def wait_for_agent(self, proc, argument, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if proc.poll() is not None:
                out, err = proc.communicate()
                self.fail(f"runner exited early ({proc.returncode}): {out}\n{err}")
            live = {pid for pid in descendants(proc.pid) if b"/agent/claude\0" + argument in cmdline(pid)}
            if live:
                return descendants(proc.pid)
            time.sleep(0.02)
        self.fail("the synthetic agent never ran inside the boundary")

    def scenario(self, deliver, handler=True, hang=True):
        manifest = self.install(hang)
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDECODE", "CLAUDE_CONFIG_DIR", trial_storage.ENV)}
        env.update(PATH=str(self.bin) + os.pathsep + env.get("PATH", ""), TMPDIR=str(self.work))
        argv = ["run", "--case", CASE, "--storage-dir", str(self.store), "--model", "synthetic",
                "--environment", "synthetic-signal-test", "--confirm-isolation", "--timeout", "300"]
        code = WRAPPER.format(scripts=str(SCRIPTS), handler=handler, argv=argv, manifest=manifest, enabled=True)
        proc = subprocess.Popen([sys.executable, "-c", code], cwd=self.work, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        try:
            if deliver is None:
                out, err = proc.communicate(timeout=180)
                gone = {}
            else:
                tree = self.wait_for_agent(proc, b"--help")
                for pid in tree:
                    self.pidfds[pid] = os.pidfd_open(pid)
                if deliver == "sigterm":
                    os.kill(proc.pid, signal.SIGTERM)  # Like a service manager: runner only.
                else:
                    os.killpg(proc.pid, signal.SIGINT)  # Like Ctrl+C: the runner's group.
                proc.wait(timeout=120)
                gone = {pid: exited(fd, 5) for pid, fd in self.pidfds.items()}
                out, err = proc.communicate(timeout=30)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        trial = Path(re.search(r"(?m)^Ensayo: (.+)$", out).group(1))
        stages = [doc["stage"] for doc in trial_storage.history(trial)[0]]
        evidence = trial / "evidence"
        read = lambda name: skills.read_json(evidence / name) if (evidence / name).exists() else None
        spawned = json.loads(re.search(r"(?m)^SPAWNED (.+)$", err).group(1)) if "SPAWNED" in err else None
        return {"rc": proc.returncode, "out": out, "err": err, "gone": gone, "stages": stages,
                "execution": read("execution.json"), "preflight": read("preflight.json"),
                "results": read("results.json"), "spawned": spawned}

    def context(self, r):
        return json.dumps({k: r[k] for k in ("rc", "err", "gone", "stages")}, ensure_ascii=False, default=str)

    def assert_interrupted(self, r):
        # The interruption escapes execute(); main seals "incomplete" and re-raises.
        self.assertEqual(r["stages"], ["allocated", "prepared", "incomplete"], self.context(r))
        self.assertEqual(r["rc"], -signal.SIGINT, self.context(r))  # Unhandled KeyboardInterrupt.
        self.assertIn("KeyboardInterrupt", r["err"], self.context(r))
        self.assertTrue(r["gone"] and all(r["gone"].values()), self.context(r))  # bwrap, init and agent
        self.assertIsNone(r["execution"])

    def test_sigterm_during_boundary_preflight(self):
        self.assert_interrupted(self.scenario("sigterm"))

    def test_sigint_group_during_boundary_preflight(self):
        self.assert_interrupted(self.scenario("sigint"))

    def test_negative_control_default_sigterm_cannot_leave_the_sandbox_running(self):
        # Without the handler the runner dies at once (no cleanup); --die-with-parent
        # must still take the sandbox down, so nothing keeps running unattended.
        r = self.scenario("sigterm", handler=False)
        self.assertEqual(r["rc"], -signal.SIGTERM, self.context(r))
        self.assertEqual(r["stages"], ["allocated", "prepared"], self.context(r))
        self.assertTrue(r["gone"] and all(r["gone"].values()), self.context(r))

    def test_full_run_is_blocked_by_code_after_the_boundary_preflight(self):
        r = self.scenario(None, hang=False)
        self.assertEqual(r["rc"], 1, self.context(r))
        self.assertIn("Estado de ejecución: blocked", r["out"])
        self.assertEqual(r["stages"], ["allocated", "prepared", "blocked"])
        self.assertEqual(r["execution"]["status"], "blocked")
        self.assertEqual(r["execution"]["reason"], t.TASKS_DISABLED)
        self.assertIsNone(r["execution"]["returncode"])
        self.assertEqual(r["execution"]["argv"], [])
        self.assertEqual(r["preflight"]["agent_version"], "9.9.9 (synthetic)")
        for name in ("help", "version"):
            ran = r["preflight"]["boundary"][name]
            self.assertEqual((ran["profile"], ran["returncode"]), ("agent:preflight", 0))
            self.assertEqual(ran["limits_not_enforced"], [])
            # B16 (criteria 5, 8): the runner records the digest and size of what the agent printed.
            for stream in ("stdout", "stderr"):
                self.assertRegex(ran[f"{stream}_sha256"], "^[0-9a-f]{64}$")
                self.assertIsInstance(ran[f"{stream}_bytes"], int)
            self.assertGreater(ran["stdout_bytes"], 0)
        self.assertEqual(r["preflight"]["boundary"]["version"]["stdout_sha256"],
                         skills.sha(b"9.9.9 (synthetic)\n"))
        self.assertEqual(r["preflight"]["boundary"]["version"]["stdout_bytes"], len(b"9.9.9 (synthetic)\n"))
        self.assertNotEqual(r["preflight"]["boundary"]["help"]["stdout_sha256"],
                            r["preflight"]["boundary"]["version"]["stdout_sha256"])
        # D3 (dynamic): the only processes the runner started are git, the resource scope (systemd-run, whose child is
        # the guard that becomes Bubblewrap; systemctl only inspects and empties that scope) and Bubblewrap. The scope
        # tools were added by the user's decision of 2026-12-21 (RUNNER-BOUNDARY.md 5.15); the agent itself is never spawned.
        kinds = {Path(arg).name for arg in r["spawned"]}
        self.assertLessEqual(kinds, {"git", "bwrap", "systemd-run", "systemctl"}, r["spawned"])
        self.assertIn("systemd-run", kinds)
        self.assertNotIn(str(self.bin / "claude"), r["spawned"])
        self.assertEqual(r["results"]["runs"][0]["status"], "blocked")

    def test_nothing_starts_until_the_preflight_is_authorized(self):
        # The shipped default: even --help/--version of a pinned agent stay off (D8).
        manifest = self.install(False)
        env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ.get("PATH", ""), TMPDIR=str(self.work))
        env.pop("CLAUDECODE", None)
        argv = ["run", "--case", CASE, "--storage-dir", str(self.store), "--model", "synthetic",
                "--environment", "synthetic", "--confirm-isolation"]
        code = WRAPPER.format(scripts=str(SCRIPTS), handler=True, argv=argv, manifest=manifest, enabled=False)
        done = subprocess.run([sys.executable, "-c", code], cwd=self.work, env=env, text=True,
                              capture_output=True, timeout=180)
        trial = Path(re.search(r"(?m)^Ensayo: (.+)$", done.stdout).group(1))
        execution = skills.read_json(trial / "evidence/execution.json")
        self.assertEqual(execution["status"], "blocked")
        self.assertTrue(execution["reason"].startswith("Frontera: preflight no permitido por la puerta"))
        self.assertIn("Capacidad no verificada: sealed_delivery", execution["reason"])
        spawned = json.loads(re.search(r"(?m)^SPAWNED (.+)$", done.stderr).group(1))
        self.assertEqual({Path(a).name for a in spawned}, {"git"})

    def test_a_version_missing_from_the_manifest_blocks_before_any_launch(self):
        # The synthetic file is installed but the manifest pins another hash.
        manifest = self.install(False)
        manifest["agents"][VERSION]["sha256"] = "0" * 64
        env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ.get("PATH", ""), TMPDIR=str(self.work))
        env.pop("CLAUDECODE", None)
        argv = ["run", "--case", CASE, "--storage-dir", str(self.store), "--model", "synthetic",
                "--environment", "synthetic", "--confirm-isolation"]
        code = WRAPPER.format(scripts=str(SCRIPTS), handler=True, argv=argv, manifest=manifest, enabled=True)
        done = subprocess.run([sys.executable, "-c", code], cwd=self.work, env=env, text=True,
                              capture_output=True, timeout=180)
        trial = Path(re.search(r"(?m)^Ensayo: (.+)$", done.stdout).group(1))
        execution = skills.read_json(trial / "evidence/execution.json")
        self.assertEqual(execution["status"], "blocked")
        self.assertIn("Frontera:", execution["reason"])
        spawned = json.loads(re.search(r"(?m)^SPAWNED (.+)$", done.stderr).group(1))
        self.assertEqual({Path(a).name for a in spawned}, {"git"})  # Bubblewrap never started

if __name__ == "__main__":
    unittest.main()
