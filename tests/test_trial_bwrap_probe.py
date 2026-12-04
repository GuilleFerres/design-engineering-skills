import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_probe as probe


class StartupProbeTests(unittest.TestCase):
    def setUp(self):
        for target, value in (("sys.platform", "linux"), ("os.geteuid", 1000),
                              ("Path.is_file", True), ("os.access", True)):
            p = patch.object(probe, target, value) if "." not in target else patch(
                "trial_bwrap_probe." + target, **({"new": value} if target == "sys.platform" else {"return_value": value}))
            p.start()
            self.addCleanup(p.stop)

    def test_fixed_command(self):
        argv = probe.probe_command()
        self.assertEqual(argv[0], "/usr/bin/bwrap")
        self.assertIn("--unshare-all", argv)
        self.assertNotIn("--share-net", argv)
        self.assertEqual(argv[-3:], ["--", "/usr/bin/echo", "SANDBOX_OK"])

    def test_success_never_authorizes(self):
        result = subprocess.CompletedProcess([], 0, probe.EXPECTED, b"")
        with patch.object(probe.subprocess, "run", return_value=result) as run:
            report = probe.startup_probe()
        self.assertEqual(report["startup"], "observed_success")
        self.assertFalse(report["boundary_verified"])
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(run.call_args.kwargs["env"], {"LANG": "C"})
        self.assertTrue(run.call_args.kwargs["close_fds"])

    def test_loopback_failure(self):
        result = subprocess.CompletedProcess([], 1, b"", b"bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted")
        with patch.object(probe.subprocess, "run", return_value=result) as run:
            report = probe.startup_probe()
        self.assertEqual(report["reason"], "loopback_permission_denied")
        self.assertFalse(report["execution_allowed"])
        run.assert_called_once()

    def test_wrong_output_and_stderr(self):
        for rc, out, err in ((0, b"other", b""), (1, probe.EXPECTED, b""),
                             (0, probe.EXPECTED, b"warning")):
            with self.subTest(rc=rc, out=out, err=err):
                with patch.object(probe.subprocess, "run", return_value=subprocess.CompletedProcess([], rc, out, err)):
                    self.assertEqual(probe.startup_probe()["startup"], "failed")

    def test_timeout_and_os_error(self):
        for error, reason in ((subprocess.TimeoutExpired([], 10), "startup_timeout"),
                              (OSError("synthetic"), "startup_os_error")):
            with patch.object(probe.subprocess, "run", side_effect=error):
                self.assertEqual(probe.startup_probe()["reason"], reason)

    def test_missing_backend_blocks(self):
        with patch.object(probe.Path, "is_file", return_value=False), patch.object(probe.subprocess, "run") as run:
            self.assertEqual(probe.startup_probe()["reason"], "backend_unavailable")
        run.assert_not_called()

    def test_root_and_non_linux_block(self):
        with patch.object(probe.os, "geteuid", return_value=0), patch.object(probe.subprocess, "run") as run:
            self.assertEqual(probe.startup_probe()["reason"], "unsupported_host")
        run.assert_not_called()
        with patch.object(probe.sys, "platform", "darwin"), patch.object(probe.subprocess, "run") as run:
            self.assertEqual(probe.startup_probe()["reason"], "unsupported_host")
        run.assert_not_called()
