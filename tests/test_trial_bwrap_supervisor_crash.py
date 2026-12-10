import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_supervisor_crash as crash

CHECKS = ("crash_point_reached", "supervisor_killed", "sandbox_terminated", "single_trial",
          "lock_released", "partial_unsealed_after_crash", "partial_output_preserved",
          "storage_consistent", "no_false_completion", "recovery_verified")


def bwrap_ready():
    return sys.platform == "linux" and crash.startup.startup_probe()["startup"] == "observed_success"


def survivors():
    out = subprocess.run(["pgrep", "-f", "^sleep 6[01]$"], capture_output=True, text=True)
    return out.stdout.split()


class ReportTests(unittest.TestCase):
    def probe_with(self, checks):
        with patch.object(crash.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(crash, "run", return_value=(checks, {})):
            return crash.probe()

    def test_success_never_authorizes(self):
        report = self.probe_with(dict.fromkeys(CHECKS, True))
        self.assertEqual(report["supervisor_crash"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_any_false_check_fails(self):
        for name in CHECKS:
            with self.subTest(check=name):
                checks = dict.fromkeys(CHECKS, True)
                checks[name] = False
                self.assertEqual(self.probe_with(checks)["supervisor_crash"], "failed")

    def test_empty_checks_fail(self):
        self.assertEqual(self.probe_with({})["supervisor_crash"], "failed")


class LaunchTests(unittest.TestCase):
    def launches(self):
        """Production and AsPid1-control launches for the same fixture and info fd."""
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        with crash.life.private_fixture("des-supervisor-crash-test-") as fixture:
            production = crash.launch_factory(fixture, crash.PAYLOAD)(w)
            control = crash.launch_factory(fixture, crash.PAYLOAD, as_pid_1=True)(w)
        return production, control, w

    def test_supervisor_launch_is_production(self):
        from test_trial_bwrap_lifecycle import assert_production_launch
        production, _, w = self.launches()
        assert_production_launch(self, production, w, [crash.PAYLOAD])

    def test_as_pid_1_control_is_typed_experimental_variant(self):
        production, control, _ = self.launches()
        self.assertEqual(control.profile, "experimental:as_pid_1")
        # Only --as-pid-1 differs; same descriptors.
        self.assertEqual(control.argv[:len(production.argv)-6].count("--as-pid-1"), 1)
        cut = control.argv.index("--as-pid-1")
        self.assertEqual(control.argv[:cut] + control.argv[cut+1:], production.argv)
        self.assertEqual(control.pass_fds, production.pass_fds)

    def test_supervisor_builds_launch_through_launcher(self):
        # The supervisor process builds its own fixture and Boundary (memfds
        # are per process) and never assembles Bubblewrap arguments itself.
        self.assertIn("crash.launch_factory(fixture, payload, as_pid_1)", crash.SUPERVISOR)
        self.assertIn("launcher.synthetic_fixture(", crash.SUPERVISOR)
        for raw in ("--cap-drop", "--info-fd", "probe_command", "--as-pid-1"):
            self.assertNotIn(raw, crash.SUPERVISOR)


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup required")
class RealCrashTests(unittest.TestCase):
    def test_sandbox_dies_with_supervisor(self):
        report = crash.probe()
        self.assertEqual(report["supervisor_crash"], "observed_success", report)
        self.assertEqual(set(report["checks"]), set(CHECKS))
        self.assertEqual(survivors(), [])

    def test_as_pid_1_regression_detected(self):
        # Negative control: an exec'd PID 1 outlives the supervisor. The probe
        # must report it and still kill the survivors it pinned.
        # The control is the typed experimental variant AsPid1.
        with tempfile.TemporaryDirectory(prefix="des-supervisor-crash-test-", dir="/tmp") as directory:
            base = Path(directory)
            (base / "store").mkdir(mode=0o700)
            (base / "backup").mkdir(mode=0o700)
            checks, _ = crash.run(base / "store", base / "backup", as_pid_1=True)
        self.assertTrue(checks["crash_point_reached"])
        self.assertTrue(checks["supervisor_killed"])
        self.assertFalse(checks["sandbox_terminated"])
        self.assertEqual(survivors(), [])

    def test_in_memory_capture_loses_partial_output(self):
        # Negative control: without the write-through sink the marker is lost.
        old = "ResourcePolicy(30, 4096), sink)"
        self.assertIn(old, crash.SUPERVISOR)
        with patch.object(crash, "SUPERVISOR", crash.SUPERVISOR.replace(old, "ResourcePolicy(30, 4096))")):
            report = crash.probe()
        self.assertTrue(report["checks"]["sandbox_terminated"])
        self.assertFalse(report["checks"]["partial_output_preserved"])
        self.assertEqual(report["supervisor_crash"], "failed")
        self.assertEqual(survivors(), [])


if __name__ == "__main__":
    unittest.main()
