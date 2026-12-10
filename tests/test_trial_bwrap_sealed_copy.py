import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_sealed_copy as sealed_copy

anchor = sealed_copy.anchor


def linux():
    return sys.platform == "linux" and hasattr(os, "memfd_create")


def bwrap_ready():
    return linux() and sealed_copy.startup.startup_probe()["startup"] == "observed_success"


class DecodeTests(unittest.TestCase):
    def result(self, checks=None, code=0, stderr=b""):
        payload = dict.fromkeys(sealed_copy.CHILD, True) if checks is None else checks
        return subprocess.CompletedProcess([], code, json.dumps(payload).encode(), stderr)

    def test_exact_report(self):
        self.assertEqual(sealed_copy.decode(self.result()), dict.fromkeys(sealed_copy.CHILD, True))

    def test_invalid_reports_rejected(self):
        for result in (self.result({}), self.result(dict.fromkeys(sealed_copy.CHILD, 1)),
                       self.result(code=1), self.result(stderr=b"unexpected")):
            with self.subTest(result=result), self.assertRaises(ValueError):
                sealed_copy.decode(result)

    def test_success_never_authorizes(self):
        checks = dict.fromkeys(sealed_copy.EXPECTED, True)
        with patch.object(sealed_copy.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(sealed_copy, "run", return_value=checks):
            report = sealed_copy.probe()
        self.assertEqual(report["sealed_copy"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_missing_check_fails(self):
        checks = dict.fromkeys(sealed_copy.EXPECTED - {"seals_enforced"}, True)
        with patch.object(sealed_copy.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(sealed_copy, "run", return_value=checks):
            self.assertEqual(sealed_copy.probe()["sealed_copy"], "failed")


@unittest.skipUnless(linux(), "Linux memfd required")
class StagingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "atlas"
        sealed_copy.private_fixture(self.root, sealed_copy.ORIGINAL)

    def test_sealed_bytes_match_and_resist_changes(self):
        with anchor.anchor(str(self.root)) as (fd, baseline), \
                sealed_copy.staged(fd, baseline) as (directories, sealed):
            self.assertEqual(directories, ["sub"])
            self.assertEqual(set(sealed), set(sealed_copy.ORIGINAL))
            for path, memfd in sealed.items():
                self.assertEqual(os.lseek(memfd, 0, os.SEEK_CUR), 0)
                self.assertEqual(os.pread(memfd, 1024, 0), sealed_copy.ORIGINAL[path])
                self.assertTrue(sealed_copy.seals_enforced(memfd))
            (self.root / "fixture.txt").write_bytes(b"mutated synthetic!")
            self.assertEqual(os.pread(sealed["fixture.txt"], 1024, 0), b"original synthetic")

    def assert_rejected(self, mutate):
        with anchor.anchor(str(self.root)) as (fd, baseline):
            mutate()
            with self.assertRaises((OSError, ValueError)):
                with sealed_copy.staged(fd, baseline):
                    pass

    def test_content_change_before_sealing_rejected(self):
        self.assert_rejected(lambda: (self.root / "fixture.txt").write_bytes(b"mutated synthetic!"))

    def test_ancestor_replacement_rejected(self):
        def replace():
            (self.root / "sub").rename(self.root / "moved")
            (self.root / "sub").mkdir(mode=0o700)
            (self.root / "sub" / "nested.txt").write_bytes(b"nested synthetic")
        self.assert_rejected(replace)

    def test_symlink_replacement_rejected(self):
        outside = self.root.parent / "outside.txt"
        outside.write_bytes(b"original synthetic")
        def replace():
            (self.root / "fixture.txt").unlink()
            (self.root / "fixture.txt").symlink_to(outside)
        self.assert_rejected(replace)

    def test_file_limit_enforced(self):
        with patch.object(sealed_copy, "MAX_SEALED_FILES", 1):
            self.assert_rejected(lambda: None)

    # I04 hard links: an alias outside the fixture would let a same-UID
    # writer change inspected bytes through another name.
    def test_preexisting_hard_link_outside_rejected_at_inspection(self):
        os.link(self.root / "fixture.txt", self.root.parent / "alias.txt")
        with self.assertRaises(ValueError):
            with anchor.anchor(str(self.root)):
                pass

    def test_preexisting_hard_link_inside_rejected_at_inspection(self):
        os.link(self.root / "fixture.txt", self.root / "sub" / "alias.txt")
        with self.assertRaises(ValueError):
            with anchor.anchor(str(self.root)):
                pass

    def test_hard_link_added_after_inspection_rejected_before_sealing(self):
        self.assert_rejected(lambda: os.link(self.root / "fixture.txt", self.root.parent / "alias.txt"))

    def test_descriptors_closed_on_success_and_failure(self):
        kept = []
        with anchor.anchor(str(self.root)) as (fd, baseline):
            with sealed_copy.staged(fd, baseline) as (_, sealed):
                kept.extend(sealed.values())
            with self.assertRaises(RuntimeError):
                with sealed_copy.staged(fd, baseline) as (_, sealed):
                    kept.extend(sealed.values())
                    raise RuntimeError("abort")
        for memfd in kept:
            with self.assertRaises(OSError):
                os.fstat(memfd)


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup required")
class SandboxTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = sealed_copy.probe()
        self.assertEqual(report["sealed_copy"], "observed_success", report)
        self.assertEqual(set(report["checks"]), sealed_copy.EXPECTED)

    def test_host_additions_after_inspection_not_exposed(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            root = Path(directory) / "atlas"
            sealed_copy.private_fixture(root, sealed_copy.ORIGINAL)
            with anchor.anchor(str(root)) as (fd, baseline):
                inventory = sealed_copy.expected_inventory(baseline)
                with sealed_copy.staged(fd, baseline) as (directories, sealed):
                    launch = sealed_copy.boundary(directories, sealed)
                    (root / "extra.txt").write_bytes(b"late host file")
                    result = subprocess.run(
                        sealed_copy.command(launch, inventory), cwd="/",
                        env={"LANG": "C"}, stdin=subprocess.DEVNULL, capture_output=True,
                        pass_fds=launch.pass_fds(), close_fds=True, timeout=10, check=False)
        checks = sealed_copy.decode(result)
        self.assertEqual(checks, dict.fromkeys(sealed_copy.CHILD, True))

    def test_writes_through_hard_link_after_sealing_not_exposed(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            root = Path(directory) / "atlas"
            sealed_copy.private_fixture(root, sealed_copy.ORIGINAL)
            alias = Path(directory) / "alias.txt"
            with anchor.anchor(str(root)) as (fd, baseline):
                inventory = sealed_copy.expected_inventory(baseline)
                with sealed_copy.staged(fd, baseline) as (directories, sealed):
                    launch = sealed_copy.boundary(directories, sealed)
                    os.link(root / "fixture.txt", alias)
                    with open(alias, "r+b") as out:  # same inode, no truncation
                        out.write(b"mutated synthetic!")
                    # The alias is live: the fixture name sees the new bytes.
                    self.assertEqual((root / "fixture.txt").read_bytes(), b"mutated synthetic!")
                    self.assertEqual(os.pread(sealed["fixture.txt"], 1024, 0), b"original synthetic")
                    result = subprocess.run(
                        sealed_copy.command(launch, inventory), cwd="/",
                        env={"LANG": "C"}, stdin=subprocess.DEVNULL, capture_output=True,
                        pass_fds=launch.pass_fds(), close_fds=True, timeout=10, check=False)
        self.assertEqual(sealed_copy.decode(result), dict.fromkeys(sealed_copy.CHILD, True))


if __name__ == "__main__":
    unittest.main()
