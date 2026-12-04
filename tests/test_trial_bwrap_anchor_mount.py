import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_anchor_mount as probe


class AnchoredMountTests(unittest.TestCase):
    def result(self, checks=None):
        return subprocess.CompletedProcess([], 0, json.dumps(
            dict.fromkeys(probe.CHILD, True) if checks is None else checks).encode(), b"")

    def test_exact_report(self):
        self.assertEqual(probe.decode(self.result()), dict.fromkeys(probe.CHILD, True))

    def test_missing_check_rejected(self):
        with self.assertRaises(ValueError):
            probe.decode(self.result({}))

    def test_non_boolean_rejected(self):
        with self.assertRaises(ValueError):
            probe.decode(self.result(dict.fromkeys(probe.CHILD, 1)))

    def test_bad_exit_rejected(self):
        result = self.result()
        result.returncode = 1
        with self.assertRaises(ValueError):
            probe.decode(result)

    def test_stderr_rejected(self):
        result = self.result()
        result.stderr = b"unexpected"
        with self.assertRaises(ValueError):
            probe.decode(result)

    def test_descriptor_source_and_private_fixture(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            path = Path(directory) / "atlas"
            probe.private_fixture(path, b"synthetic")
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
            self.assertEqual((path/"fixture.txt").stat().st_mode & 0o777, 0o600)
            with probe.anchor.anchor(str(path)) as (fd, _):
                args = probe.command(fd)
                self.assertIn(f"/proc/self/fd/{fd}", args)
                self.assertNotIn(str(path), args)
                self.assertIn("--unshare-all", args)
                self.assertNotIn("--share-net", args)

    def test_controlled_replacement_and_descriptor_lifetime(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            base = Path(directory)
            def capture(args, **kwargs):
                fd, = kwargs["pass_fds"]
                self.assertEqual(os.fstat(fd).st_ino, (base/"original").stat().st_ino)
                self.assertNotEqual(os.fstat(fd).st_ino, (base/"atlas").stat().st_ino)
                self.assertTrue(kwargs["close_fds"])
                return self.result()
            with patch.object(probe.subprocess, "run", side_effect=capture):
                checks = probe.run(base)
            self.assertEqual(set(checks), probe.EXPECTED)
            self.assertTrue(all(checks.values()))

    def test_startup_failure_blocks(self):
        with patch.object(probe.startup, "startup_probe", return_value={"startup":"failed"}), patch.object(probe, "run") as run:
            report = probe.probe()
        run.assert_not_called()
        self.assertEqual(report["anchored_mount"], "not_verified")

    def test_success_never_authorizes(self):
        with patch.object(probe.startup, "startup_probe", return_value={"startup":"observed_success"}), patch.object(probe, "run", return_value=dict.fromkeys(probe.EXPECTED, True)):
            report = probe.probe()
        self.assertEqual(report["anchored_mount"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_failed_check_blocks(self):
        checks = dict.fromkeys(probe.EXPECTED, True)
        checks["anchor_fd_absent"] = False
        with patch.object(probe.startup, "startup_probe", return_value={"startup":"observed_success"}), patch.object(probe, "run", return_value=checks):
            self.assertEqual(probe.probe()["anchored_mount"], "failed")

    def test_error_sanitized(self):
        with patch.object(probe.startup, "startup_probe", return_value={"startup":"observed_success"}), patch.object(probe, "run", side_effect=OSError("/private/path")):
            report = probe.probe()
        self.assertEqual(report["reason"], "anchored_mount_error")
        self.assertNotIn("/private/path", repr(report))
