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

    def run_with(self, gate=lambda version: [], manifest=None):
        manifest = manifest or self.manifest
        real = delivery.delivered
        with mock.patch.object(trials.agent_delivery, "load_manifest", return_value=manifest), \
                mock.patch.object(trials.agent_delivery, "delivered",
                                  lambda path, version, **k: real(path, version, manifest=manifest)), \
                mock.patch.object(pre.trial_capabilities, "gate", side_effect=gate):
            return pre.run(self.exe, self.out)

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
        saved = json.loads((self.out / "preflight-real.json").read_text())
        self.assertEqual(saved["status"], "passed")
        self.assertIn("no valida la ejecución real", saved["disclaimer"])
        self.assertEqual((self.out / "preflight-real.json").stat().st_mode & 0o077, 0)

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
        self.assertEqual(json.loads((self.out / "preflight-real.json").read_text())["status"], "blocked")

    def test_a_failing_agent_is_reported_failed_without_relaxing_anything(self):
        self.exe.write_text("#!/usr/bin/python3\nimport sys\nsys.exit(3)\n")
        data = self.exe.read_bytes()
        manifest = {"schema_version": 1, "agents": {"9.9.9": {"sha256": hashlib.sha256(data).hexdigest(),
                                                                 "size": len(data), "dependencies": {}}}}
        code, report = self.run_with(manifest=manifest)
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertEqual(report["boundary"]["help"]["returncode"], 3)
        self.assertIn("no se relajó", report["reason"])

    def test_a_version_missing_from_the_manifest_is_blocked_by_the_boundary(self):
        code, report = self.run_with(manifest={"schema_version": 1, "agents": {}})
        self.assertEqual((code, report["status"], report["executed"]), (1, "blocked", False))
        self.assertTrue(report["reason"].startswith("Frontera:"))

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
        self.assertEqual(imports, {"argparse", "json", "os", "sys", "time", "claude_trials", "skills",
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
