from pathlib import Path
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import trial_bwrap_abrupt as abrupt


class AbruptTests(unittest.TestCase):
    def simulate(self, checks):
        with patch.object(abrupt.startup,"startup_probe",return_value={"startup":"observed_success"}), patch.object(abrupt,"observe",return_value=checks):
            return abrupt.probe()

    def test_exact_success_never_authorizes(self):
        report=self.simulate(dict.fromkeys(abrupt.EXPECTED,True))
        self.assertEqual(report["abrupt_death"],"observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_every_failed_check_blocks(self):
        for name in abrupt.EXPECTED:
            with self.subTest(name=name):
                checks=dict.fromkeys(abrupt.EXPECTED,True)
                checks[name]=False
                self.assertEqual(self.simulate(checks)["abrupt_death"],"failed")

    def test_missing_check_blocks(self):
        self.assertEqual(self.simulate({})["abrupt_death"],"failed")

    def test_extra_check_blocks(self):
        checks=dict.fromkeys(abrupt.EXPECTED,True)
        checks["extra"]=True
        self.assertEqual(self.simulate(checks)["abrupt_death"],"failed")

    def test_integer_not_boolean(self):
        self.assertEqual(self.simulate(dict.fromkeys(abrupt.EXPECTED,1))["abrupt_death"],"failed")

    def test_startup_failure_blocks(self):
        with patch.object(abrupt.startup,"startup_probe",return_value={"startup":"failed"}),patch.object(abrupt,"observe") as run:
            report=abrupt.probe()
        run.assert_not_called()
        self.assertEqual(report["abrupt_death"],"not_verified")

    def test_error_sanitized(self):
        with patch.object(abrupt.startup,"startup_probe",return_value={"startup":"observed_success"}),patch.object(abrupt,"observe",side_effect=ValueError("/private/path")):
            report=abrupt.probe()
        self.assertEqual(report["reason"],"observation_error")
        self.assertNotIn("/private/path",repr(report))

    def test_pin_real_child_and_exit(self):
        proc=subprocess.Popen([sys.executable,"-c","import time; time.sleep(10)"])
        try:
            fd=abrupt.pin(proc.pid,os.getpid())
            try:
                self.assertFalse(abrupt.life.pidfd_exited(fd))
                proc.kill()
                proc.wait(timeout=3)
                self.assertTrue(abrupt.life.pidfd_exited(fd))
            finally:
                os.close(fd)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)

    def test_wrong_parent_rejected(self):
        with self.assertRaises(ValueError):
            abrupt.pin(os.getpid(),os.getpid())


class LaunchTests(unittest.TestCase):
    def test_worker_launch_is_production(self):
        # B01.4 9b: the abrupt probe launches through the single launcher.
        import tempfile
        from test_trial_bwrap_lifecycle import assert_production_launch
        r, w = os.pipe()
        try:
            with tempfile.TemporaryDirectory(prefix="des-abrupt-test-", dir="/tmp") as directory, \
                    abrupt.launcher.synthetic_fixture(Path(directory) / "atlas", abrupt.life.FIXTURE_FILES) as fixture:
                launch = abrupt.worker_launch(fixture, w)
                assert_production_launch(self, launch, w,
                                         [abrupt.life.PAYLOAD, "timeout", os.readlink("/proc/self/ns/pid")])
        finally:
            os.close(r)
            os.close(w)


def bwrap_ready():
    return sys.platform == "linux" and abrupt.startup.startup_probe()["startup"] == "observed_success"


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup not available")
class RealAbruptTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = abrupt.probe()
        self.assertEqual(report["abrupt_death"], "observed_success", report)
        self.assertEqual(set(report["checks"]), abrupt.EXPECTED)
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
