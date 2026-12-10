import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_minimal_runtime as runtime


class MinimalRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "runtime"
        runtime.prepare(self.root)

    def test_static_elf_header(self):
        data = runtime.image()
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(struct.unpack_from("<H", data, 18)[0], 62)
        self.assertEqual(struct.unpack_from("<H", data, 56)[0], 1)
        self.assertEqual(struct.unpack_from("<I", data, 64)[0], 1)
        self.assertTrue(data.endswith(runtime.EXPECTED_OUTPUT))

    def test_fixed_binary_executes(self):
        if sys.platform != "linux" or runtime.platform.machine() != "x86_64":
            self.skipTest("Linux x86-64 required")
        result = subprocess.run([str(self.root/"bin/probe")], capture_output=True,
                                timeout=5, check=False)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, runtime.EXPECTED_OUTPUT)
        self.assertEqual(result.stderr, b"")

    def test_manifest(self):
        with runtime.anchor.anchor(str(self.root)) as (fd, _):
            runtime.verify(fd)

    def test_no_broad_mounts(self):
        with runtime.anchor.anchor(str(self.root)) as (fd, _):
            args = runtime.command(runtime.boundary(fd))
            self.assertEqual(args.count("--ro-bind"), 1)
            for path in ("/usr", "/lib", "/lib64", "/proc", "/dev", "--proc", "--dev", "--tmpfs"):
                self.assertNotIn(path, args)
            self.assertIn(f"/proc/self/fd/{fd}", args)
            self.assertEqual(args[-1], "/runtime/bin/probe")

    @unittest.skipUnless(runtime.launcher.seccomp.supported(), "x86_64 seccomp required")
    def test_launch_uses_the_minimal_root_profile_with_seccomp(self):
        with runtime.anchor.anchor(str(self.root)) as (fd, _):
            boundary = runtime.boundary(fd)
            self.assertEqual(boundary.profile, "experimental:minimal_root")
            self.assertTrue(boundary.justification)
            self.assertEqual(boundary.spec.variants, (runtime.launcher.MinimalRoot(fd),))
            argv = runtime.command(boundary)
            self.assertEqual(argv[argv.index("--seccomp") + 1], str(runtime.launcher.seccomp.filter_fd()))
            self.assertEqual(argv[-2:], ["--", "/runtime/bin/probe"])
            self.assertEqual(boundary.pass_fds(), (fd, runtime.launcher.seccomp.filter_fd()))

    @unittest.skipUnless(runtime.launcher.seccomp.supported(), "x86_64 seccomp required")
    def test_probe_launches_through_the_boundary(self):
        seen = {}
        def fake_run(argv, **kwargs):
            seen.update(argv=argv, pass_fds=kwargs["pass_fds"])
            return subprocess.CompletedProcess(argv, 0, runtime.EXPECTED_OUTPUT, b"")
        with patch.object(runtime.os, "geteuid", return_value=1000), \
                patch.object(runtime.subprocess, "run", side_effect=fake_run):
            report = runtime.probe()
        self.assertEqual(report["minimal_runtime"], "observed_success", report)
        self.assertIn("--seccomp", seen["argv"])
        self.assertIn(runtime.launcher.seccomp.filter_fd(), seen["pass_fds"])

    def test_tamper_rejected(self):
        path = self.root/"bin/probe"
        path.chmod(0o700)
        path.write_bytes(b"tamper")
        path.chmod(0o500)
        with runtime.anchor.anchor(str(self.root)) as (fd, _):
            with self.assertRaises(ValueError):
                runtime.verify(fd)

    def test_extra_file_rejected(self):
        path = self.root/"extra"
        path.write_bytes(b"extra")
        path.chmod(0o600)
        with runtime.anchor.anchor(str(self.root)) as (fd, _):
            with self.assertRaises(ValueError):
                runtime.verify(fd)

    def test_unsupported_host(self):
        with patch.object(runtime.platform, "machine", return_value="other"):
            report = runtime.probe()
        self.assertEqual(report["minimal_runtime"], "not_verified")
        self.assertFalse(report["execution_allowed"])

    def test_no_authorization_on_success(self):
        with patch.object(runtime.platform, "machine", return_value="x86_64"), patch.object(runtime.os, "geteuid", return_value=1000), patch.object(runtime.Path, "is_file", return_value=True), patch.object(runtime.os, "access", return_value=True), patch.object(runtime.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, runtime.EXPECTED_OUTPUT, b"")):
            report = runtime.probe()
        self.assertEqual(report["minimal_runtime"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_wrong_output_fails(self):
        with patch.object(runtime.platform, "machine", return_value="x86_64"), patch.object(runtime.os, "geteuid", return_value=1000), patch.object(runtime.Path, "is_file", return_value=True), patch.object(runtime.os, "access", return_value=True), patch.object(runtime.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"wrong", b"")):
            report = runtime.probe()
        self.assertEqual(report["minimal_runtime"], "failed")
        self.assertFalse(report["checks"]["fixed_output"])
