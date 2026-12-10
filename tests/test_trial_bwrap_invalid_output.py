from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_invalid_output as invalid


def bwrap_ready():
    return sys.platform == "linux" and invalid.startup.startup_probe()["startup"] == "observed_success"


class ReportTests(unittest.TestCase):
    def probe_with(self, checks):
        with patch.object(invalid.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(invalid, "run", return_value=(checks, {})):
            return invalid.probe()

    def test_success_never_authorizes(self):
        report = self.probe_with(dict.fromkeys(invalid.expected_checks(), True))
        self.assertEqual(report["invalid_output"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_any_false_or_missing_check_fails(self):
        for name in invalid.expected_checks():
            with self.subTest(check=name):
                checks = dict.fromkeys(invalid.expected_checks(), True)
                checks[name] = False
                self.assertEqual(self.probe_with(checks)["invalid_output"], "failed")
                del checks[name]
                self.assertEqual(self.probe_with(checks)["invalid_output"], "failed")

    def test_unknown_case_rejected(self):
        with self.assertRaises(ValueError):
            invalid.command(None, "other")

    def test_launch_is_production(self):
        # The counter control (MAX_CALLS=None) changes only the policy, never
        # the launch: both runs use the same production Boundary.
        from test_trial_bwrap_lifecycle import assert_production_launch, recorder
        for max_calls in (invalid.MAX_CALLS, None):
            with self.subTest(max_calls=max_calls), \
                    tempfile.TemporaryDirectory(prefix="des-invalid-output-test-", dir="/tmp") as directory:
                root = Path(directory) / "store"
                root.mkdir(mode=0o700)
                seen = []
                with patch.object(invalid, "MAX_CALLS", max_calls), \
                        patch.object(invalid.life, "_capture_fixed", side_effect=recorder({"reason": None}, seen)):
                    invalid.run_case(root, "not_json")
                launch, info_fd, policy = seen[0]
                assert_production_launch(self, launch, info_fd,
                                         [invalid.PAYLOAD, "not_json", str(invalid.LATE_DELAY)])
                self.assertEqual(policy.max_calls, max_calls)


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup not available")
class RealInvalidOutputTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = invalid.probe()
        self.assertEqual(report["invalid_output"], "observed_success", report)
        self.assertEqual(invalid.survivors(), set())

    def test_without_stream_validation_invalid_output_runs_on(self):
        # Negative control: the same not_json case with the counter disabled
        # is not stopped, delivers the late marker and fails the assessment.
        before = invalid.survivors()
        with tempfile.TemporaryDirectory(prefix="des-invalid-output-test-", dir="/tmp") as directory:
            root = Path(directory) / "store"
            root.mkdir(mode=0o700)
            with patch.object(invalid, "MAX_CALLS", None):
                result, stored, report = invalid.run_case(root, "not_json")
        self.assertIsNone(result["reason"])
        self.assertIn(invalid.LATE, result["stdout"])
        checks = invalid.assess_case("not_json", result, stored, report, before)
        self.assertFalse(checks["expected_stop"])
        self.assertFalse(checks["stopped_before_late_output"])
        self.assertFalse(checks["blocked_checkpoint"])


if __name__ == "__main__":
    unittest.main()
