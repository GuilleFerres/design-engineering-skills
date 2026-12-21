"""B01.5.5 T16: the agent boundary runs inside a verified `systemd-run --user --scope` (RUNNER-BOUNDARY.md 5.15).

Synthetic agents only; Claude is never run. Every test that exhausts a resource does so under the very limit it
tests, so the scope (an external bound) contains it. They need a systemd user manager with cgroup v2 delegation;
without it the mechanism refuses to run (fail closed) and these tests are skipped, never counted as passed.
Not safe in parallel (inter-process delivery lock, one `/agent/claude` tag at a time)."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import trial_bwrap_launcher as launcher
import trial_capability_measure as measure

try:
    launcher.require_scope()
    UNAVAILABLE = None
except launcher.ScopeError as error:
    UNAVAILABLE = str(error)

TAG = b"/agent/claude"
HANG = "#!/usr/bin/python3\nimport time\ntime.sleep(600)\n"
FORKS = textwrap.dedent('''\
    #!/usr/bin/python3
    import os, sys, time
    kids = failed = 0
    for _ in range(30):
        try:
            if os.fork() == 0:
                time.sleep(3); os._exit(0)
            kids += 1
        except OSError:
            failed += 1
    print(kids, failed, flush=True)
    time.sleep(0.5)
''')
MEMORY = textwrap.dedent('''\
    #!/usr/bin/python3
    import os, time
    for _ in range(5):
        if os.fork() == 0:
            blob = bytearray(36 * 1024 * 1024)
            for i in range(0, len(blob), 4096):
                blob[i] = 1
            time.sleep(4); os._exit(0)
    time.sleep(6)
    print("SURVIVED", flush=True)
''')
CPU = textwrap.dedent('''\
    #!/usr/bin/python3
    import time
    end = time.monotonic() + 3
    while time.monotonic() < end:
        pass
    print("%.2f" % time.process_time(), flush=True)
''')
ESCAPE = textwrap.dedent('''\
    #!/usr/bin/python3
    import ctypes, json, os
    out = {}
    for name, call in (("sys", lambda: os.listdir("/sys/fs/cgroup")), ("sys_open", lambda: open("/sys/fs/cgroup/cgroup.procs")),
                       ("proc_cgroup_write", lambda: open("/proc/self/cgroup", "w")),
                       ("mkdir", lambda: os.mkdir("/sys/fs/cgroup/x"))):
        try:
            call(); out[name] = "allowed"
        except OSError as error:
            out[name] = error.errno
    libc = ctypes.CDLL(None, use_errno=True)
    out["mount_cgroup2"] = libc.mount(b"none", b"/tmp", b"cgroup2", 0, None), ctypes.get_errno()
    out["unshare_cgroupns"] = libc.unshare(0x02000000), ctypes.get_errno()
    out["cgroup_file"] = open("/proc/self/cgroup").read().strip()
    print(json.dumps(out))
''')


def tagged():
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if TAG in (entry / "cmdline").read_bytes():
                    found.append(int(entry.name))
            except OSError:
                pass
    return found


def eventually(check, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return check()


@unittest.skipIf(UNAVAILABLE, f"no resource scope here: {UNAVAILABLE}")
class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-scope-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.addCleanup(subprocess.run, ["pkill", "-9", "-f", "/agent/claude"], capture_output=True)

    def agent(self, source):
        path = self.tmp / "versions" / "9.9.9"
        path.parent.mkdir(exist_ok=True)
        path.write_text(source)
        path.chmod(0o755)
        return path, measure._manifest(path)

    def run_agent(self, source, **limits):
        path, manifest = self.agent(source)
        return measure._inside(path, manifest, "x", self.tmp, limits=launcher.AgentLimits(**limits))

    def clean(self):
        self.assertEqual(tagged(), [])
        self.assertEqual(launcher.orphan_scopes(), [])

    # --- limits are applied and verified before the agent, and the runner stays outside -------------------------
    def test_limits_are_applied_and_the_runner_is_outside_the_scope(self):
        path, manifest = self.agent(HANG)
        seen = {}

        def watch():
            for _ in range(100):
                pids = tagged()
                if pids:
                    cgroup = Path("/proc/%d/cgroup" % pids[0]).read_text().strip()[3:]
                    base = Path("/sys/fs/cgroup" + cgroup)
                    seen.update({n: (base / n).read_text().strip() for n in
                                 ("memory.max", "memory.swap.max", "pids.max", "cpu.max", "memory.oom.group")})
                    seen["procs"] = (base / "cgroup.procs").read_text().split()
                    seen["scope"] = cgroup
                    seen["runner"] = Path("/proc/self/cgroup").read_text().strip()[3:]
                    return
                time.sleep(0.1)
        worker = threading.Thread(target=watch)
        worker.start()
        ran = measure._inside(path, manifest, "x", self.tmp, limits=launcher.AgentLimits(timeout_s=4))
        worker.join()
        self.assertTrue(ran["timed_out"])
        expected = launcher.scope_files(launcher.AgentLimits())
        self.assertEqual({k: seen[k] for k in expected}, expected)
        self.assertTrue(seen["scope"].endswith(".scope"))
        self.assertNotEqual(seen["runner"], seen["scope"])
        self.assertNotIn(str(os.getpid()), seen["procs"])
        self.assertEqual(ran["limits_not_enforced"], [])
        self.clean()

    def test_the_process_limit_holds(self):
        ran = self.run_agent(FORKS, processes=8, timeout_s=8)
        kids, failed = map(int, ran["stdout"].split())
        self.assertLess(kids, 8)
        self.assertGreater(failed, 15)
        self.clean()

    def test_the_aggregate_memory_limit_takes_the_whole_group_down(self):
        # five children of 36 MiB each exceed 96 MiB together; none exceeds the per-process address-space limit
        ran = self.run_agent(MEMORY, memory_bytes=96 * 1024 * 1024, timeout_s=15)
        self.assertNotIn("SURVIVED", ran["stdout"])
        self.assertFalse(ran["timed_out"])
        self.assertNotEqual(ran["returncode"], 0)
        self.assertTrue(eventually(lambda: tagged() == []), "the OOM kill must take the whole sandbox")
        self.clean()

    def test_the_cpu_limit_holds(self):
        ran = self.run_agent(CPU, cpu_percent=20, timeout_s=10)
        self.assertLess(float(ran["stdout"]), 1.5)   # unlimited it would be ~3.0 in 3 s of wall time
        self.clean()

    def test_the_timeout_leaves_no_scope_or_process(self):
        ran = self.run_agent(HANG, timeout_s=2)
        self.assertTrue(ran["timed_out"])
        self.assertFalse(ran["scope"]["residual"])
        self.clean()

    def test_the_agent_cannot_reach_or_change_its_scope(self):
        out = json.loads(self.run_agent(ESCAPE, timeout_s=10)["stdout"])
        for name in ("sys", "sys_open", "mkdir"):
            self.assertIsInstance(out[name], int, name)    # an errno: no cgroupfs at all
        self.assertIsInstance(out["proc_cgroup_write"], int)
        self.assertEqual(out["mount_cgroup2"][0], -1)
        self.assertEqual(out["unshare_cgroupns"][0], -1)
        self.assertTrue(out["cgroup_file"].startswith("0::"))
        self.clean()

    # --- runner death and interruption ------------------------------------------------------------------------
    DRIVER = textwrap.dedent('''
        import sys
        from pathlib import Path
        sys.path.insert(0, sys.argv[1] + "/scripts")
        import trial_bwrap_launcher as launcher, trial_capability_measure as measure
        path = Path(sys.argv[2])
        print("start", flush=True)
        measure._inside(path, measure._manifest(path), "x", Path(sys.argv[3]), limits=launcher.AgentLimits(timeout_s=60))
    ''')

    def interrupt(self, sig):
        path, _ = self.agent(HANG)
        driver = subprocess.Popen([sys.executable, "-c", self.DRIVER, str(ROOT), str(path), str(self.tmp)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(driver.kill)
        self.assertTrue(eventually(lambda: bool(tagged()), 15), "the agent never started")
        driver.send_signal(sig)
        driver.wait(timeout=30)
        driver.stdout.close()
        driver.stderr.close()
        return driver

    def test_sigkill_to_the_runner_leaves_nothing(self):
        self.interrupt(signal.SIGKILL)
        self.assertTrue(eventually(lambda: tagged() == [] and launcher.orphan_scopes() == []), "residue after SIGKILL")

    def test_sigterm_to_the_runner_leaves_nothing(self):
        self.interrupt(signal.SIGTERM)
        self.assertTrue(eventually(lambda: tagged() == [] and launcher.orphan_scopes() == []), "residue after SIGTERM")

    def test_sigint_to_the_runner_leaves_nothing(self):
        self.interrupt(signal.SIGINT)
        self.assertTrue(eventually(lambda: tagged() == [] and launcher.orphan_scopes() == []), "residue after SIGINT")

    # --- fail closed ----------------------------------------------------------------------------------------
    def test_a_missing_mechanism_refuses_before_anything_runs(self):
        for patch in (mock.patch.object(launcher.shutil, "which", return_value=None),
                      mock.patch.object(launcher.os.path, "exists", return_value=False)):
            with self.subTest(patch=str(patch)), patch, mock.patch.object(launcher.subprocess, "Popen") as popen:
                with self.assertRaises(launcher.ScopeError):
                    launcher.run_argv(["true"], (), launcher.AgentLimits(), scope=True)
                popen.assert_not_called()

    def test_a_limit_the_manager_did_not_apply_stops_the_launch(self):
        # Mutants of the property list: each leaves one limit at the manager's default; the guard must refuse and
        # the agent must never start (so no sandbox process, no scope, and the error names the missing value).
        full = launcher.scope_properties
        for dropped, file in (("MemorySwapMax", "memory.swap.max"), ("CPUQuota", "cpu.max"), ("TasksMax", "pids.max"),
                              ("OOMPolicy", "memory.oom.group"), ("MemoryMax", "memory.max")):
            with self.subTest(dropped=dropped):
                with mock.patch.object(launcher, "scope_properties", lambda limits, d=dropped: [p for p in full(limits) if not p.startswith(d)]):
                    with self.assertRaises(launcher.ScopeError) as caught:
                        self.run_agent(HANG, timeout_s=3)
                self.assertIn(file, str(caught.exception))
                self.clean()

    def test_a_scope_that_holds_another_process_is_refused(self):
        # The guard refuses when anything but itself is in the scope, which is what keeps the runner out of it.
        unit = f"{launcher.SCOPE_PREFIX}test-{os.getpid()}"
        spec = json.dumps({"files": {}, "env": {"PATH": "/usr/bin:/bin"}, "ok": launcher.SCOPE_GUARD_OK, "runner": os.getpid()})
        script = f"sleep 5 & exec {sys.executable} -I -c \"$GUARD\" '{spec}' /bin/true"
        done = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", "--", "sh", "-c", script],
                              env={**launcher._scope_env(), "GUARD": launcher.SCOPE_GUARD}, capture_output=True, text=True, timeout=30)
        self.addCleanup(launcher.scope_residue, unit)
        self.assertEqual(done.returncode, launcher.SCOPE_GUARD_EXIT)
        self.assertIn("other than the guard", done.stderr)

    def test_a_guard_that_does_not_complete_is_not_trusted(self):
        sloppy = "import os, sys, json\nspec = json.loads(sys.argv[1])\nos.execvpe(sys.argv[2], sys.argv[2:], spec['env'])\n"
        with mock.patch.object(launcher, "SCOPE_GUARD", sloppy):
            with self.assertRaises(launcher.ScopeError) as caught:
                self.run_agent(HANG, timeout_s=2)
        self.assertIn("did not complete", str(caught.exception))
        self.clean()

    def test_a_scope_that_cannot_be_emptied_is_reported(self):
        with mock.patch.object(launcher, "scope_residue", return_value=True):
            with self.assertRaises(launcher.ScopeError):
                self.run_agent(HANG, timeout_s=2)

    def test_runs_without_a_scope_are_unchanged(self):
        done = launcher.run_argv(["/bin/echo", "hi"], (), launcher.AgentLimits())
        self.assertEqual((done["stdout"], done["limits_not_enforced"]), ("hi\n", ["processes"]))
        self.assertNotIn("scope", done)


ADDRESS_SPACE = textwrap.dedent('''\
    #!/usr/bin/python3
    import ctypes, json
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
    big = libc.mmap(None, 1024 * 1024 * 1024, 0, 0x22, -1, 0)          # PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS: nothing is touched
    print(json.dumps({"mapped": big not in (None, ctypes.c_void_p(-1).value), "errno": ctypes.get_errno()}))
''')


@unittest.skipIf(UNAVAILABLE, f"no resource scope here: {UNAVAILABLE}")
class ScopeOracleAndGuardTests(unittest.TestCase):
    """Mutants of 5.19 that survived: the guard outside a scope, the leak oracle, the cleanup, the per-process cap."""

    def setUp(self):
        self.addCleanup(subprocess.run, ["pkill", "-9", "-f", "/agent/claude"], capture_output=True)

    def systemd(self, *args, **kwargs):
        return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, env=launcher._scope_env(),
                              timeout=20, **kwargs)

    def live_scope(self, name, collect=True, *properties):
        unit = f"{launcher.SCOPE_PREFIX}test-{name}-{os.getpid()}"
        process = subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", *(["--collect"] if collect else []),
                                    *[f"--property={p}" for p in properties], f"--unit={unit}", "--", "sleep", "60"], env=launcher._scope_env(),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(self.systemd, "reset-failed", unit + ".scope")
        self.addCleanup(self.systemd, "kill", "--signal=SIGKILL", "--kill-whom=all", unit + ".scope")
        self.assertTrue(eventually(lambda: unit + ".scope" in launcher.orphan_scopes()), "the scope never appeared")
        return unit

    def test_the_guard_refuses_a_cgroup_that_is_not_a_scope_even_with_every_limit_in_place(self):
        limits = launcher.AgentLimits()
        manager = subprocess.run(["systemctl", "show", f"user@{os.getuid()}.service", "--property=MainPID", "--value"],
                                 capture_output=True, text=True, timeout=10).stdout.strip()
        self.assertTrue(manager.isdigit() and int(manager) > 1, manager)
        spec = {"files": launcher.scope_files(limits), "env": {"PATH": "/usr/bin:/bin"}, "ok": launcher.SCOPE_GUARD_OK,
                "runner": int(manager)}
        unit = f"{launcher.SCOPE_PREFIX}test-svc-{os.getpid()}"
        done = subprocess.run(["systemd-run", "--user", "--pipe", "--wait", "--collect", "--quiet", f"--unit={unit}",
                               *[f"--property={p}" for p in launcher.scope_properties(limits)], "--",
                               sys.executable, "-I", "-c", launcher.SCOPE_GUARD, json.dumps(spec), "/bin/true"],
                              env=launcher._scope_env(), capture_output=True, text=True, timeout=30)
        self.addCleanup(self.systemd, "reset-failed", unit + ".service")
        self.assertIn("not in a dedicated scope", done.stderr + done.stdout)
        self.assertNotIn(launcher.SCOPE_GUARD_OK, done.stderr + done.stdout)

    def test_the_oracle_sees_a_live_scope_and_the_cleanup_removes_it(self):
        unit = self.live_scope("live")
        self.assertIn(unit + ".scope", launcher.orphan_scopes())
        self.assertFalse(launcher.scope_residue(unit))
        self.assertTrue(eventually(lambda: unit + ".scope" not in launcher.orphan_scopes()))

    def test_a_scope_left_in_failed_state_is_not_a_leak_and_does_not_poison_later_runs(self):
        unit = self.live_scope("failed", False, "RuntimeMaxSec=1")      # stopped on time without --collect: it stays failed
        self.assertTrue(eventually(lambda: self.systemd("is-failed", unit + ".scope").stdout.strip() == "failed", 15))
        self.assertNotIn(unit + ".scope", launcher.orphan_scopes())
        self.assertFalse(launcher.scope_residue(unit))

    def test_a_scope_that_survives_the_kill_is_reported_as_residue(self):
        unit = self.live_scope("stubborn")
        real = subprocess.run

        def no_kill(command, *args, **kwargs):
            if "kill" in command:
                return subprocess.CompletedProcess(command, 0, b"", b"")
            return real(command, *args, **kwargs)
        with mock.patch.object(launcher.subprocess, "run", no_kill):
            self.assertTrue(launcher.scope_residue(unit))

    def test_the_per_process_address_space_cap_still_holds_inside_the_scope(self):
        tmp = Path(tempfile.mkdtemp(prefix="des-as-"))
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        path = tmp / "versions" / "9.9.9"
        path.parent.mkdir()
        path.write_text(ADDRESS_SPACE)
        path.chmod(0o755)
        done = measure._inside(path, measure._manifest(path), "x", tmp, limits=launcher.AgentLimits(memory_bytes=512 * 1024 * 1024, timeout_s=20))
        out = json.loads(done["stdout"])
        self.assertFalse(out["mapped"], out)
        self.assertEqual(out["errno"], 12)                           # ENOMEM: RLIMIT_AS, not the cgroup (nothing was touched)


if __name__ == "__main__":
    unittest.main()

class GuardRunnerDeathTests(unittest.TestCase):
    """A runner that dies before Bubblewrap arms its own death signal must never leave an agent behind."""

    def guard(self, runner_pid, marker):
        spec = {"files": {}, "env": {"PATH": "/usr/bin:/bin"}, "ok": "ok\n", "runner": runner_pid}
        return subprocess.run([sys.executable, "-I", "-c", launcher.SCOPE_GUARD, json.dumps(spec), "/bin/sh", "-c",
                               f"echo started > {marker}"], capture_output=True, text=True, timeout=20)

    def test_a_guard_whose_runner_is_gone_refuses_before_anything_runs(self):
        with tempfile.TemporaryDirectory(prefix="des-guard-") as tmp:
            marker = Path(tmp) / "ran"
            done = self.guard(2 ** 22 + 1, marker)  # not this guard's parent
            self.assertEqual(done.returncode, launcher.SCOPE_GUARD_EXIT)
            self.assertIn("the runner is gone", done.stderr)
            self.assertFalse(marker.exists())

    def test_the_guard_arms_the_death_signal_before_checking_the_runner(self):
        source = launcher.SCOPE_GUARD
        self.assertLess(source.index("prctl(1, 9"), source.index("getppid()"))
        self.assertLess(source.index("getppid()"), source.index('"/proc/self/cgroup"'))

    def test_the_scope_also_bounds_the_agent_without_a_runner(self):
        limits = launcher.AgentLimits(timeout_s=30)
        self.assertIn("RuntimeMaxSec=%d" % (30 + launcher.SCOPE_BACKSTOP_S), launcher.scope_properties(limits))
        # the digest records the rule (timeout + backstop), not the per-run timeout, which stays outside it
        profile = launcher.scope_profile(limits)
        self.assertIn("RuntimeMaxSec=timeout+%d" % launcher.SCOPE_BACKSTOP_S, profile["properties"])
        self.assertEqual(profile, launcher.scope_profile(launcher.AgentLimits(timeout_s=31)))

