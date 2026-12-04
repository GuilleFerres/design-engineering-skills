import os
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_runtime as runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "runtime"
        runtime.prepare(self.root)
        self.probe = self.root / "bin/probe"

    def test_valid_runtime(self):
        with runtime.validated(self.root) as (fd, baseline):
            report = runtime.verify(self.root, fd, baseline)
            self.assertEqual(report["runtime"], "observed_valid")
            self.assertFalse(report["execution_allowed"])
            self.assertFalse(report["boundary_verified"])

    def test_exact_manifest(self):
        with runtime.validated(self.root) as (fd, _):
            self.assertEqual(runtime.manifest(fd), runtime.expected_manifest())

    def test_extra_file_rejected(self):
        extra = self.root / "bin/extra"
        extra.write_bytes(b"extra")
        extra.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "Unexpected runtime inventory"), runtime.validated(self.root):
            pass

    def test_extra_directory_rejected(self):
        (self.root / "extra").mkdir(mode=0o700)
        with self.assertRaisesRegex(ValueError, "Unexpected runtime inventory"), runtime.validated(self.root):
            pass

    def test_missing_file_rejected(self):
        self.probe.unlink()
        with self.assertRaisesRegex(ValueError, "Unexpected runtime inventory"), runtime.validated(self.root):
            pass

    def test_wrong_content_rejected(self):
        self.probe.chmod(0o700)
        self.probe.write_bytes(b"wrong")
        self.probe.chmod(0o500)
        with self.assertRaisesRegex(ValueError, "Runtime integrity mismatch"), runtime.validated(self.root):
            pass

    def test_wrong_mode_rejected(self):
        self.probe.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "Runtime integrity mismatch"), runtime.validated(self.root):
            pass

    def test_special_mode_rejected(self):
        self.probe.chmod(0o4500)
        with self.assertRaisesRegex(ValueError, "Special runtime mode"), runtime.validated(self.root):
            pass

    def test_symlink_rejected(self):
        self.probe.unlink()
        self.probe.symlink_to("/usr/bin/echo")
        with self.assertRaises(ValueError), runtime.validated(self.root):
            pass

    def test_mutation_after_validation_rejected(self):
        with runtime.validated(self.root) as (fd, baseline):
            self.probe.chmod(0o700)
            self.probe.write_bytes(b"modified")
            self.probe.chmod(0o500)
            with self.assertRaises(ValueError):
                runtime.verify(self.root, fd, baseline)

    def test_existing_runtime_not_overwritten(self):
        with self.assertRaises(FileExistsError):
            runtime.prepare(self.root)
        self.assertEqual(self.probe.read_bytes(), runtime.PROBE_BYTES)
