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
                args = probe.command(probe.boundary(fd))
                self.assertIn(f"/proc/self/fd/{fd}", args)
                self.assertNotIn(str(path), args)
                self.assertIn("--unshare-all", args)
                self.assertNotIn("--share-net", args)

    def test_controlled_replacement_and_descriptor_lifetime(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            base = Path(directory)
            def capture(args, **kwargs):
                fd, seccomp_fd = kwargs["pass_fds"]
                self.assertEqual(args[args.index("--seccomp")+1], str(seccomp_fd))
                self.assertEqual(os.fstat(fd).st_ino, (base/"original").stat().st_ino)
                self.assertNotEqual(os.fstat(fd).st_ino, (base/"atlas").stat().st_ino)
                self.assertTrue(kwargs["close_fds"])
                return self.result()
            with patch.object(probe.subprocess, "run", side_effect=capture):
                checks = probe.run(base)
            self.assertEqual(set(checks), probe.EXPECTED)
            self.assertTrue(all(checks.values()))

    def test_boundary_is_the_anchored_source_variant(self):
        # 9b.4 group 4: bind of the anchored descriptor (host identity),
        # never the sealed tmpfs copy, with the rest of the base.
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            path = Path(directory) / "atlas"
            probe.private_fixture(path, b"synthetic")
            with probe.anchor.anchor(str(path)) as (fd, _):
                boundary = probe.boundary(fd)
                self.assertEqual(boundary.profile, "experimental:anchored_source")
                self.assertGreaterEqual(len(boundary.justification), 10)
                args = list(boundary.args)
                self.assertIn("--seccomp", args)
                self.assertEqual(args[args.index("--cap-drop")+1], "ALL")
                self.assertEqual(args[args.index(f"/proc/self/fd/{fd}")-1], "--ro-bind")
                self.assertEqual(args[args.index(f"/proc/self/fd/{fd}")+1], "/atlas")
                self.assertNotIn("--ro-bind-data", args)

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

    def test_bootstrap_closes_inherited_descriptor_before_exec(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                payload = (
                    "import os, sys\n"
                    "try:\n"
                    "    os.fstat(int(sys.argv[1]))\n"
                    "except OSError:\n"
                    "    print('CLOSED')\n"
                    "else:\n"
                    "    raise SystemExit(1)\n"
                )
                result = subprocess.run(
                    ["/usr/bin/python3", "-I", "-B", "-c", probe.BOOTSTRAP,
                     payload, str(fd)], pass_fds=(fd,), close_fds=True,
                    capture_output=True, timeout=5, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, b"CLOSED\n")
                self.assertEqual(result.stderr, b"")
                os.fstat(fd)  # Parent retains its own descriptor.
            finally:
                os.close(fd)

    def test_command_bootstrap_precedes_payload(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            path = Path(directory) / "atlas"
            probe.private_fixture(path, b"synthetic")
            with probe.anchor.anchor(str(path)) as (fd, _):
                args = probe.command(probe.boundary(fd))
                self.assertEqual(args[args.index("-c")+1:args.index("-c")+3],
                                 [probe.BOOTSTRAP, probe.PAYLOAD])


@unittest.skipUnless(sys.platform == "linux" and probe.startup.startup_probe()["startup"] == "observed_success",
                     "Bubblewrap startup required")
class AttributionControlTests(unittest.TestCase):
    """9b.5: the closing bootstrap is the only cause of anchor_fd_absent."""

    def run_probe(self, bootstrap):
        with tempfile.TemporaryDirectory(prefix="des-anchor-control-", dir="/tmp") as directory:
            return probe.run(Path(directory), bootstrap)

    def test_without_bootstrap_the_anchor_reaches_the_payload(self):
        # Bubblewrap does not close the anchored descriptor it binds from.
        checks = self.run_probe(False)
        self.assertFalse(checks["anchor_fd_absent"])
        for name in probe.EXPECTED - {"anchor_fd_absent"}:
            self.assertTrue(checks[name], name)

    def test_with_bootstrap_the_anchor_is_closed(self):
        self.assertTrue(self.run_probe(True)["anchor_fd_absent"])

    def test_control_profile(self):
        r, w = os.pipe()
        try:
            self.assertEqual(probe.boundary(r, bootstrap=False).profile,
                             "experimental:anchored_source+no_bootstrap")
            self.assertEqual(probe.boundary(r).profile, "experimental:anchored_source")
        finally:
            os.close(r)
            os.close(w)
