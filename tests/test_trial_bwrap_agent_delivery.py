"""B01.5.2: sealed delivery of the agent executable (RUNNER-BOUNDARY.md 5.2, 8).

Synthetic executables only (a copy of the system python3); Claude is never run.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_bwrap_launcher as launcher
import trial_bwrap_agent_delivery as delivery
import trial_bwrap_sealed_copy as sealed_copy

PYTHON = Path("/usr/bin/python3")
SEAL_NAMES = ("F_SEAL_WRITE", "F_SEAL_GROW", "F_SEAL_SHRINK", "F_SEAL_SEAL")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fds():
    return sorted(os.listdir("/proc/self/fd"))


def shmem_kib():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("Shmem:"):
            return int(line.split()[1])


class Synthetic:
    """A private synthetic 'agent' file and its manifest."""

    def __init__(self, test, content=None, version="9.9.9", dependencies=None):
        self.dir = tempfile.TemporaryDirectory()
        test.addCleanup(self.dir.cleanup)
        self.content = PYTHON.read_bytes() if content is None else content
        self.path = Path(self.dir.name) / "agent"
        self.path.write_bytes(self.content)
        self.path.chmod(0o755)
        self.version = version
        entry = {"sha256": sha(self.content), "size": len(self.content),
                 "dependencies": dependencies or {}}
        self.manifest = {"schema_version": 1, "agents": {version: entry}}


def sealed_memfd(content, seals):
    fd = os.memfd_create("t", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    os.write(fd, content)
    os.lseek(fd, 0, 0)
    if seals:
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
    return fd


class SealingTests(unittest.TestCase):
    def test_all_four_seals_applied_and_enforced(self):
        syn = Synthetic(self)
        with delivery.delivered(syn.path, syn.version, manifest=syn.manifest) as exe:
            got = fcntl.fcntl(exe.fd, fcntl.F_GET_SEALS)
            for name in SEAL_NAMES:
                self.assertTrue(got & getattr(fcntl, name), name)
            self.assertTrue(sealed_copy.seals_enforced(exe.fd))
            with self.assertRaises(PermissionError):
                os.pwrite(exe.fd, b"x", 0)
            with self.assertRaises(PermissionError):
                os.pwrite(exe.fd, b"x", exe.size)  # grow
            with self.assertRaises(PermissionError):
                os.ftruncate(exe.fd, exe.size - 1)  # shrink
            with self.assertRaises(PermissionError):
                os.ftruncate(exe.fd, exe.size + 1)
            with self.assertRaises(PermissionError):
                fcntl.fcntl(exe.fd, fcntl.F_ADD_SEALS, delivery.F_SEAL_FUTURE_WRITE)

    def test_digest_is_of_the_sealed_copy(self):
        syn = Synthetic(self)
        with delivered(syn) as exe:
            h, off = hashlib.sha256(), 0
            while chunk := os.pread(exe.fd, 1 << 20, off):
                h.update(chunk)
                off += len(chunk)
            self.assertEqual(h.hexdigest(), exe.sha256)
            self.assertEqual(exe.sha256, sha(syn.content))
            self.assertEqual((exe.size, exe.version), (len(syn.content), syn.version))

    def test_active_checks_pass_on_the_delivered_copy(self):
        syn = Synthetic(self)
        with delivered(syn) as exe:
            self.assertEqual(delivery.active_seal_checks(exe.fd),
                             {"write": True, "grow": True, "shrink": True, "seal": True})
            self.assertEqual(os.fstat(exe.fd).st_size, len(syn.content))

    def test_negative_controls_each_missing_seal_is_detected(self):
        full = sum(getattr(fcntl, n) for n in SEAL_NAMES)
        control = sealed_memfd(b"abcdef", full)
        self.addCleanup(os.close, control)
        delivery.verify_seals(control)
        for name, check in (("F_SEAL_WRITE", "write"), ("F_SEAL_GROW", "grow"),
                            ("F_SEAL_SHRINK", "shrink"), ("F_SEAL_SEAL", "seal")):
            fd = sealed_memfd(b"abcdef", full & ~getattr(fcntl, name))
            self.addCleanup(os.close, fd)
            with self.assertRaises(delivery.DeliveryError, msg=name):
                delivery.verify_seals(fd)
            checks = delivery.active_seal_checks(fd)
            self.assertFalse(checks[check], name)  # the active test sees the missing seal
        none = sealed_memfd(b"abcdef", 0)
        self.addCleanup(os.close, none)
        with self.assertRaises(delivery.DeliveryError):
            delivery.verify_seals(none)
        self.assertFalse(any(delivery.active_seal_checks(none).values()))

    def test_launcher_refuses_an_executable_without_all_seals(self):
        syn = Synthetic(self)
        with tempfile.TemporaryDirectory() as tmp, \
                launcher.synthetic_fixture(Path(tmp) / "fx", {"a.txt": b"x"}) as fx:
            for seals in (0, fcntl.F_SEAL_WRITE, fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL):
                fd = sealed_memfd(syn.content, seals)
                self.addCleanup(os.close, fd)
                exe = launcher._mint_executable(fd, sha(syn.content), len(syn.content), syn.version)
                boundary = launcher.agent(fixture=fx, executable=exe, preflight="version")
                with self.assertRaises(ValueError):
                    boundary.pass_fds()


def delivered(syn, **kw):
    return delivery.delivered(syn.path, syn.version, manifest=syn.manifest, **kw)


class BlockingTests(unittest.TestCase):
    def blocked(self, syn, **kw):
        before = fds()
        with self.assertRaises(delivery.DeliveryError):
            with delivered(syn, **kw):
                self.fail("must not deliver")
        self.assertEqual(fds(), before)  # no leaked descriptor on failure
        with delivered(Synthetic(self)):  # the lock was released
            pass

    def test_unknown_version(self):
        syn = Synthetic(self)
        with self.assertRaises(delivery.DeliveryError):
            with delivery.delivered(syn.path, "1.0.0", manifest=syn.manifest):
                pass

    def test_hash_mismatch(self):
        syn = Synthetic(self)
        syn.manifest["agents"][syn.version]["sha256"] = "0" * 64
        self.blocked(syn)

    def test_size_mismatch_and_oversize(self):
        syn = Synthetic(self)
        syn.manifest["agents"][syn.version]["size"] += 1
        self.blocked(syn)
        big = Synthetic(self, content=b"x" * 4096)
        big.manifest["agents"][big.version]["size"] = launcher.MAX_AGENT_BYTES + 1
        self.blocked(big)

    def test_not_a_regular_file_or_missing(self):
        syn = Synthetic(self)
        for path in (Path(syn.dir.name), Path(syn.dir.name) / "missing", Path("/dev/null")):
            before = fds()
            with self.assertRaises(delivery.DeliveryError):
                with delivery.delivered(path, syn.version, manifest=syn.manifest):
                    pass
            self.assertEqual(fds(), before)

    def test_a_fifo_does_not_block_or_keep_the_lock(self):
        syn = Synthetic(self)
        fifo = Path(syn.dir.name) / "fifo"
        os.mkfifo(fifo)
        before = fds()
        done = []
        import threading

        def attempt():
            try:
                with delivery.delivered(fifo, syn.version, manifest=syn.manifest):
                    pass
            except delivery.DeliveryError:
                done.append(True)
        worker = threading.Thread(target=attempt, daemon=True)
        worker.start()
        worker.join(5)
        self.assertEqual(done, [True])
        self.assertEqual(fds(), before)
        with delivered(Synthetic(self)):
            pass

    def test_duplicate_keys_and_boolean_schema_are_refused(self):
        syn = Synthetic(self)
        path = Path(syn.dir.name) / "manifest.json"
        good = json.dumps(syn.manifest)
        path.write_text(good.replace('"agents"', '"agents": {}, "agents"', 1))
        with self.assertRaises(delivery.DeliveryError):
            delivery.load_manifest(path)
        syn.manifest["schema_version"] = True
        with self.assertRaises(delivery.DeliveryError):
            with delivered(syn):
                pass

    def test_dependency_mismatch_and_missing(self):
        dep = Synthetic(self, content=b"library")
        good = Synthetic(self, dependencies={str(dep.path): sha(b"library")})
        with delivered(good):
            pass
        bad = Synthetic(self, dependencies={str(dep.path): "1" * 64})
        self.blocked(bad)
        gone = Synthetic(self, dependencies={"/nonexistent/lib.so": "1" * 64})
        self.blocked(gone)

    def test_manifest_shape_is_validated(self):
        syn = Synthetic(self)
        for bad in ({}, {"schema_version": 2, "agents": {}}, {"schema_version": 1},
                    {"schema_version": 1, "agents": {"9.9.9": {"sha256": "x", "size": 1, "dependencies": {}}}},
                    {"schema_version": 1, "agents": {"9.9.9": {"sha256": "a" * 64, "size": 0, "dependencies": {}}}},
                    {"schema_version": 1, "agents": {"9.9.9": {"sha256": "a" * 64, "size": 1, "dependencies": {"rel": "a" * 64}}}},
                    {"schema_version": 1, "agents": {"latest": {"sha256": "a" * 64, "size": 1, "dependencies": {}}}}):
            with self.assertRaises(delivery.DeliveryError, msg=str(bad)):
                with delivery.delivered(syn.path, syn.version, manifest=bad):
                    pass

    def test_no_unsealed_fallback_exists(self):
        names = {n for n in dir(delivery) if not n.startswith("_")}
        self.assertFalse({n for n in names if "fallback" in n.lower() or "anchor" in n.lower()})


class LifecycleTests(unittest.TestCase):
    def test_no_descriptor_leak_and_close_after_use(self):
        syn = Synthetic(self)
        before = fds()
        with delivered(syn) as exe:
            self.assertGreater(len(fds()), len(before))
            fd = exe.fd
        self.assertEqual(fds(), before)
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_closed_even_when_the_body_fails(self):
        syn = Synthetic(self)
        before = fds()
        with self.assertRaises(RuntimeError):
            with delivered(syn):
                raise RuntimeError("boom")
        self.assertEqual(fds(), before)

    def test_memory_returns_after_close(self):
        syn = Synthetic(self, content=os.urandom(1024) * 64 * 1024)  # 64 MiB
        base = shmem_kib()
        with delivered(syn):
            during = shmem_kib()
        after = shmem_kib()
        self.assertGreater(during - base, 48 * 1024)
        self.assertLess(after - base, 16 * 1024)

    def test_one_agent_at_a_time_and_no_reuse(self):
        syn = Synthetic(self)
        self.assertEqual(launcher.MAX_CONCURRENT_AGENTS, 1)
        with delivered(syn) as first:
            with self.assertRaises(delivery.DeliveryError):
                with delivered(syn):
                    pass
            inode = os.fstat(first.fd).st_ino
        with delivered(syn) as second:
            self.assertIsNot(first, second)
            self.assertNotEqual(os.fstat(second.fd).st_ino, inode)  # a fresh memfd, not the old one


class ProvenanceAndLockTests(unittest.TestCase):
    def test_a_delivered_executable_is_retired_on_exit(self):
        syn = Synthetic(self)
        with tempfile.TemporaryDirectory() as tmp, \
                launcher.synthetic_fixture(Path(tmp) / "fx", {"a.txt": b"x"}) as fx:
            with delivered(syn) as exe:
                launcher.agent(fixture=fx, executable=exe, preflight="version")
            with self.assertRaises(ValueError):
                launcher.agent(fixture=fx, executable=exe, preflight="version")

    def test_a_retired_executable_cannot_launch_even_with_a_built_boundary(self):
        syn = Synthetic(self)
        with tempfile.TemporaryDirectory() as tmp, \
                launcher.synthetic_fixture(Path(tmp) / "fx", {"a.txt": b"x"}) as fx:
            with delivered(syn) as exe:
                boundary = launcher.agent(fixture=fx, executable=exe, preflight="version")
                boundary.pass_fds()
            with self.assertRaises(ValueError):
                boundary.pass_fds()
            with self.assertRaises(ValueError):
                launcher.run_preflight(boundary)

    def test_the_lock_path_does_not_depend_on_tmpdir(self):
        with unittest.mock.patch.dict(os.environ, {"TMPDIR": "/nonexistent-tmp"}):
            first = delivery._lock_path()
        self.assertEqual(first, delivery._lock_path())
        self.assertNotIn("nonexistent-tmp", str(first))

    def test_only_one_agent_across_processes(self):
        syn = Synthetic(self)
        other_tmp = tempfile.mkdtemp(prefix="des-other-tmp-")     # another TMPDIR; removed afterwards (it leaked before)
        self.addCleanup(shutil.rmtree, other_tmp, True)
        holder = subprocess.Popen(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r)\n"
             "import trial_bwrap_agent_delivery as d\n"
             "m = %r\n"
             "with d.delivered(%r, %r, manifest=m):\n"
             "    print('held', flush=True); sys.stdin.readline()\n"
             % (str(SCRIPTS), syn.manifest, str(syn.path), syn.version)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env=dict(os.environ, TMPDIR=other_tmp))
        self.addCleanup(holder.stdout.close)     # registered first, so it runs last (the pipe leaked before)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.stdin.close)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        before = fds()
        with self.assertRaises(delivery.DeliveryError):
            with delivered(syn):
                pass
        self.assertEqual(fds(), before)
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(30)
        with delivered(syn):
            pass


class LaunchTests(unittest.TestCase):
    def run_boundary(self, boundary, tail, **kw):
        return subprocess.run(list(boundary.args) + ["--"] + tail, pass_fds=boundary.pass_fds(),
                              capture_output=True, text=True, timeout=60, **kw)

    def boundary(self, exe, fx, **kw):
        return launcher.agent(fixture=fx, executable=exe, preflight=kw.pop("preflight", "version"), **kw)

    def with_boundary(self, **kw):
        syn = Synthetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = launcher.synthetic_fixture(Path(tmp.name) / "fx", {"a.txt": b"x"})
        fx = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        dctx = delivered(syn)
        exe = dctx.__enter__()
        self.addCleanup(dctx.__exit__, None, None, None)
        return syn, exe, fx, self.boundary(exe, fx, **kw)

    def test_preflight_runs_the_verified_copy(self):
        _, exe, fx, boundary = self.with_boundary()
        result = subprocess.run(boundary.command(), pass_fds=boundary.pass_fds(),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertTrue(result.stdout.startswith("Python 3."))
        helped = self.boundary(exe, fx, preflight="help")
        result = subprocess.run(helped.command(), pass_fds=helped.pass_fds(),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage", result.stdout.lower())

    def test_wrong_digest_is_refused_inside_the_sandbox(self):
        syn, exe, fx, _ = self.with_boundary()
        lie = launcher._mint_executable(exe.fd, "0" * 64, exe.size, exe.version)
        boundary = self.boundary(lie, fx)
        result = subprocess.run(boundary.command(), pass_fds=boundary.pass_fds(),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 97)
        self.assertEqual(result.stdout, "")
        self.assertIn("digest", result.stderr)

    def test_a_tampered_copy_is_refused_inside_the_sandbox(self):
        syn = Synthetic(self)
        evil = syn.content + b"\0"
        fd = sealed_memfd(evil, sum(getattr(fcntl, n) for n in SEAL_NAMES))
        self.addCleanup(os.close, fd)
        exe = launcher._mint_executable(fd, sha(syn.content), len(evil), syn.version)
        with tempfile.TemporaryDirectory() as tmp, \
                launcher.synthetic_fixture(Path(tmp) / "fx", {"a.txt": b"x"}) as fx:
            boundary = self.boundary(exe, fx)
            result = subprocess.run(boundary.command(), pass_fds=boundary.pass_fds(),
                                    capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 97)

    def test_argv_has_no_network_no_host_binds_and_bounded_tmpfs(self):
        _, exe, _, boundary = self.with_boundary()
        args = boundary.args
        for flag in ("--share-net", "--bind", "--dev-bind", "--as-pid-1"):
            self.assertNotIn(flag, args)
        for flag in ("--unshare-all", "--disable-userns", "--cap-drop", "--seccomp", "--clearenv"):
            self.assertIn(flag, args)
        at = args.index("/agent")
        self.assertEqual(args[at - 3:at], ("--size", str(delivery.page_aligned(exe.size)), "--tmpfs"))
        self.assertIn("/agent/claude", args)
        self.assertEqual(args[args.index("--remount-ro", args.index("/agent/claude")) + 1], "/agent")
        self.assertIn(str(boundary.limits.home_bytes), args)
        host_sources = [args[i + 1] for i, a in enumerate(args) if a == "--ro-bind"]
        self.assertEqual(sorted(set(host_sources)), ["/lib", "/lib64", "/usr"])

    def test_layout_inside_the_sandbox(self):
        _, exe, fx, boundary = self.with_boundary()
        probe = r'''
import errno, json, os, socket
out = {"fds": sorted(os.listdir("/proc/self/fd")), "env": dict(os.environ), "cwd": os.getcwd()}
def tries(path):
    try:
        open(path, "ab").close()
        return "ok"
    except OSError as e:
        return errno.errorcode[e.errno]
out["agent_dir"] = tries("/agent/claude")
out["agent_new"] = tries("/agent/new")
out["home"] = tries("/home/agent/x")
out["config"] = os.path.isdir("/home/agent/.config/claude")
out["tmpdir"] = os.path.isdir("/home/agent/tmp")
out["nics"] = sorted(l.split(":")[0].strip() for l in open("/proc/net/dev").read().splitlines()[2:])
out["agent_mode"] = oct(os.stat("/agent/claude").st_mode & 0o777)
out["agent_ro"] = any(l.split()[4] == "/agent" and "ro" in l.split()[5].split(",")
                      for l in open("/proc/self/mountinfo").read().splitlines())
print(json.dumps(out))
'''
        result = self.run_boundary(boundary, [launcher.PYTHON, "-I", "-B", "-c", probe])
        self.assertEqual(result.returncode, 0, result.stderr)
        got = json.loads(result.stdout)
        self.assertEqual(got["cwd"], "/atlas")
        self.assertIn(got["agent_dir"], ("EACCES", "EROFS"))
        self.assertTrue(got["agent_ro"])
        self.assertEqual(got["agent_new"], "EROFS")
        self.assertEqual(got["home"], "ok")
        self.assertTrue(got["config"] and got["tmpdir"])
        self.assertEqual(got["nics"], ["lo"])
        self.assertEqual(got["agent_mode"], "0o500")

    def test_nothing_persists_on_the_host(self):
        _, exe, fx, boundary = self.with_boundary()
        self.assertFalse(Path("/home/agent").exists())
        self.run_boundary(boundary, [launcher.PYTHON, "-I", "-B", "-c",
                                     "open('/home/agent/leak','w').write('x')"])
        self.assertFalse(Path("/home/agent").exists())

    def test_pass_fds_rewinds_the_executable_and_the_filter(self):
        _, exe, fx, boundary = self.with_boundary()
        for _ in range(2):  # bwrap reads --file from the current offset
            os.lseek(exe.fd, 0, os.SEEK_END)
            self.assertIn(exe.fd, boundary.pass_fds())
            self.assertEqual(os.lseek(exe.fd, 0, os.SEEK_CUR), 0)
            result = subprocess.run(boundary.command(), pass_fds=boundary.pass_fds(),
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_launches_are_recorded_with_the_agent_profile(self):
        _, exe, fx, boundary = self.with_boundary()
        with launcher.recording() as entries:
            boundary.command()
        self.assertEqual([e["profile"] for e in entries], ["agent:preflight"])
        self.assertEqual(len(entries[0]["digest"]), 64)
        launcher.adopt(entries)

    def test_digest_depends_on_the_closed_inputs(self):
        _, exe, fx, boundary = self.with_boundary()
        other = self.boundary(exe, fx, preflight="help")
        self.assertNotEqual(boundary.digest(), other.digest())
        lie = launcher._mint_executable(exe.fd, "0" * 64, exe.size, exe.version)
        self.assertNotEqual(boundary.digest(), self.boundary(lie, fx).digest())
        self.assertEqual(boundary.digest(), self.boundary(exe, fx).digest())


class RunPreflightTests(unittest.TestCase):
    def prepared(self, **limits):
        syn = Synthetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fctx = launcher.synthetic_fixture(Path(tmp.name) / "fx", {"a.txt": b"x"})
        fx = fctx.__enter__()
        self.addCleanup(fctx.__exit__, None, None, None)
        dctx = delivered(syn)
        exe = dctx.__enter__()
        self.addCleanup(dctx.__exit__, None, None, None)
        return launcher.agent(fixture=fx, executable=exe, preflight="version",
                              limits=launcher.AgentLimits(**limits))

    def test_runs_and_reports_the_enforced_limits(self):
        result = launcher.run_preflight(self.prepared())
        self.assertEqual(result["returncode"], 0)
        self.assertTrue(result["stdout"].startswith("Python 3."))
        self.assertEqual((result["timed_out"], result["output_truncated"]), (False, False))
        self.assertEqual(result["limits_enforced"], ["memory_bytes", "output_bytes", "timeout_s", "processes",
                                                     "memory_aggregate", "swap", "cpu"])
        self.assertEqual(result["limits_not_enforced"], [])
        self.assertFalse(result["scope"]["residual"])

    def test_bwrap_gets_a_clean_environment(self):
        with unittest.mock.patch.dict(os.environ, {"LD_PRELOAD": "/nonexistent.so", "EVIL": "1"}):
            result = launcher.run_preflight(self.prepared())
        self.assertEqual((result["returncode"], result["stderr"]), (0, ""))

    def test_output_is_capped_and_the_group_is_killed(self):
        boundary = self.prepared(output_bytes=1024)
        argv = list(boundary.args) + ["--", launcher.PYTHON, "-I", "-B", "-c",
                                       "import sys\nwhile True: sys.stdout.write('x' * 4096); sys.stdout.flush()"]
        result = launcher.run_argv(argv, boundary.pass_fds(), boundary.limits)
        self.assertTrue(result["output_truncated"])
        self.assertLessEqual(len(result["stdout"]) + len(result["stderr"]), 1024)

    def test_timeout_kills_the_whole_group(self):
        boundary = self.prepared(timeout_s=1)
        argv = list(boundary.args) + ["--", launcher.PYTHON, "-I", "-B", "-c", "import time; time.sleep(60)"]
        started = time.monotonic()
        result = launcher.run_argv(argv, boundary.pass_fds(), boundary.limits)
        self.assertTrue(result["timed_out"])
        self.assertLess(time.monotonic() - started, 15)

    def test_memory_limit_is_applied(self):
        boundary = self.prepared(memory_bytes=launcher.AGENT_LIMIT_MIN_MEMORY)
        argv = list(boundary.args) + ["--", launcher.PYTHON, "-I", "-B", "-c",
                                       "x = bytearray(512 * 1024 * 1024); print('allocated')"]
        result = launcher.run_argv(argv, boundary.pass_fds(), boundary.limits)
        self.assertNotIn("allocated", result["stdout"])

    def test_only_agent_boundaries_run(self):
        with self.assertRaises(PermissionError):
            launcher.run_preflight("not a boundary")


class ManifestFileTests(unittest.TestCase):
    """The pinned manifest is data: loading it never reads or runs the real binary."""

    def test_pinned_manifest_is_well_formed(self):
        manifest = delivery.load_manifest()
        entry = delivery._entry(manifest, "2.1.352")
        self.assertEqual(len(entry["sha256"]), 64)
        self.assertLessEqual(entry["size"], launcher.MAX_AGENT_BYTES)
        self.assertIn("/usr/lib/x86_64-linux-gnu/libc.so.6", entry["dependencies"])

    def test_unlisted_version_is_blocked_before_any_read(self):
        before = fds()
        with self.assertRaises(delivery.DeliveryError):
            with delivery.delivered("/nonexistent/claude", "2.1.353"):
                pass
        self.assertEqual(fds(), before)

    def test_adopt_accepts_only_closed_profiles(self):
        good = {"profile": "agent:preflight", "digest": "a" * 64}
        launcher.adopt([good])
        for bad in ("agent:run", "agent:", "agent", "production2"):
            with self.assertRaises(ValueError):
                launcher.adopt([{"profile": bad, "digest": "a" * 64}])


if __name__ == "__main__":
    unittest.main()
