from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_supervisor_signals as signals


def bwrap_ready():
    return sys.platform == "linux" and signals.startup.startup_probe()["startup"] == "observed_success"


def survivors():
    out = subprocess.run(["pgrep", "-f", "^sleep 6[01]$"], capture_output=True, text=True)
    return out.stdout.split()


class ReportTests(unittest.TestCase):
    def probe_with(self, checks):
        with patch.object(signals.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(signals, "run", return_value=(checks, {})):
            return signals.probe()

    def test_success_never_authorizes(self):
        names = {name[len("sigterm_"):] for name in signals.expected_checks() if name.startswith("sigterm_")}
        report = self.probe_with(dict.fromkeys(names, True))
        self.assertEqual(report["supervisor_signals"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_any_false_check_fails(self):
        names = {name[len("sigterm_"):] for name in signals.expected_checks() if name.startswith("sigterm_")}
        for name in names:
            with self.subTest(check=name):
                checks = dict.fromkeys(names, True)
                checks[name] = False
                self.assertEqual(self.probe_with(checks)["supervisor_signals"], "failed")


class LaunchTests(unittest.TestCase):
    def test_supervisor_launch_is_production(self):
        # Same launch factory as the crash probe, never the AsPid1 control;
        # its production profile is asserted in test_trial_bwrap_supervisor_crash.
        self.assertIn("crash.launch_factory(fixture, payload)", signals.SUPERVISOR)
        self.assertIn("launcher.synthetic_fixture(", signals.SUPERVISOR)
        for raw in ("--cap-drop", "--info-fd", "probe_command", "as_pid_1", "experiments"):
            self.assertNotIn(raw, signals.SUPERVISOR)


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup not available")
class RealSignalTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = signals.probe()
        self.assertEqual(report["supervisor_signals"], "observed_success", report)
        self.assertEqual(survivors(), [])

    def test_default_sigterm_is_a_crash_not_a_clean_stop(self):
        # Negative control: without the handler SIGTERM kills the supervisor
        # outright. The sandbox still dies with its parent and the streamed
        # bytes survive, but no checkpoint covers them.
        with tempfile.TemporaryDirectory(prefix="des-supervisor-signals-test-", dir="/tmp") as directory:
            root = Path(directory) / "store"
            root.mkdir(mode=0o700)
            checks, observed = signals.run(root, "sigterm", handle_term=False)
        self.assertEqual(observed["returncode"], -15)
        self.assertTrue(checks["sandbox_terminated"])
        self.assertTrue(checks["partial_output_preserved"])
        self.assertFalse(checks["capture_stopped_interrupted"])
        self.assertFalse(checks["incomplete_checkpoint"])
        self.assertEqual(observed["checkpoint"], "allocated")
        self.assertEqual(survivors(), [])


if __name__ == "__main__":
    unittest.main()
