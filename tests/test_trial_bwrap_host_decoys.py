import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_host_decoys as decoys_probe
import trial_bwrap_experiments as experiments


def bind(source, dest, mode):
    return experiments.HostBinds((experiments.HostBind(source, dest, mode),))


def bwrap_ready():
    return (sys.platform == "linux" and Path.home().is_dir()
            and Path(f"/run/user/{os.getuid()}").is_dir()
            and decoys_probe.startup.startup_probe()["startup"] == "observed_success")


def leftovers():
    return (list(Path.home().glob("des-decoy-*"))
            + list(Path(f"/run/user/{os.getuid()}").glob("des-decoy-*")))


class ReportTests(unittest.TestCase):
    def result(self, checks=None, code=0, stderr=b""):
        payload = dict.fromkeys(decoys_probe.CHILD, True) if checks is None else checks
        return subprocess.CompletedProcess([], code, json.dumps(payload).encode(), stderr)

    def test_invalid_reports_rejected(self):
        for result in (self.result({}), self.result(dict.fromkeys(decoys_probe.CHILD, 1)),
                       self.result(code=1), self.result(stderr=b"x")):
            with self.subTest(result=result), self.assertRaises(ValueError):
                decoys_probe.decode(result)

    def test_success_never_authorizes(self):
        with patch.object(decoys_probe.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(decoys_probe, "run", return_value=dict.fromkeys(decoys_probe.EXPECTED, True)):
            report = decoys_probe.probe()
        self.assertEqual(report["host_decoys"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_any_false_check_fails(self):
        for name in decoys_probe.EXPECTED:
            with self.subTest(check=name):
                checks = dict.fromkeys(decoys_probe.EXPECTED, True)
                checks[name] = False
                with patch.object(decoys_probe.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                        patch.object(decoys_probe, "run", return_value=checks):
                    self.assertEqual(decoys_probe.probe()["host_decoys"], "failed")


@unittest.skipUnless(bwrap_ready(), "Bubblewrap, real HOME and /run/user required")
class RealDecoyTests(unittest.TestCase):
    def tearDown(self):
        self.assertEqual(leftovers(), [])

    def test_probe_observed_success(self):
        report = decoys_probe.probe()
        self.assertEqual(report["host_decoys"], "observed_success", report)

    def test_decoys_removed_after_failure(self):
        with self.assertRaises(RuntimeError):
            with decoys_probe.Decoys():
                raise RuntimeError("abort")

    def test_home_mount_detected(self):
        # Negative control: the review showed wide mounts used to pass.
        home = str(Path.home())
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            checks = decoys_probe.run(Path(directory), [bind(home, home, "ro")])
        self.assertFalse(checks["home_decoy_unreadable"])
        self.assertFalse(checks["home_traversal_unreadable"])
        self.assertFalse(checks["real_home_absent"])
        self.assertTrue(checks["home_decoy_unchanged"])

    def test_run_user_mount_detected(self):
        run_user = f"/run/user/{os.getuid()}"
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            checks = decoys_probe.run(Path(directory), [bind(run_user, run_user, "rw")])
        self.assertFalse(checks["run_socket_unreachable"])
        self.assertFalse(checks["run_dir_absent"])
        self.assertFalse(checks["listener_received_nothing"])


if __name__ == "__main__":
    unittest.main()
