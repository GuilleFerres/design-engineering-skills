import json
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from contextlib import ExitStack
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_network as net


class NetworkProbeTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(net.startup, "startup_probe", return_value={"startup": "observed_success"})
        p.start()
        self.addCleanup(p.stop)

    def result(self, checks=None):
        data = dict.fromkeys(net.CHILD_CHECKS, True) if checks is None else checks
        observed = dict.fromkeys(net.ERRNO_CHECKS, "ECONNREFUSED")
        payload = {"checks": data, "errno": observed}
        return subprocess.CompletedProcess([], 0, json.dumps(payload).encode(), b"")

    def test_startup_failure_blocks(self):
        with patch.object(net.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(net.subprocess, "run") as run:
            report = net.network_probe()
        run.assert_not_called()
        self.assertEqual(report["network"], "not_verified")
        self.assertFalse(report["execution_allowed"])

    def test_fixed_command(self):
        args = ["synthetic"]
        boundary = net.launcher.production(fixture=net.launcher.sealed_fixture([], {"f": 5}))  # nothing launched
        argv = net.probe_command(boundary, args)
        self.assertEqual(boundary.profile, "production")
        self.assertIn("--unshare-all", argv)
        self.assertIn("--seccomp", argv)
        self.assertNotIn("--share-net", argv)
        self.assertNotIn("--bind", argv)
        self.assertEqual(argv[-1], "synthetic")

    def test_decode_requires_exact_boolean_inventory(self):
        for data in ({}, dict.fromkeys(net.CHILD_CHECKS, 1),
                     dict.fromkeys(net.CHILD_CHECKS | {"extra"}, True)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                net.decode_checks(data)
        checks, observed = net.decode(self.result().stdout)
        self.assertEqual(checks, dict.fromkeys(net.CHILD_CHECKS, True))
        self.assertEqual(set(observed), net.ERRNO_CHECKS)

    def test_decode_requires_exact_errno_inventory(self):
        good = dict.fromkeys(net.ERRNO_CHECKS, "ECONNREFUSED")
        checks = dict.fromkeys(net.CHILD_CHECKS, True)
        for observed in ({}, dict(good, extra=None), dict(good, tcp_ipv4_blocked=111)):
            with self.subTest(observed=observed), self.assertRaises(ValueError):
                net.decode(json.dumps({"checks": checks, "errno": observed}))
        with self.assertRaises(ValueError):
            net.decode(json.dumps(checks))  # legacy flat format

    def test_ipv4_positive_controls(self):
        with ExitStack() as stack:
            for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
                s = net.receiver(stack, socket.AF_INET, kind, ("127.0.0.1", 0))
                self.assertTrue(net.positive_control(s, b"synthetic"))
                self.assertFalse(net.select.select([s], [], [], 0)[0])

    def mocked_report(self, result=None, activity=False, control=True, error=None):
        # No kernel namespaces or sockets needed for report-path unit tests.
        from unittest.mock import MagicMock
        listeners = []
        for port in range(6):
            listener = MagicMock()
            listener.getsockname.return_value = ("localhost", 10000 + port)
            listeners.append(listener)
        with patch.object(net, "receiver", side_effect=listeners), \
             patch.object(net, "positive_control", return_value=control), \
             patch.object(net.os, "readlink", return_value="net:[123]"), \
             patch.object(net.select, "select", return_value=([listeners[0]] if activity else [], [], [])), \
             patch.object(net.subprocess, "run", return_value=result or self.result(), side_effect=error) as run:
            report = net.network_probe()
        return report, run

    def test_success_never_authorizes(self):
        report, run = self.mocked_report()
        self.assertEqual(report["network"], "observed_success")
        self.assertEqual(len(report["checks"]), 14)
        self.assertFalse(report["boundary_verified"])
        self.assertFalse(report["execution_allowed"])
        self.assertTrue(run.call_args.kwargs["close_fds"])

    def test_host_activity_blocks(self):
        report, _ = self.mocked_report(activity=True)
        self.assertEqual(report["reason"], "host_activity_detected")
        self.assertFalse(report["checks"]["tcp_ipv4_host_no_activity"])

    def test_failed_control_blocks(self):
        report, run = self.mocked_report(control=False)
        self.assertEqual(report["reason"], "host_control_failed")
        run.assert_not_called()

    def test_failed_child_check(self):
        checks = dict.fromkeys(net.CHILD_CHECKS, True)
        checks["network_namespace_distinct"] = False
        report, _ = self.mocked_report(result=self.result(checks))
        self.assertEqual(report["network"], "failed")

    def test_timeout_and_invalid_output(self):
        report, _ = self.mocked_report(error=subprocess.TimeoutExpired([], 10))
        self.assertEqual(report["reason"], "payload_timeout")
        report, _ = self.mocked_report(result=self.result({}))
        self.assertEqual(report["reason"], "payload_invalid")

    def test_unavailable_receiver_is_not_verified(self):
        with patch.object(net, "receiver", side_effect=OSError("synthetic")), patch.object(net.subprocess, "run") as run:
            report = net.network_probe()
        self.assertEqual(report["network"], "not_verified")
        run.assert_not_called()


@unittest.skipUnless(sys.platform == "linux" and net.startup.startup_probe()["startup"] == "observed_success",
                     "Bubblewrap startup required")
class ErrnoEquivalenceTests(unittest.TestCase):
    """9b.6: seccomp and the bootstrap do not change why each attempt fails."""

    def test_same_errno_as_the_pre_launcher_control(self):
        production = net.network_probe()
        control = net.network_probe(net.control_boundary)
        self.assertEqual(production["network"], "observed_success", production)
        self.assertEqual(control["network"], "observed_success", control)
        self.assertEqual(production["checks"], control["checks"])
        self.assertEqual(production["observations"], control["observations"])

    def test_control_profile(self):
        boundary = net.control_boundary(net.launcher.sealed_fixture([], {"f": 5}))
        self.assertEqual(boundary.profile, "experimental:no_bootstrap+no_seccomp")
