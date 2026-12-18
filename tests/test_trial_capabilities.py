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

SHA = "ab" * 32
APPROVAL = "Decisión del usuario (2026-12-18)"
AUTH = f"{APPROVAL} autoriza el preflight real: 9.9.9 sha256={SHA}"


def verified(fingerprint):
    return {"status": "verified", "profile": "agent:preflight", "fingerprint": dict(fingerprint),
            "negative_control": "synthetic control fails when it must", "independent_verifier": "verifier report",
            "approval": APPROVAL}


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.now = cap.fingerprint("9.9.9")
        self.manifest = self.tmp / "manifest.json"
        self.manifest.write_text(json.dumps({"schema_version": 1, "agents": {"9.9.9": {"sha256": SHA}}}))

    def registry(self, names=cap.PREFLIGHT_REQUIRED, authorization=AUTH, mutate=None):
        self.count = getattr(self, "count", 0) + 1
        data = json.loads(cap.REGISTRY.read_text())
        for name in names:
            data["capabilities"][name] = verified(self.now)
        data["preflight_authorization"] = authorization
        if mutate:
            mutate(data)
        path = self.tmp / f"registry{self.count}.json"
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
        self.assertEqual(cap.gate("9.9.9", manifest=self.manifest, registry=self.registry(), current=self.now), [])

    def test_verified_preflight_still_blocks_tasks(self):
        reasons = cap.gate("9.9.9", task=True, manifest=self.manifest, registry=self.registry(), current=self.now)
        self.assertEqual(sorted(r.split(": ")[1] for r in reasons), ["credential_free_auth", "provider_channel"])

    def test_the_preflight_ignores_only_the_agent_version_but_tasks_do_not(self):
        registry = self.registry()
        other = dict(self.now, agent_version="2.1.352")
        self.assertEqual(cap.gate("9.9.9", manifest=self.manifest, registry=registry, current=other), [])
        tasks = cap.gate("9.9.9", task=True, manifest=self.manifest, registry=registry, current=other)
        self.assertTrue(any("agent_version" in r for r in tasks))
        # Every other component still invalidates the preflight (D6).
        for component in self.now:
            if component == "agent_version":
                continue
            with self.subTest(component):
                self.assertTrue(cap.gate("9.9.9", manifest=self.manifest, registry=registry,
                                         current=dict(self.now, **{component: "x"})))

    def test_the_authorization_must_name_this_exact_version_and_manifest_hash(self):
        def blocked(auth, version="9.9.9", manifest=None):
            reg = self.registry(authorization=auth)
            return cap.gate(version, manifest=manifest or self.manifest, registry=reg, current=self.now)
        self.assertEqual(blocked(AUTH), [])
        self.assertIn("no nombra", blocked(AUTH.replace(SHA, "cd" * 32))[0])             # other hash
        self.assertIn("no nombra", blocked(AUTH.replace("9.9.9", "9.9.8"))[0])            # other version
        self.assertIn("no tiene entrada válida", blocked(AUTH, version="9.9.10")[0])      # no manifest entry
        broken = self.tmp / "broken.json"
        broken.write_text("{}")
        self.assertIn("entrada válida", blocked(AUTH, manifest=broken)[0])
        self.assertIn("entrada válida", blocked(AUTH, manifest=self.tmp / "missing.json")[0])

    def test_only_the_exact_anchored_authorization_form_is_loadable(self):
        # Verifier probes: negation, version-prefix confusion, trailing hex, two pairs, newlines,
        # missing date, loose prefix. All must make the registry unusable (fail closed).
        bad = [f"{APPROVAL} NO autorizo el preflight real: 9.9.9 sha256={SHA}",
               f"# {AUTH}", AUTH + "ff", AUTH + "\n", "\n" + AUTH, AUTH + f" 9.9.9 sha256={'cd' * 32}",
               f"{APPROVAL} autoriza el preflight real: 19.9.9 sha256={SHA}x",
               f"Decisión del usuario (x autoriza el preflight real: 9.9.9 sha256={SHA}",
               f"Decisión del usuario (2026-12-18) 9.9.9 sha256={SHA}", AUTH.upper(),
               AUTH.replace("(2026-12-18)", "(18/12/2026)"), AUTH + " ", AUTH.replace(SHA, SHA.upper()), "", 7]
        for i, auth in enumerate(bad):
            with self.subTest(i=i, auth=str(auth)[:60]), self.assertRaises(cap.RegistryError):
                cap.load(self.registry(authorization=auth))

    def test_a_longer_version_never_matches_a_shorter_authorized_one(self):
        # 12.1.352 vs 2.1.352 and 2.1.3521 vs 2.1.352 (verifier F2): the version is compared exactly.
        manifest = self.tmp / "m2.json"
        manifest.write_text(json.dumps({"schema_version": 1, "agents": {"12.1.352": {"sha256": SHA},
                                                                            "2.1.3521": {"sha256": SHA}}}))
        auth = f"{APPROVAL} autoriza el preflight real: 2.1.352 sha256={SHA}"
        for version in ("12.1.352", "2.1.3521"):
            with self.subTest(version):
                reasons = cap.gate(version, manifest=manifest, registry=self.registry(authorization=auth), current=self.now)
                self.assertIn("no nombra", reasons[0])

    def test_the_manifest_hash_must_be_exactly_64_lowercase_hex(self):
        for sha in ("", "ab" * 31, "AB" * 32, "ab" * 32 + "0", "zz" * 32, 5, None, ".*"):
            path = self.tmp / "m3.json"
            path.write_text(json.dumps({"schema_version": 1, "agents": {"9.9.9": {"sha256": sha}}}))
            with self.subTest(sha=sha):
                self.assertIsNone(cap._manifest_sha("9.9.9", path))
        path.write_text(json.dumps({"schema_version": 1, "agents": {"9.9.9": {"sha256": SHA}}}))
        self.assertEqual(cap._manifest_sha("9.9.9", path), SHA)

    def test_missing_user_authorization_blocks_even_if_verified(self):
        reasons = cap.gate("9.9.9", manifest=self.manifest, registry=self.registry(authorization=None), current=self.now)
        self.assertEqual(len(reasons), 1)
        self.assertIn("autorización expresa", reasons[0])

    def test_one_missing_capability_blocks(self):
        names = [n for n in cap.PREFLIGHT_REQUIRED if n != "network_blocked"]
        reasons = cap.gate("9.9.9", manifest=self.manifest, registry=self.registry(names), current=self.now)
        self.assertEqual(reasons, ["Capacidad no verificada: network_blocked"])

    def test_each_change_returns_the_capability_to_not_verified(self):
        # D6: launcher, profile/policies (seccomp), manifest, mounts, kernel, arch, bwrap, agent.
        registry = self.registry()
        for component in self.now:
            with self.subTest(component=component):
                changed = dict(self.now, **{component: "changed"})
                # agent_version only invalidates tasks (RUNNER-BOUNDARY.md 5.5); everything else, both.
                reasons = cap.gate("9.9.9", task=component == "agent_version", manifest=self.manifest,
                                   registry=registry, current=changed)
                if component == "agent_version":
                    invalidated = [r for r in reasons if "invalidada" in r]
                    self.assertEqual(len(invalidated), len(cap.PREFLIGHT_REQUIRED))
                    self.assertTrue(all("agent_version" in r for r in invalidated))
                    continue
                self.assertEqual(len(reasons), len(cap.PREFLIGHT_REQUIRED))
                self.assertTrue(all(component in r for r in reasons))

    def test_the_fingerprint_has_exactly_the_expected_components(self):
        # Pins D6: dropping or weakening a component must fail here, not pass silently.
        self.assertEqual(cap.BOUNDARY_FILES, (
            "trial_bwrap_launcher.py", "trial_bwrap_agent_delivery.py", "trial_bwrap_anchor.py",
            "trial_bwrap_anchor_mount.py", "trial_bwrap_probe.py", "trial_bwrap_sealed_copy.py",
            "trial_bwrap_seccomp.py", "trial_bwrap_mounts.py", "trial_isolation.py"))
        self.assertEqual(set(self.now), {*cap.BOUNDARY_FILES, "manifest", "kernel", "arch", "python", "bwrap",
                                         "apparmor_restrict_userns", "memfd_noexec", "apparmor_profile",
                                         "agent_version"})
        self.assertEqual(self.now["agent_version"], "9.9.9")
        self.assertEqual(self.now["kernel"], __import__("os").uname().release)
        self.assertRegex(self.now["manifest"], "^[0-9a-f]{64}$")
        # bwrap is the binary the launcher runs, not whatever PATH offers.
        import trial_bwrap_probe
        self.assertEqual(cap.fingerprint("x", bwrap=trial_bwrap_probe.BWRAP)["bwrap"], self.now["bwrap"])

    def test_every_boundary_module_the_runner_loads_is_fingerprinted(self):
        import subprocess
        code = ("import sys; sys.path.insert(0, %r); import claude_trials; "
                "print(sorted(m for m in sys.modules if m.startswith(('trial_bwrap','trial_isolation'))))") % str(SCRIPTS)
        out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout
        loaded = {m + ".py" for m in eval(out)}
        self.assertLessEqual(loaded, set(cap.BOUNDARY_FILES) | {"trial_bwrap_launcher.py"})

    def test_a_changed_host_fact_invalidates(self):
        host = self.tmp / "fact"
        host.write_text("1\n")
        before = cap.fingerprint("1", host={"memfd_noexec": str(host)})
        host.write_text("2\n")
        after = cap.fingerprint("1", host={"memfd_noexec": str(host)})
        self.assertEqual([k for k in before if before[k] != after[k]], ["memfd_noexec"])

    def test_the_fingerprint_does_not_depend_on_path(self):
        import os
        keep = os.environ["PATH"]
        self.addCleanup(os.environ.__setitem__, "PATH", keep)
        os.environ["PATH"] = "/nonexistent"
        self.assertEqual(cap.fingerprint("9.9.9"), self.now)

    def test_the_fingerprint_follows_real_file_edits(self):
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        for name in (*cap.BOUNDARY_FILES, "agent_manifest.json"):  # every file the fingerprint reads
            (scripts / name).write_bytes((SCRIPTS / name).read_bytes())
        before = cap.fingerprint("1.0.0", scripts=scripts, bwrap="/nonexistent/bwrap")
        (scripts / "trial_bwrap_seccomp.py").write_bytes((scripts / "trial_bwrap_seccomp.py").read_bytes() + b"\n#")
        after = cap.fingerprint("1.0.0", scripts=scripts, bwrap="/nonexistent/bwrap")
        self.assertEqual([k for k in before if before[k] != after[k]], ["trial_bwrap_seccomp.py"])
        self.assertEqual(before["bwrap"], "absent")
        # A component added or removed on either side counts as a change (union, not intersection).
        registry = self.registry()
        smaller = {k: v for k, v in self.now.items() if k != "arch"}
        self.assertTrue(cap.gate("9.9.9", manifest=self.manifest, registry=registry, current=smaller))
        self.assertTrue(cap.gate("9.9.9", manifest=self.manifest, registry=registry, current=dict(self.now, extra="x")))

    def test_incomplete_or_malformed_entries_make_the_registry_unusable(self):
        def drop(field):
            return lambda d: d["capabilities"]["sealed_delivery"].pop(field)
        cases = {f"sin {f}": self.registry(mutate=drop(f)) for f in cap.EVIDENCE_FIELDS}
        cases["aprobación sin fecha"] = self.registry(mutate=lambda d: d["capabilities"]["sealed_delivery"].update(approval="Decisión del usuario (x) ok"))
        cases["aprobación sin el formato"] = self.registry(mutate=lambda d: d["capabilities"]["sealed_delivery"].update(approval="ok"))
        cases["evidencia en no verificada"] = self.registry(mutate=lambda d: d["capabilities"]["provider_channel"].update(approval=APPROVAL))
        cases["capacidad desconocida"] = self.registry(mutate=lambda d: d["capabilities"].update(extra={"status": "not_verified"}))
        cases["estado inválido"] = self.registry(mutate=lambda d: d["capabilities"]["sealed_delivery"].update(status="yes"))
        cases["autorización informal"] = self.registry(authorization="lo apruebo")
        cases["versión booleana"] = self.registry(mutate=lambda d: d.update(schema_version=True))
        for label, path in cases.items():
            with self.subTest(label), self.assertRaises(cap.RegistryError):
                cap.load(path)
            self.assertTrue(cap.gate("9.9.9", manifest=self.manifest, registry=path, current=self.now)[0].startswith("Registro de capacidades inutilizable"))

    def test_duplicate_keys_and_unreadable_files_fail_closed(self):
        dup = self.tmp / "dup.json"
        dup.write_text('{"schema_version":1,"schema_version":1,"preflight_authorization":null,"capabilities":{}}')
        for path in (dup, self.tmp / "missing.json"):
            with self.subTest(path=path.name):
                self.assertTrue(cap.gate("9.9.9", manifest=self.manifest, registry=path, current=self.now))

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
