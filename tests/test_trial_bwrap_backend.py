import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_backend as backend
from trial_isolation import CAPABILITIES


class BackendTests(unittest.TestCase):
    def success(self, name):
        return {"schema_version": 1, name: "observed_success",
                "reason": "fixed_echo_only" if name == "startup" else "synthetic_checks_only",
                "checks": dict.fromkeys(backend.EXPECTED[name], True),
                "execution_allowed": False, "boundary_verified": False}

    def run_stages(self, overrides=None):
        overrides = overrides or {}
        mocks = []
        for name in backend.ORDER:
            value = overrides.get(name, self.success(name))
            mocks.append(Mock(side_effect=value) if isinstance(value, BaseException)
                         else Mock(return_value=value))
        with patch.object(backend, "_probes", return_value=tuple(mocks)):
            result = backend.diagnose()
        return result, mocks

    def test_exact_inventory_counts(self):
        self.assertEqual([len(backend.EXPECTED[name]) for name in backend.ORDER],
                         [0, 13, 14, 25, 45])

    def test_success_never_authorizes(self):
        report, mocks = self.run_stages()
        self.assertEqual(report["diagnostics"], "observed_success")
        self.assertEqual(report["passed_checks"], 97)
        self.assertEqual(report["expected_checks"], 97)
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertEqual(report["capabilities"], dict.fromkeys(CAPABILITIES, "not_verified"))
        for mock in mocks:
            mock.assert_called_once_with()

    def test_fixed_order(self):
        calls = []
        def run(name):
            calls.append(name)
            return self.success(name)
        with patch.object(backend, "_probes", return_value=tuple(
                (lambda name=name: run(name)) for name in backend.ORDER)):
            backend.diagnose()
        self.assertEqual(calls, list(backend.ORDER))

    def test_startup_failure_stops_all_other_stages(self):
        raw = self.success("startup")
        raw["startup"] = "failed"
        report, mocks = self.run_stages({"startup": raw})
        self.assertEqual(report["diagnostics"], "failed")
        self.assertEqual(report["stopped_at"], "startup")
        self.assertEqual(report["synthetic_coverage"], [])
        for mock in mocks[1:]:
            mock.assert_not_called()

    def test_partial_failure_retains_checks_and_stops(self):
        raw = self.success("filesystem")
        raw["filesystem"] = "failed"
        raw["checks"]["fixture_modify"] = False
        report, mocks = self.run_stages({"filesystem": raw})
        self.assertEqual(report["passed_checks"], 12)
        self.assertFalse(report["stages"]["filesystem"]["checks"]["fixture_modify"])
        self.assertEqual(report["stages"]["network"]["status"], "not_run")
        for mock in mocks[2:]:
            mock.assert_not_called()

    def test_unavailable_is_not_verified(self):
        raw = self.success("network")
        raw.update(network="not_verified", checks={})
        report, _ = self.run_stages({"network": raw})
        self.assertEqual(report["diagnostics"], "not_verified")
        self.assertEqual(report["stopped_at"], "network")

    def test_missing_checks_rejected(self):
        raw = self.success("filesystem")
        del raw["checks"]["fixture_read"]
        report, _ = self.run_stages({"filesystem": raw})
        self.assertEqual(report["reason"], "probe_error")

    def test_unknown_check_rejected(self):
        raw = self.success("network")
        raw["checks"]["unknown"] = True
        report, _ = self.run_stages({"network": raw})
        self.assertEqual(report["reason"], "probe_error")

    def test_false_success_rejected(self):
        raw = self.success("processes")
        raw["checks"]["parent_private_fd_absent"] = False
        report, _ = self.run_stages({"processes": raw})
        self.assertEqual(report["reason"], "probe_error")

    def test_integer_check_rejected(self):
        raw = self.success("filesystem")
        raw["checks"]["fixture_read"] = 1
        report, _ = self.run_stages({"filesystem": raw})
        self.assertEqual(report["reason"], "probe_error")

    def test_authorization_and_schema_rejected(self):
        for field, value in (("execution_allowed", True), ("boundary_verified", True),
                             ("schema_version", True), ("schema_version", 2),
                             ("reason", "verified")):
            raw = self.success("startup")
            raw[field] = value
            with self.subTest(field=field, value=value):
                report, _ = self.run_stages({"startup": raw})
                self.assertEqual(report["reason"], "probe_error")
                self.assertFalse(report["execution_allowed"])

    def test_exception_sanitized(self):
        report, mocks = self.run_stages({"network": RuntimeError("/private/secret")})
        self.assertEqual(report["reason"], "probe_error")
        self.assertNotIn("/private/secret", json.dumps(report))
        mocks[3].assert_not_called()

    def test_interrupt_stops_sequence(self):
        report, mocks = self.run_stages({"processes": KeyboardInterrupt()})
        self.assertEqual(report["reason"], "interrupted")
        self.assertEqual(report["stopped_at"], "processes")
        mocks[4].assert_not_called()

    def test_no_caller_payload(self):
        with self.assertRaises(TypeError):
            backend.diagnose("arbitrary")
