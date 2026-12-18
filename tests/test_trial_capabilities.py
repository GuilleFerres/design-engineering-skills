import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_capabilities as cap

APPROVAL = "Decisión del usuario (2026-12-18)"


def verified(fingerprint):
    return {"status": "verified", "profile": "agent:preflight", "fingerprint": dict(fingerprint),
            "negative_control": "synthetic control fails when it must", "independent_verifier": "verifier report",
            "approval": APPROVAL}


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.now = cap.fingerprint("9.9.9")

    def registry(self, names=cap.PREFLIGHT_REQUIRED, authorization=APPROVAL, mutate=None):
        data = json.loads(cap.REGISTRY.read_text())
        for name in names:
            data["capabilities"][name] = verified(self.now)
        data["preflight_authorization"] = authorization
        if mutate:
            mutate(data)
        path = self.tmp / "registry.json"
        path.write_text(json.dumps(data))
        return path

    def test_shipped_registry_is_valid_and_blocks_everything(self):
        data = cap.load()
        self.assertEqual(set(data["capabilities"]), set(cap.TASK_REQUIRED))
        reasons = cap.gate("2.1.352")
        self.assertTrue(reasons)
        self.assertIn("Capacidad no verificada: sealed_delivery", reasons)
        # D7: tasks are blocked as well, and by more capabilities than the preflight.
        self.assertGreater(len(cap.gate("2.1.352", task=True)), len(reasons) - 1)

    def test_fully_verified_registry_with_authorization_allows_the_preflight(self):
        self.assertEqual(cap.gate("9.9.9", registry=self.registry(), current=self.now), [])

    def test_verified_preflight_still_blocks_tasks(self):
        reasons = cap.gate("9.9.9", task=True, registry=self.registry(), current=self.now)
        self.assertEqual(sorted(r.split(": ")[1] for r in reasons), ["credential_free_auth", "provider_channel"])

    def test_missing_user_authorization_blocks_even_if_verified(self):
        reasons = cap.gate("9.9.9", registry=self.registry(authorization=None), current=self.now)
        self.assertEqual(len(reasons), 1)
        self.assertIn("autorización expresa", reasons[0])

    def test_one_missing_capability_blocks(self):
        names = [n for n in cap.PREFLIGHT_REQUIRED if n != "network_blocked"]
        reasons = cap.gate("9.9.9", registry=self.registry(names), current=self.now)
        self.assertEqual(reasons, ["Capacidad no verificada: network_blocked"])

    def test_each_change_returns_the_capability_to_not_verified(self):
        # D6: launcher, profile/policies (seccomp), manifest, mounts, kernel, arch, bwrap, agent.
        registry = self.registry()
        for component in self.now:
            with self.subTest(component=component):
                changed = dict(self.now, **{component: "changed"})
                reasons = cap.gate("9.9.9", registry=registry, current=changed)
                self.assertEqual(len(reasons), len(cap.PREFLIGHT_REQUIRED))
                self.assertTrue(all(component in r for r in reasons))

    def test_the_fingerprint_follows_real_file_edits(self):
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        for name in (*cap.BOUNDARY_FILES, "agent_manifest.json"):
            (scripts / name).write_bytes((SCRIPTS / name).read_bytes())
        before = cap.fingerprint("1.0.0", scripts=scripts, bwrap="/nonexistent/bwrap")
        (scripts / "trial_bwrap_seccomp.py").write_bytes((scripts / "trial_bwrap_seccomp.py").read_bytes() + b"\n#")
        after = cap.fingerprint("1.0.0", scripts=scripts, bwrap="/nonexistent/bwrap")
        self.assertEqual([k for k in before if before[k] != after[k]], ["trial_bwrap_seccomp.py"])
        self.assertEqual(before["bwrap"], "absent")

    def test_incomplete_or_malformed_entries_make_the_registry_unusable(self):
        def drop(field):
            return lambda d: d["capabilities"]["sealed_delivery"].pop(field)
        cases = {f"sin {f}": self.registry(mutate=drop(f)) for f in cap.EVIDENCE_FIELDS}
        cases["aprobación sin el formato"] = self.registry(mutate=lambda d: d["capabilities"]["sealed_delivery"].update(approval="ok"))
        cases["evidencia en no verificada"] = self.registry(mutate=lambda d: d["capabilities"]["provider_channel"].update(approval=APPROVAL))
        cases["capacidad desconocida"] = self.registry(mutate=lambda d: d["capabilities"].update(extra={"status": "verified"}))
        cases["estado inválido"] = self.registry(mutate=lambda d: d["capabilities"]["sealed_delivery"].update(status="yes"))
        cases["autorización informal"] = self.registry(authorization="lo apruebo")
        cases["versión booleana"] = self.registry(mutate=lambda d: d.update(schema_version=True))
        for label, path in cases.items():
            with self.subTest(label), self.assertRaises(cap.RegistryError):
                cap.load(path)
            self.assertTrue(cap.gate("9.9.9", registry=path, current=self.now)[0].startswith("Registro de capacidades inutilizable"))

    def test_duplicate_keys_and_unreadable_files_fail_closed(self):
        dup = self.tmp / "dup.json"
        dup.write_text('{"schema_version":1,"schema_version":1,"preflight_authorization":null,"capabilities":{}}')
        for path in (dup, self.tmp / "missing.json"):
            with self.subTest(path=path.name):
                self.assertTrue(cap.gate("9.9.9", registry=path, current=self.now))

    def test_the_module_cannot_write_the_registry_or_start_processes(self):
        source = (SCRIPTS / "trial_capabilities.py").read_text()
        for needle in ("write_text", "write_bytes", "subprocess", "os.system", "os.exec", "open("):
            self.assertNotIn(needle, source, needle)
        self.assertFalse(re.search(r"--help|confirm", source))


class RunnerGateTests(unittest.TestCase):
    def test_the_runner_uses_the_gate_and_confirm_isolation_cannot_replace_it(self):
        import claude_trials as t
        self.assertTrue(t.preflight_gate("2.1.352"))
        source = (SCRIPTS / "claude_trials.py").read_text()
        self.assertEqual(source.count("preflight_gate("), 2)  # definition and the single use


if __name__ == "__main__":
    unittest.main()
