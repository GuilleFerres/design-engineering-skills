import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_bind_mounts as binds

MOUNTED = [name for name in binds.SCENARIOS if name != "control"]


def bwrap_ready():
    return sys.platform == "linux" and binds.startup.startup_probe()["startup"] == "observed_success"


class DecodeTests(unittest.TestCase):
    def result(self, report, code=0, stderr=b""):
        return subprocess.CompletedProcess([], code, json.dumps(report).encode(), stderr)

    def test_expected_reports(self):
        self.assertTrue(binds.decode("control", self.result(
            {"outcome": "accepted", "same_device": True, "distinct_mount": False})))
        self.assertTrue(binds.decode("nested_directory", self.result(
            {"outcome": "rejected", "reason": "Fixture identity or mount changed",
             "same_device": True, "distinct_mount": True})))

    def test_wrong_outcome_or_evidence_fails(self):
        for report in ({"outcome": "accepted", "same_device": True, "distinct_mount": True},
                       {"outcome": "rejected", "reason": "other", "same_device": True, "distinct_mount": True},
                       {"outcome": "rejected", "reason": "Fixture identity or mount changed",
                        "same_device": False, "distinct_mount": True},
                       {"outcome": "rejected", "reason": "Fixture identity or mount changed",
                        "same_device": True, "distinct_mount": False}):
            with self.subTest(report=report):
                self.assertFalse(binds.decode("nested_directory", self.result(report)))

    def test_invalid_runs_rejected(self):
        good = {"outcome": "accepted", "same_device": True, "distinct_mount": False}
        for result in (self.result(good, code=1), self.result(good, stderr=b"x"),
                       self.result({"outcome": "maybe"})):
            with self.subTest(result=result), self.assertRaises(ValueError):
                binds.decode("control", result)

    def test_success_never_authorizes(self):
        checks = dict.fromkeys([*binds.SCENARIOS, "host_files_unchanged"], True)
        with patch.object(binds.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(binds, "run", return_value=checks):
            report = binds.probe()
        self.assertEqual(report["bind_mounts"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_missing_scenario_fails(self):
        checks = dict.fromkeys(["control", "host_files_unchanged"], True)
        with patch.object(binds.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(binds, "run", return_value=checks):
            self.assertEqual(binds.probe()["bind_mounts"], "failed")


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup required")
class RealBindMountTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = binds.probe()
        self.assertEqual(report["bind_mounts"], "observed_success", report)

    def test_disabled_mount_check_is_detected(self):
        # Negative control: an anchor copy whose mount identity is constant
        # must accept the bind mounts, so every mounted scenario fails.
        with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
            scripts = Path(scratch) / "scripts"
            shutil.copytree(binds.SCRIPTS, scripts,
                            ignore=shutil.ignore_patterns("__pycache__"))
            path = scripts / "trial_bwrap_anchor.py"
            source = path.read_text()
            marker = 'def mount_id(fd):\n'
            self.assertIn(marker, source)
            path.write_text(source.replace(marker, marker + '    return 1\n', 1))
            with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                    patch.object(binds, "SCRIPTS", scripts):
                checks = binds.run(Path(directory))
        self.assertTrue(checks["control"])
        self.assertTrue(checks["host_files_unchanged"])
        for name in MOUNTED:
            with self.subTest(scenario=name):
                self.assertFalse(checks[name])


if __name__ == "__main__":
    unittest.main()
