import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_processes as proc


class ProcessProbeTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(proc.startup, "startup_probe", return_value={"startup": "observed_success"})
        p.start()
        self.addCleanup(p.stop)

    def result(self, data=None):
        if data is None:
            data = [dict.fromkeys(proc.CHECKS, True) for _ in proc.LEVELS]
        return subprocess.CompletedProcess([], 0, json.dumps(data).encode(), b"")

    def test_startup_failure_blocks(self):
        with patch.object(proc.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(proc.subprocess, "run") as run:
            report = proc.process_probe()
        run.assert_not_called()
        self.assertEqual(report["processes"], "not_verified")
        self.assertFalse(report["execution_allowed"])

    def test_command_drops_capabilities(self):
        argv = proc.probe_command(proc.launcher.production(
            fixture=proc.launcher.sealed_fixture([], {"f": 5})), ["synthetic"])  # nothing launched
        self.assertIn("--unshare-all", argv)
        self.assertNotIn("--share-net", argv)
        self.assertEqual(argv[argv.index("--cap-drop") + 1], "ALL")
        self.assertEqual(argv[-2:], ["2", "synthetic"])

    def test_exact_three_level_inventory(self):
        checks = proc.decode_checks(self.result().stdout)
        self.assertEqual(len(checks), 24)
        self.assertTrue(all(checks.values()))

    def test_reject_invalid_inventory(self):
        for data in ({}, [], [dict.fromkeys(proc.CHECKS, True)] * 2,
                     [dict.fromkeys(proc.CHECKS, 1)] * 3,
                     [dict.fromkeys(proc.CHECKS | {"extra"}, True)] * 3):
            with self.subTest(data=data), self.assertRaises(ValueError):
                proc.decode_checks(json.dumps(data))

    def test_success_never_authorizes(self):
        with patch.object(proc.subprocess, "run", return_value=self.result()) as run:
            report = proc.process_probe()
        self.assertEqual(report["processes"], "observed_success")
        self.assertEqual(len(report["checks"]), 25)
        self.assertFalse(report["boundary_verified"])
        self.assertFalse(report["execution_allowed"])
        self.assertTrue(run.call_args.kwargs["close_fds"])
        self.assertEqual(run.call_args.kwargs["env"], {"LANG": "C", "DES_SYNTHETIC_SECRET": "synthetic"})

    def test_grandchild_failure_blocks(self):
        data = [dict.fromkeys(proc.CHECKS, True) for _ in proc.LEVELS]
        data[2]["private_fd_absent"] = False
        with patch.object(proc.subprocess, "run", return_value=self.result(data)):
            report = proc.process_probe()
        self.assertEqual(report["processes"], "failed")
        self.assertFalse(report["checks"]["grandchild_private_fd_absent"])

    def test_credential_mutation_detected(self):
        def mutate(argv, **kwargs):
            Path(argv[-4]).write_bytes(b"synthetic mutation")
            return self.result()
        with patch.object(proc.subprocess, "run", side_effect=mutate):
            report = proc.process_probe()
        self.assertEqual(report["processes"], "failed")
        self.assertFalse(report["checks"]["host_credential_unchanged"])

    def test_timeout_and_os_error(self):
        for error, reason in ((subprocess.TimeoutExpired([], 12), "payload_timeout"),
                              (OSError("synthetic"), "payload_invalid")):
            with patch.object(proc.subprocess, "run", side_effect=error):
                self.assertEqual(proc.process_probe()["reason"], reason)

    def test_bad_exit_or_stderr(self):
        for rc, err in ((1, b""), (0, b"warning")):
            result = self.result()
            result.returncode, result.stderr = rc, err
            with patch.object(proc.subprocess, "run", return_value=result):
                self.assertEqual(proc.process_probe()["reason"], "payload_failed")

    def test_synthetic_files_cleaned(self):
        with patch.object(proc.subprocess, "run", return_value=self.result()) as run:
            proc.process_probe()
        self.assertFalse(Path(run.call_args.args[0][-4]).exists())
