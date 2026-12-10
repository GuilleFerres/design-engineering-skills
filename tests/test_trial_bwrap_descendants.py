import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_descendants as desc
import trial_bwrap_network as net
import trial_bwrap_network_external as ext


def boundary():
    return net.launcher.production(fixture=net.launcher.sealed_fixture([], {"f": 5}))


class UnitTests(unittest.TestCase):
    def test_at_depth_only_rewrites_the_payload_after_separator(self):
        # Legacy shape without the bootstrap (no probe builder returns it since 9b.4).
        argv = ["/usr/bin/bwrap", "--unshare-all", "--", "/usr/bin/python3", "-I", "-B", "-c", "CODE", "a", "b"]
        out = desc.at_depth(argv, 2)
        self.assertEqual(out[:3], argv[:3])
        self.assertEqual(out[3:9], ["/usr/bin/python3", "-I", "-B", "-c", desc.RELAY, "2"])
        self.assertEqual(out[9:], ["CODE", "a", "b"])
        self.assertEqual(desc.at_depth(argv, 0), argv)

    def test_at_depth_rejects_an_unexpected_payload_shape(self):
        bootstrapped = ["bwrap", "--", "/usr/bin/python3", "-I", "-B", "-c", desc.BOOTSTRAP, "CODE"]
        for argv in (["bwrap", "/bin/sh"], ["bwrap", "--", "/bin/sh", "-c", "x"], bootstrapped):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                desc.at_depth(argv, 1)

    def test_descend_restores_the_builder(self):
        original = net.probe_command
        with desc.descend(net, "probe_command", 1) as relayed:
            self.assertIn(desc.RELAY, net.probe_command(boundary(), ["x"]))
        self.assertEqual(len(relayed), 1)
        self.assertIs(net.probe_command, original)

    def test_relay_runs_after_the_bootstrap(self):
        # D6: the relay goes through the launcher's Relay variant, after BOOTSTRAP,
        # so intermediate processes also start with descriptors above 2 closed.
        with desc.descend(net, "probe_command", 2) as relayed:
            argv = net.probe_command(boundary(), ["x"])
        separator = argv.index("--")
        self.assertEqual(argv[separator + 1:], ["/usr/bin/python3", "-I", "-B", "-c", desc.BOOTSTRAP,
                                                desc.RELAY, "2", net.PAYLOAD, "x"])
        self.assertEqual(argv[:separator], list(boundary().args))
        self.assertEqual(relayed, [argv])

    def test_filesystem_is_relayed_after_the_bootstrap(self):
        # 9b.4 group 4: filesystem takes a Boundary, so it uses the Relay
        # variant (D6) and keeps its ro_bind_fixture variant.
        fs = desc.filesystem
        with desc.descend(fs, "probe_command", 1) as relayed:
            argv = fs.probe_command(fs.boundary("/tmp/synthetic/atlas"), "/tmp/e", "/tmp/v")
        separator = argv.index("--")
        self.assertEqual(argv[separator + 1:], ["/usr/bin/python3", "-I", "-B", "-c", desc.BOOTSTRAP,
                                                desc.RELAY, "1", fs.PAYLOAD, "/tmp/e", "/tmp/v"])
        self.assertEqual(argv[:separator], list(fs.boundary("/tmp/synthetic/atlas").args))
        self.assertEqual(relayed, [argv])

    def test_relay_keeps_the_probe_variants(self):
        control = ext.experiments.build(fixture=boundary().spec.fixture, variants=(ext.experiments.ShareNet(),),
                                        justification="unit test of the relay wrapper")
        with desc.descend(ext, "command", 1):
            argv = ext.command(control, ["a"])
        self.assertEqual(argv[:argv.index("--")], list(control.args))
        self.assertIn("--share-net", argv)

    def test_builder_not_called_is_not_relayed(self):
        with desc.descend(net, "probe_command", 1) as relayed:
            pass
        self.assertEqual(relayed, [])

    def test_witness_runs_behind_the_bootstrap(self):
        seen = []
        def fake_run(argv, **kwargs):
            seen.append((argv, kwargs["pass_fds"]))
            return desc.subprocess.CompletedProcess(argv, 0, b"2\n", b"")
        with patch.object(desc.subprocess, "run", side_effect=fake_run):
            self.assertEqual(desc.witness(2), 2)
        argv, pass_fds = seen[0]
        tail = ["-c", desc.BOOTSTRAP, desc.RELAY, "2", desc.WITNESS]
        self.assertEqual(argv[-len(tail):], tail)
        self.assertIn("--seccomp", argv)
        self.assertTrue(pass_fds)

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

    def test_intermediate_relay_starts_with_descriptors_closed(self):
        # D6 meaning change: with a descriptor leaked on purpose, the relay
        # behind the bootstrap holds only 0-2; the legacy order inherits it.
        code = "import os; print(sorted(os.listdir('/proc/%d/fd' % os.getppid()), key=int))"
        leak = os.open("/dev/null", os.O_RDONLY)
        self.addCleanup(os.close, leak)
        seen = {}
        with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                desc.launcher.synthetic_fixture(Path(directory) / "atlas", {"f": b"x"}) as sealed:
            for name, extra in (("after_bootstrap", ()), ("legacy_order", (desc.experiments.NoBootstrap(),))):
                boundary = desc.experiments.build(
                    fixture=sealed, variants=(desc.experiments.Relay(1), desc.experiments.LeakedFds((leak,)), *extra),
                    justification="D6 relay descriptor test")
                result = subprocess.run(boundary.python(code), cwd="/", env={"LANG": "C"},
                                        stdin=subprocess.DEVNULL, capture_output=True,
                                        pass_fds=boundary.pass_fds(), close_fds=True, timeout=10, check=False)
                self.assertEqual((result.returncode, result.stderr), (0, b""), name)
                seen[name] = result.stdout
        self.assertEqual(seen["after_bootstrap"], b"['0', '1', '2']\n")
        self.assertNotEqual(seen["legacy_order"], seen["after_bootstrap"])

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
