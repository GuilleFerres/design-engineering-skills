import hashlib
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_anchor_mount as anchored
import trial_bwrap_launcher as launcher
import trial_bwrap_lifecycle as life


def recorder(result, seen):
    """Replacement for _capture_fixed: build the launch for a real info
    descriptor while the probe's fixture is alive, stream the result."""
    def capture(factory, policy=None, sink=None):
        r, w = os.pipe()
        try:
            seen.append((factory(w), w, policy))
        finally:
            os.close(r)
            os.close(w)
        if sink is not None:
            for stream in ("stdout", "stderr"):
                sink[stream].write(result.get(stream, b""))
                sink[stream].flush()
        return result
    return capture


def assert_production_launch(test, launch, info_fd, payload_args):
    """The launch is a production Boundary: full base, sealed fixture,
    seccomp, the capture's --info-fd and the closing bootstrap."""
    test.assertIs(type(launch), life.Launch)
    test.assertEqual(launch.profile, "production")
    argv = launch.argv
    options = argv[:argv.index("--")]
    for flag in ("--unshare-all", "--disable-userns", "--die-with-parent", "--new-session",
                 "--clearenv", "--remount-ro"):
        test.assertIn(flag, options)
    test.assertEqual(options[options.index("--cap-drop")+1], "ALL")
    test.assertEqual(options[options.index("--info-fd")+1], str(info_fd))
    test.assertIn("/atlas", options)
    test.assertNotIn("--as-pid-1", options)
    test.assertNotIn("--share-net", options)
    seccomp_fd = int(options[options.index("--seccomp")+1])
    test.assertEqual(argv[len(options):len(options)+6],
                     ["--", launcher.PYTHON, "-I", "-B", "-c", anchored.BOOTSTRAP])
    test.assertEqual(argv[len(options)+6:], list(payload_args))
    test.assertIn(info_fd, launch.pass_fds)
    test.assertIn(seccomp_fd, launch.pass_fds)
    # Sealed fixture descriptors travel too.
    test.assertGreater(len(launch.pass_fds), 2)


