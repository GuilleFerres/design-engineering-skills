import ipaddress
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_network_external as ext


def has_addresses():
    try:
        return all(ext.host_addresses())
    except OSError:
        return False


class UnitTests(unittest.TestCase):
    def test_decode_requires_exact_boolean_inventory(self):
        good = dict.fromkeys(ext.CHILD_CHECKS, True)
        self.assertEqual(ext.decode_checks(json.dumps(good)), good)
        for data in ({}, dict.fromkeys(ext.CHILD_CHECKS, 1),
                     dict.fromkeys(ext.CHILD_CHECKS | {"extra"}, True)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                ext.decode_checks(json.dumps(data))

    def test_dns_query_is_wire_format_for_the_token_name(self):
        query = ext.dns_query("abc123")
        self.assertEqual(struct.unpack("!HHHHHH", query[:12])[1:], (0x0100, 1, 0, 0, 0))
        self.assertIn(b"\x0ades-abc123\x07invalid\x00", query)
        self.assertEqual(query[-4:], struct.pack("!HH", 1, 1))

    def test_isolated_command_has_no_shared_network(self):
        fixture = ext.launcher.sealed_fixture([], {"f": 5})  # nothing launched
        isolated = ext.boundary_for(fixture, share_net=False)
        argv = ext.command(isolated, ("192.0.2.1", "2001:db8::1", "1", "2", "3", "4", "t"))
        self.assertEqual(isolated.profile, "production")
        self.assertIn("--unshare-all", argv)
        self.assertNotIn("--share-net", argv)
        control = ext.boundary_for(fixture, share_net=True)
        self.assertEqual(control.profile, "experimental:share_net")
        # The control differs from the isolated run by exactly one flag.
        self.assertEqual(control.args, isolated.args + ("--share-net",))

    def test_selected_addresses_are_not_loopback_or_link_local(self):
        if not has_addresses():
            self.skipTest("host without non-loopback IPv4 and global IPv6")
        for address in ext.host_addresses():
            ip = ipaddress.ip_address(address)
            self.assertFalse(ip.is_loopback or ip.is_link_local or ip.is_unspecified)

    def test_report_never_authorizes(self):
        report = ext.empty_report()
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertEqual(report["network_external"], "not_verified")


@unittest.skipUnless(has_addresses(), "host without non-loopback IPv4 and global IPv6")
class RealProbeTests(unittest.TestCase):
    def test_shared_network_control_reaches_every_receiver(self):
        observed = ext.observe(share_net=True)
        self.assertTrue(observed["positive_control"])
        self.assertTrue(all(observed["received"].values()), observed["received"])

    def test_isolated_child_reaches_no_receiver(self):
        observed = ext.observe(share_net=False)
        self.assertTrue(observed["positive_control"])
        self.assertFalse(any(observed["activity"].values()), observed["activity"])
        self.assertTrue(all(observed["child"].values()), observed["child"])

    def test_probe_observed_success(self):
        report = ext.network_external_probe()
        self.assertEqual(report["network_external"], "observed_success", report)
        self.assertTrue(all(report["checks"].values()))
        self.assertEqual(set(report["checks"]), ext.ALL_CHECKS)
        self.assertFalse(report["execution_allowed"])


if __name__ == "__main__":
    unittest.main()
