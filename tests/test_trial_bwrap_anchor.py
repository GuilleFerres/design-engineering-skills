import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_anchor as a


class AnchorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "atlas"
        self.root.mkdir(mode=0o700)
        self.file = self.root / "file"
        self.file.write_bytes(b"synthetic")
        self.file.chmod(0o600)
        self.root.chmod(0o700)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_baseline_and_revalidation(self):
        with a.anchor(str(self.root)) as (fd, baseline):
            self.assertTrue(a.revalidate(str(self.root), fd, baseline))
            self.assertEqual(len(baseline[2]), 1)
            self.assertEqual(len(baseline[2][0][1][1]), 64)

    def test_descriptor_closed(self):
        with a.anchor(str(self.root)) as (fd, _):
            self.assertGreater(a.mount_id(fd), 0)
        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_rename_detected(self):
        with a.anchor(str(self.root)) as (fd, baseline):
            self.root.rename(self.base / "old")
            self.root.mkdir(mode=0o700)
            with self.assertRaises(ValueError):
                a.revalidate(str(self.root), fd, baseline)

    def test_content_change_detected(self):
        with a.anchor(str(self.root)) as (fd, baseline):
            self.file.write_bytes(b"modified!")
            with self.assertRaises(ValueError):
                a.revalidate(str(self.root), fd, baseline)

    def test_same_device_distinct_mount_rejected(self):
        original = a.mount_id
        inode = self.file.stat().st_ino
        def fake(fd):
            return original(fd) + (1 if os.fstat(fd).st_ino == inode else 0)
        with patch.object(a, "mount_id", side_effect=fake), self.assertRaisesRegex(ValueError, "Fixture identity or mount changed"):
            with a.anchor(str(self.root)):
                pass

    def test_root_mount_rejected(self):
        original = a.mount_id
        inode = self.root.stat().st_ino
        with patch.object(a, "mount_id", side_effect=lambda fd: original(fd)+(os.fstat(fd).st_ino == inode)):
            with self.assertRaises(ValueError), a.anchor(str(self.root)):
                pass

    def test_symlink_rejected(self):
        (self.root / "link").symlink_to(self.file)
        with self.assertRaises(ValueError), a.anchor(str(self.root)):
            pass

    def test_hardlink_rejected(self):
        os.link(self.file, self.base / "alias")
        with self.assertRaises(ValueError), a.anchor(str(self.root)):
            pass

    def test_public_root_rejected(self):
        self.root.chmod(0o755)
        with self.assertRaises(ValueError), a.anchor(str(self.root)):
            pass

    def test_writable_entry_rejected(self):
        self.file.chmod(0o666)
        with self.assertRaises(ValueError), a.anchor(str(self.root)):
            pass

    def test_byte_budget(self):
        with patch.object(a, "MAX_BYTES", 1), self.assertRaisesRegex(ValueError, "Fixture byte limit exceeded"), a.anchor(str(self.root)):
            pass

    def test_depth_budget(self):
        (self.root / "nested").mkdir(mode=0o700)
        with patch.object(a, "MAX_DEPTH", 0), self.assertRaisesRegex(ValueError, "Fixture depth exceeded"), a.anchor(str(self.root)):
            pass

    def test_fifo_rejected(self):
        os.mkfifo(self.root / "pipe")
        with self.assertRaises(ValueError), a.anchor(str(self.root)):
            pass
