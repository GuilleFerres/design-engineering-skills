from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_fail_closed as fail_closed


def bwrap_ready():
    return sys.platform == "linux" and fail_closed.startup.startup_probe()["startup"] == "observed_success"


class LaunchTests(unittest.TestCase):
    def test_launch_classification_with_real_processes(self):
        self.assertTrue(fail_closed.classify(["/nonexistent-des-binary"])["blocked"])
        self.assertTrue(fail_closed.classify(["/bin/false"])["blocked"])
        self.assertFalse(fail_closed.classify(["/bin/true"])["blocked"])

    def test_reason_must_match_scenario(self):
        wrong = {"blocked": True, "reason": "launcher_exit_1", "stderr": b"something else"}
        for name in fail_closed.SCENARIOS:
            with self.subTest(scenario=name):
                self.assertFalse(fail_closed.EXPECTED_REASON[name](wrong))

    def test_success_never_authorizes(self):
        checks = {"control_payload_ran": True, **{n + "_blocked": True for n in fail_closed.SCENARIOS}}
        with patch.object(fail_closed.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(fail_closed, "run", return_value=(checks, {})):
            report = fail_closed.probe()
        self.assertEqual(report["fail_closed"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_startup_no_longer_claims_fail_closed(self):
        import trial_bwrap_backend as backend
        self.assertNotIn("fail_closed", backend.COVERAGE["startup"])


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup required")
class RealFailClosedTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = fail_closed.probe()
        self.assertEqual(report["fail_closed"], "observed_success", report)

    def test_each_failure_leaves_no_marker(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                fail_closed.launcher.synthetic_fixture(Path(directory) / "atlas", {"f": b"x"}) as fixture:
            for name in fail_closed.SCENARIOS:
                with self.subTest(scenario=name):
                    outcome, ran = fail_closed.scenario(name, Path(directory), fixture)
                    self.assertTrue(outcome["blocked"])
                    self.assertFalse(ran)
                    self.assertFalse((Path(directory) / ("marker-" + name) / "ran").exists())

    def test_marker_detects_a_payload_that_ran(self):
        # Negative control: the same launch without the invalid mount runs the
        # payload, and the marker records it.
        with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                fail_closed.launcher.synthetic_fixture(Path(directory) / "atlas", {"f": b"x"}) as fixture:
            marker = Path(directory) / "marker"
            marker.mkdir(mode=0o700)
            outcome = fail_closed.launch(fail_closed.boundary(fixture, marker))
            self.assertFalse(outcome["blocked"])
            self.assertTrue((marker / "ran").exists())


if __name__ == "__main__":
    unittest.main()
