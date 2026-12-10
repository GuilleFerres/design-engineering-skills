from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_descendants as desc
import trial_bwrap_network as net
import trial_bwrap_network_external as ext


class UnitTests(unittest.TestCase):
    def test_at_depth_only_rewrites_the_payload_after_separator(self):
        argv = ["/usr/bin/bwrap", "--unshare-all", "--", "/usr/bin/python3", "-I", "-B", "-c", "CODE", "a", "b"]
        out = desc.at_depth(argv, 2)
        self.assertEqual(out[:3], argv[:3])
        self.assertEqual(out[3:9], ["/usr/bin/python3", "-I", "-B", "-c", desc.RELAY, "2"])
        self.assertEqual(out[9:], ["CODE", "a", "b"])
        self.assertEqual(desc.at_depth(argv, 0), argv)

    def test_at_depth_rejects_an_unexpected_payload_shape(self):
        for argv in (["bwrap", "/bin/sh"], ["bwrap", "--", "/bin/sh", "-c", "x"]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                desc.at_depth(argv, 1)

    def test_descend_restores_the_builder(self):
        original = net.probe_command
        with desc.descend(net, "probe_command", 1) as relayed:
            boundary = net.launcher.production(fixture=net.launcher.sealed_fixture([], {"f": 5}))
            self.assertIn(desc.RELAY, net.probe_command(boundary, ["x"]))
        self.assertEqual(len(relayed), 1)
        self.assertIs(net.probe_command, original)

    def test_report_never_authorizes(self):
        report = desc.empty_report()
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertEqual(report["descendants"], "not_verified")


class RealTests(unittest.TestCase):
    def test_witness_sees_the_requested_depth(self):
        for depth in (0, 1, 2):
            with self.subTest(depth=depth):
                self.assertEqual(desc.witness(depth), depth)

    def test_detector_still_sees_a_leak_from_a_grandchild(self):
        if not all(ext.host_addresses()):
            self.skipTest("host without non-loopback IPv4 and global IPv6")
        with desc.descend(ext, "command", 2):
            observed = ext.observe(share_net=True)
        self.assertTrue(all(observed["received"].values()), observed["received"])

    def test_probe_observed_success(self):
        report = desc.descendants_probe()
        self.assertEqual(report["descendants"], "observed_success", report)
        self.assertEqual(set(report["checks"]), desc.expected_checks())
        self.assertTrue(all(report["checks"].values()))
        self.assertFalse(report["execution_allowed"])


if __name__ == "__main__":
    unittest.main()