class LifecycleTests(unittest.TestCase):
    def example(self, mode):
        out = b"WORKLOAD_READY\n"
        if mode == "normal":
            out += b"NORMAL_DONE\n"
        else:
            out += b"CHILD_READY\nGRANDCHILD_READY\n"
            out += b"ORPHAN_READY\n" if mode == "orphan" else b"TREE_READY\n"
        err = b""
        reason = "timeout" if mode == "timeout" else "output_limit" if mode.endswith("_limit") else None
        stream = mode.split("_")[0] if mode.endswith("_limit") else None
        if stream == "stdout":
            out += b"x" * (life.LIMIT-len(out))
        elif stream == "stderr":
            err = b"x" * (life.LIMIT-len(out))
        return dict(reason=reason, returncode=-9 if reason else 0,
                    launcher_reaped=True, launcher_killed=False,
                    pid1_identified=True, pid1_signal_sent=bool(reason), pid1_exit_observed=True,
                    both_pipes_eof=True, overflow_stream=stream, stdout=out,
                    stderr=err, retained_bytes=len(out)+len(err), elapsed_seconds=1)

    def test_fixed_command(self):
        seen = []
        with patch.object(life, "_capture_fixed", side_effect=recorder(self.example("timeout"), seen)):
            life.capture("timeout", "pid:synthetic")
        launch, info_fd, _ = seen[0]
        assert_production_launch(self, launch, info_fd, [life.PAYLOAD, "timeout", "pid:synthetic"])
        with self.assertRaises(ValueError):
            life.probe_command(None, "arbitrary", "synthetic")
        with patch.object(life, "_capture_fixed") as capture, self.assertRaises(ValueError):
            life.capture("arbitrary", "synthetic")
        capture.assert_not_called()

    def test_launch_must_derive_from_boundary(self):
        with life.private_fixture("des-lifecycle-test-") as fixture:
            boundary = launcher.production(fixture=fixture, info_fd=9)
            with self.assertRaises(ValueError):
                life.launch(boundary, ["/bin/true"])
            with self.assertRaises(ValueError):
                life.launch(launcher.production(fixture=fixture), list(boundary.args) + ["--", "/bin/true"])
            launch = life.launch(boundary, boundary.python("pass"))
        self.assertEqual(launch.profile, "production")

    def test_capture_requires_launch_with_info_fd(self):
        # Free argv (the old factory shape) and launches that do not pass the
        # capture's --info-fd are refused before any process starts.
        with patch.object(life.subprocess, "Popen") as popen:
            for factory in (lambda fd: ["/bin/true"],
                            lambda fd: life.Launch(["/bin/true"], (), None)):
                with self.assertRaises(ValueError):
                    life._capture_fixed(factory)
        popen.assert_not_called()

    def test_expected_scenarios(self):
        for mode in life.SCENARIOS:
            with self.subTest(mode=mode):
                self.assertTrue(all(life.assess(mode, self.example(mode)).values()))

    def test_missing_descendant_marker_blocks(self):
        result = self.example("timeout")
        result["stdout"] = result["stdout"].replace(b"GRANDCHILD_READY\n", b"")
        self.assertFalse(life.assess("timeout", result)["readiness_observed"])

    def test_timeout_without_kill_blocks(self):
        result = self.example("timeout")
        result["pid1_signal_sent"] = False
        self.assertFalse(life.assess("timeout", result)["expected_stop"])

    def test_eof_and_reap_required(self):
        result = self.example("orphan")
        result.update(both_pipes_eof=False, launcher_reaped=False)
        checks = life.assess("orphan", result)
        self.assertFalse(checks["both_pipes_eof"])
        self.assertFalse(checks["launcher_reaped"])

    def test_wrong_stream_blocks(self):
        result = self.example("stderr_limit")
        result["overflow_stream"] = "stdout"
        self.assertFalse(life.assess("stderr_limit", result)["expected_stop"])

    def test_combined_limit_required(self):
        result = self.example("stdout_limit")
        result["stderr"] = b"extra"
        result["retained_bytes"] += 5
        self.assertFalse(life.assess("stdout_limit", result)["bounded_capture"])

    def test_elapsed_limit(self):
        result = self.example("timeout")
        result["elapsed_seconds"] = life.TIMEOUT + 2*life.CLEANUP
        self.assertFalse(life.assess("timeout", result)["bounded_elapsed"])

    def test_startup_failure_blocks(self):
        with patch.object(life.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(life, "capture") as capture:
            report = life.lifecycle_probe()
        capture.assert_not_called()
        self.assertEqual(report["lifecycle"], "not_verified")

    def test_success_never_authorizes(self):
        with patch.object(life.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(life, "capture", side_effect=lambda mode, ns: self.example(mode)):
            report = life.lifecycle_probe()
        self.assertEqual(report["lifecycle"], "observed_success")
        self.assertEqual(len(report["checks"]), 45)
        self.assertFalse(report["boundary_verified"])
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["observations"]["normal"]["stdout_sha256"],
                         hashlib.sha256(self.example("normal")["stdout"]).hexdigest())

    def test_failed_cleanup_stops_sequence(self):
        result = self.example("normal")
        result["both_pipes_eof"] = False
        with patch.object(life.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(life, "capture", return_value=result) as capture:
            report = life.lifecycle_probe()
        capture.assert_called_once()
        self.assertEqual(report["lifecycle"], "failed")
        self.assertFalse(report["execution_allowed"])

    def test_namespace_exit_required(self):
        result = self.example("timeout")
        result["pid1_exit_observed"] = False
        self.assertFalse(life.assess("timeout", result)["namespace_init_exited"])

    def test_launcher_fallback_not_success(self):
        result = self.example("timeout")
        result["launcher_killed"] = True
        self.assertFalse(life.assess("timeout", result)["no_launcher_kill_fallback"])

    def test_identity_rejects_host_pid(self):
        r, w = os.pipe()
        try:
            os.write(w, ('{"child-pid": %d}' % os.getpid()).encode())
            os.close(w)
            w = None
            from unittest.mock import Mock
            with patch.object(life.os, "pidfd_open") as open_fd:
                with self.assertRaises(ValueError):
                    life.identify_pid1(Mock(pid=123), r, life.time.monotonic()+1)
                open_fd.assert_not_called()
        finally:
            os.close(r)
            if w is not None:
                os.close(w)

    def test_cancel_uses_pidfd_only(self):
        with patch.object(life.signal, "pidfd_send_signal") as send:
            life.cancel_pid1(42)
        send.assert_called_once_with(42, signal.SIGKILL)

    def test_capture_real_bounded_subprocess(self):
        # Exercise the actual selector and pidfd on our own fixed child.
        command = [sys.executable, "-c", "import os,time; os.read(0,1); os.write(2,b'x'*8192); time.sleep(3)"]
        with patch.object(life, "identify_pid1", side_effect=lambda proc, fd, deadline: os.pidfd_open(proc.pid)):
            result = life._capture_fixed(lambda fd: life.Launch(command, (fd,), None))
        self.assertEqual(result["reason"], "output_limit")
        self.assertEqual(result["overflow_stream"], "stderr")
        self.assertEqual(result["retained_bytes"], life.LIMIT)
        self.assertTrue(result["launcher_reaped"])
        self.assertTrue(result["both_pipes_eof"])
        self.assertTrue(result["pid1_exit_observed"])
        self.assertTrue(result["pid1_signal_sent"])


class StreamRetainedTests(unittest.TestCase):
    def budget(self, limit=8):
        return life.CaptureBudget(life.ResourcePolicy(4.0, limit))

    def feed(self, budget, sink, name, chunk):
        before = len(budget.buffers[name])
        budget.feed(name, chunk)
        life._stream_retained(budget, sink, name, before)

    def test_writes_exactly_retained_bytes(self):
        import io
        budget, sink = self.budget(), {"stdout": io.BytesIO(), "stderr": io.BytesIO()}
        self.feed(budget, sink, "stdout", b"abcde")
        self.feed(budget, sink, "stderr", b"12")
        self.feed(budget, sink, "stdout", b"fghij")
        self.assertEqual(sink["stdout"].getvalue(), b"abcdef")
        self.assertEqual(sink["stderr"].getvalue(), b"12")
        self.assertEqual(budget.reason, "output_limit")

    def test_write_failure_stops_capture(self):
        import io
        class Broken(io.BytesIO):
            def write(self, data):
                raise OSError("disk full")
        budget, sink = self.budget(), {"stdout": Broken(), "stderr": io.BytesIO()}
        self.feed(budget, sink, "stdout", b"abc")
        self.assertEqual(budget.reason, "evidence_write_failed")
        self.feed(budget, sink, "stderr", b"x")
        self.assertEqual(sink["stderr"].getvalue(), b"")

    def test_sink_requires_both_streams(self):
        with self.assertRaises(ValueError):
            life._capture_fixed(lambda fd: ["/bin/false"], sink={"stdout": None})
