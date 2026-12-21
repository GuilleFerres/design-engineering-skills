"""The dedicated real-preflight command (RUNNER-BOUNDARY.md 5.5), exercised with a synthetic agent.

Claude is never run: the 'agent' is a script installed as versions/9.9.9, pinned by a patched manifest."""
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import claude_preflight as pre
import claude_trials as trials
import skills
import trial_bwrap_agent_delivery as delivery
import trial_capabilities as cap

AGENT = r'''#!/usr/bin/python3
import sys
if "--help" in sys.argv:
    print("\n".join("  " + f + " <value>" for f in %r))
    sys.exit(0)
print("9.9.9")
''' % (trials.FLAGS,)


def stat_mode(path):
    return os.stat(path).st_mode & 0o777


class PreflightCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-pre-test-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.exe = self.tmp / "versions" / "9.9.9"
        self.exe.parent.mkdir()
        self.exe.write_text(AGENT)
        self.exe.chmod(0o755)
        data = self.exe.read_bytes()
        self.sha = hashlib.sha256(data).hexdigest()
        self.manifest = {"schema_version": 1, "agents": {"9.9.9": {"sha256": self.sha, "size": len(data), "dependencies": {}}}}
        self.out = self.tmp / "evidence"

    def saved(self):
        files = sorted(self.out.glob("preflight-real-*.json"))
        self.assertEqual(len(files), 1)
        return json.loads(files[0].read_text()), files[0]

    def install(self, source):
        self.exe.write_text(source)
        data = self.exe.read_bytes()
        return {"schema_version": 1, "agents": {"9.9.9": {"sha256": hashlib.sha256(data).hexdigest(),
                                                            "size": len(data), "dependencies": {}}}}

    def run_with(self, gate=lambda version: [], manifest=None):
        manifest = manifest or self.manifest
        real = delivery.delivered
        with mock.patch.object(trials.agent_delivery, "load_manifest", return_value=manifest), \
                mock.patch.object(trials.agent_delivery, "delivered",
                                  lambda path, version, **k: real(path, version, manifest=manifest)), \
                mock.patch.object(pre.trial_capabilities, "gate", side_effect=gate):
            return pre.run(self.exe, self.out)

    def test_the_signal_handlers_of_the_caller_are_restored_after_a_run(self):
        import signal
        saved = {n: signal.signal(n, signal.SIG_DFL) for n in pre.SIGNALS}   # a known baseline, whatever ran before
        self.addCleanup(lambda: [signal.signal(n, h) for n, h in saved.items()])
        before = {n: signal.getsignal(n) for n in pre.SIGNALS}
        seen = {}
        real = pre.signal.signal

        def spy(number, handler):
            seen.setdefault(number, []).append(handler)
            return real(number, handler)
        with mock.patch.object(pre.signal, "signal", spy):
            code, report = self.run_with()                       # past the gate: the handlers are really installed
        self.assertTrue(all(len(seen[n]) >= 2 and seen[n][0] is pre._raise_interrupted for n in pre.SIGNALS), seen)
        self.assertEqual({n: signal.getsignal(n) for n in pre.SIGNALS}, before)
        self.assertEqual(report["status"], "passed", report)

    def test_the_boundary_launched_must_have_the_profile_the_gate_checked(self):
        wrong = {"help": "0" * 64, "version": "0" * 64}
        with mock.patch.object(trials.launcher, "reference_profile_digests", return_value=wrong):
            code, report = self.run_with()
        self.assertEqual(code, 1)
        self.assertNotEqual(report["status"], "passed")
        self.assertFalse(report["executed"])
        self.assertTrue(report["launch_attempted"])  # entered the boundary code, refused before running
        self.assertIn("perfil de la frontera", json.dumps(report, ensure_ascii=False))

    def test_the_report_records_the_profile_digest_of_each_launch(self):
        code, report = self.run_with()
        self.assertEqual(code, 0)
        reference = trials.launcher.reference_profile_digests()
        for name in ("help", "version"):
            self.assertEqual(report["boundary"][name]["profile_digest"], reference[name])
            self.assertNotEqual(report["boundary"][name]["profile_digest"], report["boundary"][name]["digest"])

    def test_passes_through_the_boundary_and_records_hashes_outside_the_repository(self):
        code, report = self.run_with()
        self.assertEqual((code, report["status"], report["executed"]), (0, "passed", True))
        self.assertTrue(report["version_matches"])
        for name in ("help", "version"):
            ran = report["boundary"][name]
            self.assertEqual((ran["profile"], ran["returncode"], ran["timed_out"]), ("agent:preflight", 0, False))
            self.assertEqual(ran["executable_sha256"], self.sha)
            self.assertRegex(ran["stdout_sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(report["boundary"]["version"]["stdout_sha256"], skills.sha(b"9.9.9\n"))
        saved, path = self.saved()
        self.assertEqual(saved["status"], "passed")
        self.assertIn("no valida la ejecución real", saved["disclaimer"])
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual(report["evidence_file"], path.name)

    def test_the_shipped_gate_blocks_and_nothing_is_launched(self):
        spawned = []
        original = subprocess.Popen.__init__

        def recording(self_, args, *a, **k):
            spawned.append(args[0] if isinstance(args, (list, tuple)) else args)
            original(self_, args, *a, **k)
        manifest = self.manifest
        with mock.patch.object(subprocess.Popen, "__init__", recording), \
                mock.patch.object(trials.agent_delivery, "load_manifest", return_value=manifest):
            code, report = pre.run(self.exe, self.out)   # real gate, real (unverified) registry
        self.assertEqual((code, report["status"], report["executed"]), (1, "blocked", False))
        self.assertIn("Capacidad no verificada", report["reason"])
        self.assertEqual(spawned, [])
        self.assertEqual(self.saved()[0]["status"], "blocked")

    def test_a_failing_agent_is_reported_failed_without_relaxing_anything(self):
        self.exe.write_text("#!/usr/bin/python3\nimport sys\nsys.exit(3)\n")
        data = self.exe.read_bytes()
        manifest = {"schema_version": 1, "agents": {"9.9.9": {"sha256": hashlib.sha256(data).hexdigest(),
                                                                 "size": len(data), "dependencies": {}}}}
        code, report = self.run_with(manifest=manifest)
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertEqual(report["boundary"]["help"]["returncode"], 3)
        self.assertIn("no se relajó", report["reason"])

    def test_each_attempt_writes_its_own_report_so_a_blocked_one_does_not_hide_a_later_run(self):
        # blocked first (shipped gate), then an authorized run into the same directory
        manifest = self.manifest
        with mock.patch.object(trials.agent_delivery, "load_manifest", return_value=manifest):
            self.assertEqual(pre.run(self.exe, self.out)[1]["status"], "blocked")
        self.assertEqual(self.run_with()[1]["status"], "passed")
        reports = sorted(self.out.glob("preflight-real-*.json"))
        self.assertEqual(len(reports), 2)
        self.assertEqual({json.loads(p.read_text())["status"] for p in reports}, {"blocked", "passed"})

    def test_an_agent_that_exits_non_zero_or_floods_or_has_a_broken_help_is_never_passed(self):
        cases = {
            "exit1": AGENT.replace('print("9.9.9")', 'print("9.9.9"); sys.exit(1)'),
            "flood": AGENT.replace("    sys.exit(0)\n", '    sys.stdout.write(" " * 400000)\n    sys.exit(0)\n'),
            "help": AGENT.replace("%s" % (trials.FLAGS,), "('--print',)"),
            "timeout": AGENT.replace('print("9.9.9")', 'import time; time.sleep(60)'),
        }
        for name, source in cases.items():
            with self.subTest(name):
                self.out = self.tmp / f"evidence-{name}"
                manifest = self.install(source)
                if name == "timeout":
                    real = trials.launcher.agent
                    patcher = mock.patch.object(trials.launcher, "agent", lambda **k: real(
                        **k, limits=trials.launcher.AgentLimits(timeout_s=2)))
                    patcher.start()
                    self.addCleanup(patcher.stop)
                code, report = self.run_with(manifest=manifest)
                self.assertEqual((code, report["status"]), (1, "failed"), report)
                self.assertTrue(report["executed"])

    def test_an_unexpected_error_after_launch_still_leaves_a_failed_report(self):
        with mock.patch.object(trials, "boundary_preflight", side_effect=RuntimeError("boom")), \
                mock.patch.object(pre.trial_capabilities, "gate", return_value=[]):
            code, report = pre.run(self.exe, self.out)
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertEqual(self.saved()[0]["status"], "failed")

    def test_the_evidence_directory_must_be_private_and_the_agent_a_real_file(self):
        loose = self.tmp / "loose"
        loose.mkdir(mode=0o755)
        loose.chmod(0o755)
        with self.assertRaises(skills.Invalid):
            pre.run(self.exe, loose)
        self.assertEqual(list(loose.iterdir()), [])
        self.assertEqual(stat_mode(self.out) if self.run_with()[0] == 0 else None, 0o700)
        with self.assertRaises(skills.Invalid):
            pre.run(self.tmp / "versions", self.tmp / "ev2")   # a directory is not an executable
        (self.tmp / "versions" / "1.2.3").mkdir()
        with self.assertRaises(skills.Invalid):
            pre.run(self.tmp / "versions" / "1.2.3", self.tmp / "ev3")   # named like a version, still a directory

    def test_inside_claude_code_the_command_ends_with_a_clean_error(self):
        env = dict(os.environ, CLAUDECODE="1")
        done = subprocess.run([sys.executable, str(SCRIPTS / "claude_preflight.py"), "--executable", str(self.exe),
                               "--evidence-dir", str(self.out)], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 1)
        self.assertIn("Error: Ejecuta desde una terminal independiente", done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertFalse(self.out.exists())

    def run_blocked_by_gate(self):
        self.out = self.tmp / "evidence-gate"
        with mock.patch.object(trials.agent_delivery, "load_manifest", return_value=self.manifest):
            return pre.run(self.exe, self.out)[1]

    def test_a_version_missing_from_the_manifest_is_blocked_by_the_boundary(self):
        code, report = self.run_with(manifest={"schema_version": 1, "agents": {}})
        self.assertEqual((code, report["status"], report["executed"]), (1, "blocked", False))
        self.assertTrue(report["reason"].startswith("Frontera:"))
        self.assertTrue(report["launch_attempted"])   # the boundary was entered, whatever it managed to run
        self.assertFalse(self.run_blocked_by_gate()["launch_attempted"])

    def test_a_wrong_version_output_fails(self):
        self.exe.write_text(AGENT.replace('print("9.9.9")', 'print("0.0.1")'))
        data = self.exe.read_bytes()
        manifest = {"schema_version": 1, "agents": {"9.9.9": {"sha256": hashlib.sha256(data).hexdigest(),
                                                                 "size": len(data), "dependencies": {}}}}
        code, report = self.run_with(manifest=manifest)
        self.assertEqual((code, report["status"], report["version_matches"]), (1, "failed", False))

    def test_the_evidence_cannot_go_inside_the_repository_and_the_agent_must_exist(self):
        with self.assertRaises(skills.Invalid):
            pre.run(self.exe, ROOT / "evidence-inside")
        self.assertFalse((ROOT / "evidence-inside").exists())
        with self.assertRaises(skills.Invalid):
            pre.run(self.tmp / "missing", self.out)

    def test_the_command_line_is_closed(self):
        parser_source = (SCRIPTS / "claude_preflight.py").read_text()
        self.assertEqual(sorted(re.findall(r'add_argument\("(--[a-z-]+)"', parser_source)),
                         ["--evidence-dir", "--executable"])
        done = subprocess.run([sys.executable, str(SCRIPTS / "claude_preflight.py"), "--executable", str(self.exe),
                               "--evidence-dir", str(self.out), "--prompt", "hola"], capture_output=True, text=True,
                              env={k: v for k, v in os.environ.items() if k != "CLAUDECODE"})
        self.assertEqual(done.returncode, 2)
        self.assertFalse(self.out.exists())

    def test_it_has_no_other_way_to_start_a_process_nor_to_find_the_agent(self):
        path = SCRIPTS / "claude_preflight.py"
        tree = ast.parse(path.read_text())
        imports = {n.names[0].name for n in ast.walk(tree) if isinstance(n, ast.Import)}
        self.assertEqual(imports, {"argparse", "datetime", "json", "os", "signal", "sys", "time", "uuid", "claude_trials", "skills",
                                   "trial_bwrap_agent_delivery", "trial_capabilities", "trial_storage"})
        source = path.read_text()
        for needle in ("subprocess", "shutil", "which(", "os.exec", "os.system", "os.spawn", "os.fork", "Popen",
                       "__import__", "eval(", "exec(", "agent_capabilities", "write_text"):
            self.assertNotIn(needle, source, needle)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "claude_trials":
                self.assertIn(node.attr, {"agent_version", "boundary_preflight", "turn_mode"})


if __name__ == "__main__":
    unittest.main()
