import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_integration as integration
import trial_storage as storage
from trial_bwrap_supervisor import ResourcePolicy


def streaming(result):
    """Mock capture that emulates write-through of retained bytes."""
    def capture(*args, sink=None, **kwargs):
        if sink is None and len(args) >= 3:
            sink = args[2]
        if sink is not None:
            for stream in ("stdout", "stderr"):
                sink[stream].write(result[stream])
                sink[stream].flush()
        return result
    return capture


class IntegrationTests(unittest.TestCase):
    def result(self):
        raw = json.dumps({"type": "system", "subtype": "synthetic_checks",
                          "checks": dict.fromkeys(integration.CHILD_CHECKS, True)}).encode()+b"\n"
        return dict(stdout=raw, stderr=b"", retained_bytes=len(raw),
                    reason="tool_call_threshold", observed_unique_calls_until_stop=2,
                    count_complete=False, enforcement_verified=False, pid1_identified=True,
                    pid1_signal_sent=True, returncode=137, pid1_exit_observed=True,
                    launcher_reaped=True, launcher_killed=False, both_pipes_eof=True,
                    elapsed_seconds=1)

    def test_assessment_success(self):
        self.assertTrue(all(integration.assess(self.result(), ResourcePolicy(max_calls=2)).values()))

    def test_wrong_threshold_rejected(self):
        result = self.result()
        result["observed_unique_calls_until_stop"] = 1
        self.assertFalse(integration.assess(result, ResourcePolicy(max_calls=2))["threshold_observed"])

    def test_missing_mount_report_rejected(self):
        result = self.result()
        result["stdout"] = b"invalid"
        self.assertFalse(integration.assess(result, ResourcePolicy(max_calls=2))["fixture_mount_readonly"])

    def test_unverified_cleanup_rejected(self):
        result = self.result()
        result["both_pipes_eof"] = False
        self.assertFalse(integration.assess(result, ResourcePolicy(max_calls=2))["both_pipes_eof"])

    def test_fallback_rejected(self):
        result = self.result()
        result["launcher_killed"] = True
        self.assertFalse(integration.assess(result, ResourcePolicy(max_calls=2))["no_launcher_fallback"])

    def test_startup_failure_blocks(self):
        with patch.object(integration.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(integration, "run") as run:
            report = integration.integration_probe()
        run.assert_not_called()
        self.assertEqual(report["integration"], "not_verified")

    def test_exact_inventory_required(self):
        with patch.object(integration.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(integration, "run", return_value={"fake": True}):
            report = integration.integration_probe()
        self.assertEqual(report["integration"], "failed")

    def test_success_never_authorizes(self):
        with patch.object(integration.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(integration, "run", return_value=dict.fromkeys(integration.EXPECTED, True)):
            report = integration.integration_probe()
        self.assertEqual(report["integration"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_persistence_with_mock_capture(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            base = Path(directory)
            runtime = base / "runtime"
            runtime.mkdir()
            with patch.object(integration.mounts, "RUNTIME", ((str(runtime), "/usr"),)), patch.object(integration.life, "_capture_fixed", side_effect=streaming(self.result())):
                checks = integration.run(base)
            self.assertEqual(set(checks), integration.EXPECTED)
            self.assertTrue(all(checks.values()))

    def test_capture_launch_unchanged_until_group_4(self):
        # Integration still builds its own argv (group 4, not migrated yet):
        # the adapter passes exactly that argv and only the info descriptor.
        import os
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            base = Path(directory)
            runtime = base / "runtime"
            runtime.mkdir()
            seen = []
            def capture(factory, policy, sink):
                r, w = os.pipe()
                try:
                    seen.append((factory(w), w))
                finally:
                    os.close(r)
                    os.close(w)
                return streaming(self.result())(sink=sink)
            with patch.object(integration.mounts, "RUNTIME", ((str(runtime), "/usr"),)), patch.object(integration.life, "_capture_fixed", side_effect=capture):
                integration.run(base)
        launch, w = seen[0]
        self.assertIs(type(launch), integration.life.Launch)
        self.assertEqual(launch.pass_fds, (w,))
        self.assertIsNone(launch.profile)
        self.assertEqual(launch.argv[:launch.argv.index("--")][-1:], ["/"])
        self.assertIn(str(w), launch.argv)
        self.assertEqual(launch.argv[-3], integration.PAYLOAD)

    def test_failure_remains_unsealed(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            base = Path(directory)
            runtime = base / "runtime"
            runtime.mkdir()
            result = self.result()
            result["pid1_exit_observed"] = False
            with patch.object(integration.mounts, "RUNTIME", ((str(runtime), "/usr"),)), patch.object(integration.life, "_capture_fixed", side_effect=streaming(result)):
                checks = integration.run(base)
            self.assertFalse(checks["namespace_exit_observed"])
            trial = next((base / "store").iterdir())
            self.assertEqual(storage.inspect(trial)["integrity"], "unsealed")
            self.assertEqual(list((base / "backup").iterdir()), [])

    def test_command_fixed_payload(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            base = Path(directory)
            for name in ("atlas", "protected", "runtime"):
                (base / name).mkdir()
            config = integration.IsolationConfig(str(base/"atlas"), (str(base/"protected"),))
            with patch.object(integration.mounts, "RUNTIME", ((str(base/"runtime"), "/usr"),)):
                plan = integration.mounts.build_plan(config)
                args = integration.command(config, plan, "pid:synthetic", base/"protected/secret", 9)
            self.assertIn("--unshare-all", args)
            self.assertNotIn("--as-pid-1", args)
            self.assertIn("--disable-userns", args)
            self.assertIn(integration.PAYLOAD, args)
            self.assertNotIn("--share-net", args)

    def test_exception_sanitized(self):
        with patch.object(integration.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(integration, "run", side_effect=OSError("/private/path")):
            report = integration.integration_probe()
        self.assertEqual(report["reason"], "integration_error")
        self.assertNotIn("/private/path", repr(report))
