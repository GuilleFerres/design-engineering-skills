from pathlib import Path
import subprocess
import sys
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
        old = '"--cap-drop", "ALL", "--info-fd"'
        self.assertIn(old, crash.SUPERVISOR)
        with patch.object(crash, "SUPERVISOR", crash.SUPERVISOR.replace(
                old, '"--cap-drop", "ALL", "--as-pid-1", "--info-fd"')):
            report = crash.probe()
        self.assertFalse(report["checks"]["sandbox_terminated"])
        self.assertEqual(report["supervisor_crash"], "failed")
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
