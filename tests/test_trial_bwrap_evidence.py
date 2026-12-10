import os
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_evidence as ev
import trial_storage as storage
import skills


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


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "store"
        self.backup = self.root / "backup"

    def result(self, mode="normal"):
        from test_trial_bwrap_lifecycle import LifecycleTests
        return LifecycleTests().example(mode)

    def run_case(self, mode="normal", result=None):
        with patch.object(ev.life, "capture", side_effect=streaming(result or self.result(mode))):
            return ev.run_case(self.store, self.backup, mode, "synthetic")

    def trial(self):
        return next(self.store.iterdir())

    def test_normal_persisted_and_recovered(self):
        checks = self.run_case()
        self.assertEqual(len(checks), 9)
        self.assertTrue(all(checks.values()))
        self.assertEqual(storage.inspect(self.trial())["integrity"], "verified")

    def test_timeout_partial_capture(self):
        self.assertTrue(all(self.run_case("timeout").values()))
        obs = storage.read_object(self.trial() / "evidence/synthetic-observation.json")
        self.assertEqual(obs["reason"], "timeout")
        self.assertTrue(obs["synthetic"])

    def test_output_limits_preserve_prefixes(self):
        for mode in ("stdout_limit", "stderr_limit"):
            self.assertTrue(all(self.run_case(mode).values()))
        for trial in self.store.iterdir():
            files = storage.inspect(trial)["files"]
            self.assertEqual(sum(files["synthetic-"+s+".bin"]["bytes"]
                                 for s in ("stdout", "stderr")), ev.life.LIMIT)

    def test_failed_cleanup_keeps_unsealed_bytes(self):
        result = self.result()
        result["both_pipes_eof"] = False
        checks = self.run_case(result=result)
        self.assertFalse(checks["lifecycle_passed"])
        report = storage.inspect(self.trial())
        self.assertEqual(report["integrity"], "unsealed")
        self.assertEqual(report["checkpoint"], "allocated")
        self.assertFalse(self.backup.exists())

    def test_capture_launch_is_production(self):
        # evidence inherits the lifecycle launch: a production Boundary.
        from test_trial_bwrap_lifecycle import assert_production_launch, recorder
        seen = []
        with patch.object(ev.life, "_capture_fixed", side_effect=recorder(self.result("timeout"), seen)):
            checks = ev.run_case(self.store, self.backup, "timeout", "pid:synthetic")
        self.assertTrue(all(checks.values()))
        launch, info_fd, _ = seen[0]
        assert_production_launch(self, launch, info_fd, [ev.life.PAYLOAD, "timeout", "pid:synthetic"])

    def test_writer_lock_held_during_capture(self):
        def capture(*args, sink=None):
            with self.assertRaises(skills.Invalid):
                storage.seal(self.trial())
            with self.assertRaises(skills.Invalid):
                storage.recover(self.trial(), self.backup)
            return streaming(self.result())(*args, sink=sink)
        with patch.object(ev.life, "capture", side_effect=capture):
            self.assertTrue(all(ev.run_case(self.store, self.backup, "normal", "synthetic").values()))

    def test_no_agent_trace_or_status(self):
        self.run_case()
        report = storage.inspect(self.trial())
        self.assertIsNone(report["execution_status"])
        self.assertIn("stdout.jsonl", report["missing_execution_files"])
        self.assertIn("execution.json", report["missing_execution_files"])
        self.assertEqual(report["checkpoint"], "incomplete")

    def test_recovered_copy_tampered_not_source(self):
        self.run_case()
        self.assertEqual(storage.inspect(self.trial())["integrity"], "verified")
        with self.assertRaises(skills.Invalid):
            storage.inspect(self.backup / self.trial().name)

    def test_unknown_scenario_rejected(self):
        with self.assertRaises(ValueError):
            ev.run_case(self.store, self.backup, "arbitrary", "synthetic")
        self.assertFalse(self.store.exists())

    def test_startup_failure_blocks(self):
        with patch.object(ev.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(ev, "run_case") as run:
            report = ev.evidence_probe()
        run.assert_not_called()
        self.assertEqual(report["evidence"], "not_verified")

    def test_probe_never_uses_configured_storage(self):
        with patch.object(ev.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(storage, "configured_root", side_effect=AssertionError), patch.object(ev.life, "capture", side_effect=lambda mode, ns, sink=None: streaming(self.result(mode))(sink=sink)):
            report = ev.evidence_probe()
        self.assertEqual(report["evidence"], "observed_success")
        self.assertEqual(len(report["checks"]), 45)
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_capture_error_does_not_checkpoint_completion(self):
        with patch.object(ev.life, "capture", side_effect=OSError("synthetic")), self.assertRaises(OSError):
            ev.run_case(self.store, self.backup, "normal", "synthetic")
        self.assertEqual(storage.inspect(self.trial())["checkpoint"], "allocated")
        self.assertFalse(self.backup.exists())

    def test_disk_failure_keeps_allocated_checkpoint(self):
        with patch.object(ev.life, "capture", return_value=self.result()), patch.object(ev, "put", side_effect=OSError("synthetic")), self.assertRaises(OSError):
            ev.run_case(self.store, self.backup, "normal", "synthetic")
        self.assertEqual(storage.inspect(self.trial())["checkpoint"], "allocated")
        self.assertFalse(self.backup.exists())
