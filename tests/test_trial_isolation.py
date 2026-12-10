import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_isolation as isolation


class IsolationContractTests(unittest.TestCase):
    def config(self, **kwargs):
        return isolation.IsolationConfig(**{
            "fixture": "/sandbox/atlas",
            "protected_roots": ("/host/repo", "/host/evidence", "/host/home"),
            **kwargs,
        })

    def test_default_is_blocked(self):
        report = isolation.capability_report(self.config())
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertEqual(set(report["capabilities"]), set(isolation.CAPABILITIES))
        self.assertEqual(set(report["capabilities"].values()), {"not_verified"})

    def test_claimed_verification_does_not_authorize(self):
        report = isolation.capability_report(self.config(), dict.fromkeys(isolation.CAPABILITIES, "verified"))
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_failed_capability_preserved(self):
        report = isolation.capability_report(self.config(), {"network": "failed"})
        self.assertEqual(report["capabilities"]["network"], "failed")
        self.assertFalse(report["execution_allowed"])

    def test_unknown_observations_rejected(self):
        for observations in ([], {"unknown": "verified"}, {"network": True},
                             {"network": "pass"}, {"network": None}):
            with self.subTest(observations=observations), self.assertRaises(ValueError):
                isolation.capability_report(self.config(), observations)

    def test_invalid_paths(self):
        for path in ("", "relative", "/", "//host", "/a/../b", "/a/./b", "/a//b", "/a/", "/a\x00b", None):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.config(fixture=path)

    def test_protected_paths_overlap(self):
        for root in ("/sandbox", "/sandbox/atlas", "/sandbox/atlas/child"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                self.config(protected_roots=(root,))

    def test_invalid_protected_roots(self):
        for roots in ((), [], ("/host", "/host"), ("relative",), ("/",)):
            with self.subTest(roots=roots), self.assertRaises(ValueError):
                self.config(protected_roots=roots)

    def test_unknown_backend_rejected(self):
        with self.assertRaises(ValueError):
            self.config(backend="unrestricted")

    def test_resource_limits(self):
        for value in (0, -1, True, 1.5, 301):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.config(timeout_seconds=value)
        for value in (0, -1, False, 16 * 1024 * 1024 + 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.config(max_output_bytes=value)

    def test_environment_not_inherited(self):
        with patch.dict(os.environ, {"TOKEN": "synthetic", "PATH": "/unsafe",
                                     "HOME": "/host/home", "LD_PRELOAD": "/unsafe.so"}, clear=True):
            env = isolation.child_environment()
        self.assertEqual(env, dict(isolation.ENVIRONMENT))
        self.assertNotIn("TOKEN", env)
        self.assertNotIn("LD_PRELOAD", env)
        env["HOME"] = "/changed"
        self.assertEqual(isolation.child_environment()["HOME"], "/home/synthetic")

    def test_digest_stable_and_bound(self):
        first = self.config()
        self.assertEqual(first.digest(), self.config(protected_roots=tuple(reversed(first.protected_roots))).digest())
        self.assertNotEqual(first.digest(), self.config(timeout_seconds=31).digest())
        self.assertNotEqual(first.digest(), self.config(fixture="/other/atlas").digest())
        self.assertNotEqual(first.digest(), self.config(max_output_bytes=100).digest())
        self.assertNotEqual(first.digest(), self.config(protected_roots=("/other",)).digest())

    def test_report_does_not_publish_paths(self):
        report = isolation.capability_report(self.config())
        self.assertNotIn("/host", repr(report))
        self.assertNotIn("/sandbox", repr(report))

    def test_configuration_frozen(self):
        with self.assertRaises(AttributeError):
            self.config().fixture = "/other"

    def test_invalid_config_rejected(self):
        with self.assertRaises(ValueError):
            isolation.capability_report({})
