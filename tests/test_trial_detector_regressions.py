"""B01.5.5 T18: regression tests for the findings F1 to F3 of the independent verification of dc72dbd (5.10, 5.17).

Mutants here only change the attributes of what the boundary creates INSIDE the sandbox (a file mode, a tmpfs size);
none of them binds a host directory, so nothing can be written outside the sandbox. The mutants of H7 and H8 that
did write to host directories are not reproduced here. Synthetic agent only."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import trial_bwrap_launcher as launcher
import trial_capability_measure as measure

real_derive = launcher._derive_agent


def mutate(transform):
    return mock.patch.object(launcher, "_derive_agent", lambda spec: transform(real_derive(spec)))


def replace_perms(args, before, after, following):
    """Change the --perms value that precedes `following` (an option and its operand) in the argument list."""
    out = list(args)
    for i, arg in enumerate(out):
        if arg == "--perms" and out[i + 1] == before and out[i + 2:i + 2 + len(following)] == following:
            out[i + 1] = after
            return out
    raise AssertionError("the mutation point is not in the arguments")


def drop_agent_size(args):
    out = list(args)
    for i, arg in enumerate(out):
        if arg == "--size" and out[i + 2:i + 4] == ["--tmpfs", launcher.AGENT_DIR]:
            del out[i:i + 2]
            return out
    raise AssertionError("the mutation point is not in the arguments")


def measured():
    with tempfile.TemporaryDirectory() as scratch:
        return measure.measure(scratch)


class DetectorRegressionTests(unittest.TestCase):
    def test_f1_the_executable_mode_is_pinned_and_not_just_unwritable(self):
        with mutate(lambda a: replace_perms(a, "0500", "0777", ["--file"])):
            result = measured()["sealed_delivery"]
        self.assertFalse(result["passed"])
        self.assertEqual(result["observed"]["exe_mode"], 0o777)
        self.assertIs(result["observed"]["exe_writable"], False, "the read-only mount still hides it: only the mode shows it")

    def test_f1_the_home_mode_is_pinned(self):
        with mutate(lambda a: replace_perms(a, "0700", "0777", ["--size", str(launcher.AgentLimits().home_bytes), "--tmpfs", launcher.AGENT_HOME])):
            result = measured()["ephemeral_home"]
        self.assertFalse(result["passed"])
        self.assertEqual(result["observed"]["home_mode"], 0o777)

    def test_f1_the_agent_tmpfs_must_have_the_size_of_the_executable(self):
        with mutate(drop_agent_size):
            result = measured()["sealed_delivery"]
        self.assertFalse(result["passed"])
        self.assertFalse(result["observed"]["agent_mount_ro"] is False, "it is still read-only: only the size shows it")

    def test_f1_the_unmutated_boundary_still_passes_every_new_clause(self):
        results = measured()
        for name in ("sealed_delivery", "ephemeral_home"):
            self.assertTrue(results[name]["passed"], results[name]["observed"])
        self.assertEqual(results["sealed_delivery"]["observed"]["exe_mode"], 0o500)
        self.assertEqual(results["ephemeral_home"]["observed"]["home_mode"], 0o700)

    def test_f2_the_ephemeral_home_control_exercises_every_clause_of_the_mount_check(self):
        controls = measured()["ephemeral_home"]["observed"]["home_mount_controls"]
        self.assertTrue(controls["accepts_real"])
        self.assertEqual(set(controls["rejected"]), {"host device", "sub-directory root", "not tmpfs", "not a tmpfs source",
                                                      "no size", "wrong size", "missing"})
        self.assertTrue(all(controls["rejected"].values()), controls)

    def test_f2_a_check_that_ignores_one_clause_is_noticed_by_its_control(self):
        # Mutants of the check itself: dropping any clause makes the corresponding broken mount pass the control.
        good = {"root": "/", "dev": "0:99", "opts": ["rw"], "fstype": "tmpfs", "source": "tmpfs", "super": ["rw", "size=16384k"]}
        devices = {"0:1"}
        controls = measure._home_controls(good, devices, 16 * 1024 * 1024)
        self.assertTrue(controls["accepts_real"] and all(controls["rejected"].values()))
        for broken in ({**good, "dev": "0:1"}, {**good, "root": "/x"}, {**good, "fstype": "ext4"}, {**good, "source": "/dev/x"},
                       {**good, "super": ["rw"]}, {**good, "super": ["rw", "size=1k"]}, None):
            self.assertFalse(measure._home_mount_ok(broken, devices, 16 * 1024 * 1024), broken)
        self.assertTrue(measure._home_mount_ok(good, devices, 16 * 1024 * 1024))

    def test_f3_a_probe_that_prints_nothing_valid_reads_red_and_never_raises(self):
        for source in ("#!/usr/bin/python3\nprint('not json')\n", "#!/usr/bin/python3\nimport sys\nsys.exit(3)\n",
                       "#!/usr/bin/python3\nprint('[1, 2]')\n"):
            with self.subTest(source=source), mock.patch.object(measure, "AGENT", source):
                results = measured()
            for name in ("sealed_delivery", "network_blocked", "env_isolated", "ephemeral_home", "descriptors_closed"):
                self.assertFalse(results[name]["passed"], name)

    def test_f3_the_failed_probe_default_is_never_a_pass(self):
        failed = measure._parse({"stdout": ""})
        self.assertTrue(failed["probe_failed"])
        self.assertIs(measure._parse({"stdout": '{"exe_sha256": "x"}'}).get("probe_failed"), None)
        self.assertFalse(measure._home_mount_ok(failed["home_mount"], set(), 1))
        self.assertFalse(measure._agent_mount_ok(failed["agent_mount"], 1))


class AgentMountClauseTests(unittest.TestCase):
    """Negative control of `_agent_mount_ok`, as `_home_controls` is for HOME: each way the /agent copy can stop being
    a read-only tmpfs of exactly the page-aligned size is rejected, so no clause of the check goes unexercised."""

    SIZE = 123456

    def good(self):
        return {"opts": ["ro", "nosuid", "nodev"], "fstype": "tmpfs", "super": [f"size={launcher.page_aligned(self.SIZE) // 1024}k", "mode=755"]}

    def test_the_real_shape_is_accepted_and_every_broken_shape_is_rejected(self):
        self.assertTrue(measure._agent_mount_ok(self.good(), self.SIZE))
        good = self.good()
        broken = {"writable": {**good, "opts": ["rw", "nosuid"]}, "not tmpfs": {**good, "fstype": "ext4"},
                  "no size": {**good, "super": ["mode=755"]}, "wrong size": {**good, "super": ["size=1k"]},
                  "size of another executable": {**good, "super": [f"size={launcher.page_aligned(self.SIZE * 2) // 1024}k"]},
                  "missing": None, "empty": {}}
        for name, mount in broken.items():
            with self.subTest(name):
                self.assertFalse(measure._agent_mount_ok(mount, self.SIZE))


if __name__ == "__main__":
    unittest.main()
