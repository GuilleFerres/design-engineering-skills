import hashlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_lifecycle as life


class LifecycleTests(unittest.TestCase):
    def example(self, mode):
        out = b"PID1_READY\n"
        if mode == "normal":
            out += b"NORMAL_DONE\n"
        else:
            out += b"CHILD_READY\nGRANDCHILD_READY\n"
            out += b"ORPHAN_READY\n" if mode == "orphan" else b"TREE_READY\n"
        err = b""
        reason = "timeout" if mode == "timeout" else "output_limit" if mode.endswith("_limit") else None
        stream = mode.split("_")[0] if mode.endswith("_limit") else None
        if stream == "stdout":
            out += b"x" * (life.LIMIT-len(out))
        elif stream == "stderr":
            err = b"x" * (life.LIMIT-len(out))
        return dict(reason=reason, returncode=-9 if reason else 0,
                    launcher_reaped=True, launcher_killed=bool(reason),
                    both_pipes_eof=True, overflow_stream=stream, stdout=out,
                    stderr=err, retained_bytes=len(out)+len(err), elapsed_seconds=1)

    def test_fixed_command(self):
        argv = life.probe_command("timeout", "net:synthetic")
        self.assertIn("--as-pid-1", argv)
        self.assertIn("--die-with-parent", argv)
        self.assertIn("--unshare-all", argv)
        self.assertNotIn("--share-net", argv)
        with self.assertRaises(ValueError):
            life.probe_command("arbitrary", "synthetic")

    def test_expected_scenarios(self):
        for mode in life.SCENARIOS:
            with self.subTest(mode=mode):
                self.assertTrue(all(life.assess(mode, self.example(mode)).values()))

    def test_missing_descendant_marker_blocks(self):
        result = self.example("timeout")
        result["stdout"] = result["stdout"].replace(b"GRANDCHILD_READY\n", b"")
        self.assertFalse(life.assess("timeout", result)["readiness_observed"])

    def test_timeout_without_kill_blocks(self):
        result = self.example("timeout")
        result["launcher_killed"] = False
        self.assertFalse(life.assess("timeout", result)["expected_stop"])

    def test_eof_and_reap_required(self):
        result = self.example("orphan")
        result.update(both_pipes_eof=False, launcher_reaped=False)
        checks = life.assess("orphan", result)
        self.assertFalse(checks["both_pipes_eof"])
        self.assertFalse(checks["launcher_reaped"])

    def test_wrong_stream_blocks(self):
        result = self.example("stderr_limit")
        result["overflow_stream"] = "stdout"
        self.assertFalse(life.assess("stderr_limit", result)["expected_stop"])

    def test_combined_limit_required(self):
        result = self.example("stdout_limit")
        result["stderr"] = b"extra"
        result["retained_bytes"] += 5
        self.assertFalse(life.assess("stdout_limit", result)["bounded_capture"])

    def test_elapsed_limit(self):
        result = self.example("timeout")
        result["elapsed_seconds"] = life.TIMEOUT + 2*life.CLEANUP
        self.assertFalse(life.assess("timeout", result)["bounded_elapsed"])

    def test_startup_failure_blocks(self):
        with patch.object(life.startup, "startup_probe", return_value={"startup": "failed"}), patch.object(life, "capture") as capture:
            report = life.lifecycle_probe()
        capture.assert_not_called()
        self.assertEqual(report["lifecycle"], "not_verified")

    def test_success_never_authorizes(self):
        with patch.object(life.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(life, "capture", side_effect=lambda mode, ns: self.example(mode)):
            report = life.lifecycle_probe()
        self.assertEqual(report["lifecycle"], "observed_success")
        self.assertEqual(len(report["checks"]), 30)
        self.assertFalse(report["boundary_verified"])
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["observations"]["normal"]["stdout_sha256"],
                         hashlib.sha256(self.example("normal")["stdout"]).hexdigest())

    def test_failed_cleanup_stops_sequence(self):
        result = self.example("normal")
        result["both_pipes_eof"] = False
        with patch.object(life.startup, "startup_probe", return_value={"startup": "observed_success"}), patch.object(life, "capture", return_value=result) as capture:
            report = life.lifecycle_probe()
        capture.assert_called_once()
        self.assertEqual(report["lifecycle"], "failed")
        self.assertFalse(report["execution_allowed"])

    def test_capture_real_bounded_subprocess(self):
        # Exercise the actual selector without Bubblewrap or descendants.
        command = [sys.executable, "-c", "import os,time; os.write(2,b'x'*8192); time.sleep(3)"]
        with patch.object(life, "probe_command", return_value=command):
            result = life.capture("stderr_limit", "synthetic")
        self.assertEqual(result["reason"], "output_limit")
        self.assertEqual(result["overflow_stream"], "stderr")
        self.assertEqual(result["retained_bytes"], life.LIMIT)
        self.assertTrue(result["launcher_reaped"])
        self.assertTrue(result["both_pipes_eof"])
