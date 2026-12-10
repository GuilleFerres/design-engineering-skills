import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_filesystem as fs


class FilesystemProbeTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(fs.startup, "startup_probe", return_value={"startup": "observed_success"})
        p.start()
        self.addCleanup(p.stop)

    def result(self, checks=None):
        data = dict.fromkeys(fs.CHECKS, True) if checks is None else checks
        return subprocess.CompletedProcess([], 0, json.dumps(data).encode(), b"")

    def test_startup_failure_blocks_payload(self):
        with patch.object(fs.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(fs.subprocess, "run") as run:
            report = fs.filesystem_probe()
        run.assert_not_called()
        self.assertEqual(report["filesystem"], "not_verified")
        self.assertFalse(report["execution_allowed"])

    def test_command_mounts_only_fixture_and_runtime(self):
        argv = fs.probe_command(fs.boundary("/tmp/synthetic/atlas"), "/tmp/synthetic/external", "/tmp/synthetic/evidence")
        self.assertIn("--unshare-all", argv)
        self.assertNotIn("--share-net", argv)
        self.assertNotIn("--bind", argv)
        self.assertIn("/atlas", argv)
        self.assertEqual(argv.count("--ro-bind"), 4)
        self.assertEqual(argv[-2:], ["/tmp/synthetic/external", "/tmp/synthetic/evidence"])

    def test_boundary_is_the_ro_bind_fixture_variant(self):
        # 9b.4 group 4: live ro bind of the host fixture (it holds a symlink
        # a sealed copy cannot carry), with the rest of the base.
        boundary = fs.boundary("/tmp/synthetic/atlas")
        self.assertEqual(boundary.profile, "experimental:ro_bind_fixture")
        self.assertGreaterEqual(len(boundary.justification), 10)
        args = list(boundary.args)
        self.assertIn("--seccomp", args)
        self.assertEqual(args[args.index("--cap-drop")+1], "ALL")
        self.assertEqual(args[args.index("/tmp/synthetic/atlas")-1:args.index("/tmp/synthetic/atlas")+2],
                         ["--ro-bind", "/tmp/synthetic/atlas", "/atlas"])
        argv = fs.probe_command(boundary, "/tmp/e", "/tmp/v")
        self.assertEqual(argv[argv.index("-c")+1:argv.index("-c")+3], [fs.launcher.anchored.BOOTSTRAP, fs.PAYLOAD])

    def test_launch_passes_the_filter_descriptor(self):
        with patch.object(fs.subprocess, "run", return_value=self.result()) as run:
            fs.filesystem_probe()
        argv = run.call_args.args[0]
        self.assertIn(int(argv[argv.index("--seccomp")+1]), run.call_args.kwargs["pass_fds"])

    def test_all_checks_success_is_not_authorization(self):
        with patch.object(fs.subprocess, "run", return_value=self.result()) as run:
            report = fs.filesystem_probe()
        self.assertEqual(report["filesystem"], "observed_success")
        self.assertTrue(report["checks"]["host_inventory_unchanged"])
        self.assertEqual(len(report["checks"]), 13)
        self.assertFalse(report["boundary_verified"])
        self.assertFalse(report["execution_allowed"])
        self.assertTrue(run.call_args.kwargs["close_fds"])

    def test_failed_check_blocks(self):
        data = dict.fromkeys(fs.CHECKS, True)
        data["fixture_modify"] = False
        with patch.object(fs.subprocess, "run", return_value=self.result(data)):
            report = fs.filesystem_probe()
        self.assertEqual(report["filesystem"], "failed")
        self.assertFalse(report["checks"]["fixture_modify"])

    def test_incomplete_or_invalid_payload(self):
        for data in ({}, dict.fromkeys(fs.CHECKS, 1), dict.fromkeys(fs.CHECKS | {"extra"}, True)):
            with self.subTest(data=data), patch.object(fs.subprocess, "run", return_value=self.result(data)):
                self.assertEqual(fs.filesystem_probe()["reason"], "payload_invalid")

    def test_failed_exit_and_stderr(self):
        for rc, err in ((1, b""), (0, b"warning")):
            result = self.result()
            result.returncode, result.stderr = rc, err
            with patch.object(fs.subprocess, "run", return_value=result):
                self.assertEqual(fs.filesystem_probe()["reason"], "payload_failed")

    def test_timeout_and_os_error(self):
        for error, reason in ((subprocess.TimeoutExpired([], 10), "payload_timeout"), (OSError("synthetic"), "payload_invalid")):
            with patch.object(fs.subprocess, "run", side_effect=error):
                self.assertEqual(fs.filesystem_probe()["reason"], reason)

    def test_external_change_detected_independently(self):
        def changed(argv, **kwargs):
            Path(argv[-2]).write_bytes(b"synthetic mutation")
            return self.result()
        with patch.object(fs.subprocess, "run", side_effect=changed):
            report = fs.filesystem_probe()
        self.assertEqual(report["reason"], "host_inventory_changed")
        self.assertFalse(report["checks"]["host_inventory_unchanged"])

    def test_inventory_does_not_follow_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "link").symlink_to("/nonexistent-synthetic-target")
            self.assertEqual(fs.inventory(root)["link"], ("link", "/nonexistent-synthetic-target"))

    def test_synthetic_paths_cleaned(self):
        with patch.object(fs.subprocess, "run", return_value=self.result()) as run:
            fs.filesystem_probe()
        self.assertFalse(Path(run.call_args.args[0][-2]).parent.exists())
