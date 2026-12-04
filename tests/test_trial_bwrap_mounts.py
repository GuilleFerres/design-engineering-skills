import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_mounts as mounts
from trial_isolation import IsolationConfig


class MountPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fixture = self.root / "atlas"
        self.protected = self.root / "protected"
        self.runtime = self.root / "runtime"
        for directory in (self.fixture, self.protected, self.runtime):
            directory.mkdir()
        (self.fixture / "ordinary.txt").write_text("synthetic")
        p = patch.object(mounts, "RUNTIME", ((str(self.runtime), "/usr"),))
        p.start()
        self.addCleanup(p.stop)
        self.config = IsolationConfig(str(self.fixture), (str(self.protected),))

    def test_valid_plan_never_authorizes(self):
        plan = mounts.build_plan(self.config)
        self.assertTrue(mounts.revalidate(self.config, plan))
        report = mounts.report(self.config, plan)
        self.assertEqual(report["mount_plan"], "observed_valid")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertIn(("ro-bind", str(self.fixture), "/atlas"), plan.mounts)
        self.assertNotIn(str(self.protected), repr(plan.mounts))
        self.assertNotIn(str(self.root), repr(report))

    def test_missing_fixture(self):
        with self.assertRaises(OSError):
            mounts.build_plan(IsolationConfig(str(self.root / "missing"), (str(self.protected),)))

    def test_missing_protected_root(self):
        with self.assertRaises(OSError):
            mounts.build_plan(IsolationConfig(str(self.fixture), (str(self.root / "missing"),)))

    def test_symlink_fixture(self):
        alias = self.root / "alias"
        alias.symlink_to(self.fixture)
        with self.assertRaises(OSError):
            mounts.build_plan(IsolationConfig(str(alias), (str(self.protected),)))

    def test_symlink_ancestor(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        with self.assertRaises(OSError):
            mounts.build_plan(IsolationConfig(str(alias / "atlas"), (str(self.protected),)))

    def test_symlink_inside_fixture(self):
        (self.fixture / "link").symlink_to(self.protected)
        with self.assertRaises(ValueError):
            mounts.build_plan(self.config)

    def test_hardlink_inside_fixture(self):
        secret = self.protected / "secret"
        secret.write_text("synthetic")
        os.link(secret, self.fixture / "link")
        with self.assertRaises(ValueError):
            mounts.build_plan(self.config)

    def test_fifo_rejected(self):
        os.mkfifo(self.fixture / "pipe")
        with self.assertRaises(ValueError):
            mounts.build_plan(self.config)

    def test_socket_rejected(self):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(self.fixture / "sock"))
            with self.assertRaises(ValueError):
                mounts.build_plan(self.config)

    def test_protected_runtime_overlap(self):
        with self.assertRaises(ValueError):
            mounts.build_plan(IsolationConfig(str(self.fixture), (str(self.runtime),)))

    def test_fixture_runtime_overlap(self):
        with self.assertRaises(ValueError):
            mounts.build_plan(IsolationConfig(str(self.runtime), (str(self.protected),)))

    def test_metadata_change_detected(self):
        plan = mounts.build_plan(self.config)
        (self.fixture / "ordinary.txt").write_text("changed size")
        with self.assertRaises(ValueError):
            mounts.revalidate(self.config, plan)

    def test_replacement_detected(self):
        plan = mounts.build_plan(self.config)
        original = self.fixture / "ordinary.txt"
        original.rename(self.root / "old")
        original.write_text("synthetic")
        with self.assertRaises(ValueError):
            mounts.revalidate(self.config, plan)

    def test_runtime_identity_change_detected(self):
        plan = mounts.build_plan(self.config)
        self.runtime.rename(self.root / "old-runtime")
        self.runtime.mkdir()
        with self.assertRaises(ValueError):
            mounts.revalidate(self.config, plan)

    def test_nested_directory_inventory(self):
        nested = self.fixture / "nested"
        nested.mkdir()
        (nested / "file").write_text("synthetic")
        _, items = mounts.snapshot(str(self.fixture))
        self.assertEqual(set(dict(items)), {"ordinary.txt", "nested", "nested/file"})

    def test_entry_limit(self):
        with patch.object(mounts, "MAX_ENTRIES", 0), self.assertRaises(ValueError):
            mounts.build_plan(self.config)

    def test_runtime_allowlist_is_fixed(self):
        from dataclasses import replace
        plan = mounts.build_plan(self.config)
        forged = replace(plan, mounts=plan.mounts + (("ro-bind", "/", "/host"),))
        with self.assertRaises(ValueError):
            mounts.revalidate(self.config, forged)

    def test_forged_authorization_rejected(self):
        from dataclasses import replace
        plan = mounts.build_plan(self.config)
        with self.assertRaises(ValueError):
            mounts.revalidate(self.config, replace(plan, execution_allowed=True))
