from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_inherited_fds as fds


class UnitTests(unittest.TestCase):
    def test_decode_requires_exact_boolean_inventory(self):
        good = {"checks": dict.fromkeys(fds.CHILD, True), "token_read": False}
        self.assertEqual(fds.decode(0, fds.json.dumps(good).encode(), b""), good)
        for data in ({"checks": {}, "token_read": False},
                     {"checks": dict.fromkeys(fds.CHILD, 1), "token_read": False},
                     {"checks": dict.fromkeys(fds.CHILD, True)}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                fds.decode(0, fds.json.dumps(data).encode(), b"")
        with self.assertRaises(ValueError):
            fds.decode(1, fds.json.dumps(good).encode(), b"")

    def test_isolated_launch_goes_through_the_closing_bootstrap(self):
        boundary = fds.boundary_probe.Boundary(("/usr/bin/bwrap", "--unshare-all"))
        isolated = fds.command(boundary, ["3"], bootstrap=True)
        control = fds.command(boundary, ["3"], bootstrap=False)
        self.assertIn(fds.anchored.BOOTSTRAP, isolated)
        self.assertNotIn(fds.anchored.BOOTSTRAP, control)
        self.assertEqual(isolated[-2:], [fds.PAYLOAD, "3"])

    def test_report_never_authorizes(self):
        report = fds.empty_report()
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertEqual(report["inherited_fds"], "not_verified")


class RealTests(unittest.TestCase):
    def test_control_without_bootstrap_uses_every_leaked_descriptor(self):
        with tempfile.TemporaryDirectory(prefix="des-fd-test-", dir="/tmp") as directory:
            observed = fds.run(Path(directory), bootstrap=False)
        self.assertTrue(observed["token_read"])
        self.assertTrue(all(observed["leaks"].values()), observed["leaks"])
        self.assertFalse(observed["checks"]["no_process_holds_leaked_descriptor"])

    def test_isolated_launch_cannot_use_any_leaked_descriptor(self):
        with tempfile.TemporaryDirectory(prefix="des-fd-test-", dir="/tmp") as directory:
            observed = fds.run(Path(directory), bootstrap=True)
        self.assertFalse(observed["token_read"])
        self.assertFalse(any(observed["leaks"].values()), observed["leaks"])
        self.assertTrue(all(observed["checks"].values()), observed["checks"])

    def test_probe_observed_success(self):
        report = fds.probe()
        self.assertEqual(report["inherited_fds"], "observed_success", report)
        self.assertEqual(set(report["checks"]), fds.EXPECTED)
        self.assertTrue(all(report["checks"].values()))


if __name__ == "__main__":
    unittest.main()
