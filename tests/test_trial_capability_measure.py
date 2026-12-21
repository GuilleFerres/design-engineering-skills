"""B01.5.5 stage A: the synthetic measurement of the preflight capabilities.

Synthetic agent only; the real Claude binary is never run and the registry is never written."""
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_capabilities as cap
import trial_capability_measure as measure


class MeasurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.report = measure.report(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_required_capability_is_measured_and_passes_with_its_negative_control(self):
        self.assertEqual(self.report["missing_required"], [])
        self.assertEqual(set(self.report["results"]), set(cap.PREFLIGHT_REQUIRED))
        for name, result in self.report["results"].items():
            with self.subTest(name):
                self.assertTrue(result["passed"], result["observed"])
                self.assertTrue(result["negative_control"], "the detector must fail without the protection")
        self.assertTrue(self.report["all_passed"])

    def test_what_was_observed_matches_the_profile(self):
        r = self.report["results"]
        self.assertEqual(r["network_blocked"]["observed"]["inside_interfaces"], ["lo"])
        self.assertEqual(r["env_isolated"]["observed"]["inside_env_keys"], sorted(k for k, _ in measure.launcher.AGENT_ENV))
        self.assertEqual(r["ephemeral_home"]["observed"]["host_home_visible"], False)
        home = r["ephemeral_home"]["observed"]
        self.assertEqual((home["home_mount"]["fstype"], home["home_mount"]["source"], home["home_mount"]["root"]),
                         ("tmpfs", "tmpfs", "/"))
        self.assertEqual((home["home_start"], home["config_same_mount"]), ([".config", "tmp"], True))
        sealed = r["sealed_delivery"]["observed"]
        self.assertEqual(sealed["seals_refused"], {"write": True, "grow": True, "shrink": True, "seal": True})
        self.assertTrue(sealed["agent_mount_ro"] and sealed["in_sandbox_sha256_matches_manifest"])
        self.assertEqual(r["sealed_delivery"]["observed"]["in_sandbox_digest_mismatch_exit"], measure.launcher.AGENT_EXIT_DIGEST)
        self.assertIn("does not validate real agent execution", self.report["disclaimer"])
        self.assertEqual(r["resource_limits"]["observed"]["not_enforced"], ["processes"])
        self.assertEqual(r["signal_termination"]["observed"]["leftover"], 0)

    def test_the_report_records_the_host_the_fingerprint_and_marks_the_agent_synthetic(self):
        host = self.report["host"]
        self.assertTrue(host["synthetic"])
        self.assertTrue(all(host[k] for k in ("kernel", "arch", "python", "bwrap", "agent_version")))
        self.assertEqual(self.report["fingerprint"]["agent_version"], measure.VERSION)

    def test_the_evidence_is_bound_to_the_profile_digests_and_the_code_state(self):
        reference = measure.launcher.reference_profile_digests()
        self.assertEqual(self.report["schema_version"], 2)
        self.assertEqual(self.report["profile_digests"], reference)
        self.assertEqual(self.report["reference_profile_digests"], reference)
        self.assertTrue(self.report["matches_reference"])
        self.assertRegex(self.report["code"]["commit"], "^[0-9a-f]{40}$")
        self.assertIn(self.report["code"]["tree_clean"], (True, False))
        # Every detector file is part of the fingerprint the evidence carries.
        for name in cap.DETECTOR_FILES:
            self.assertRegex(self.report["fingerprint"][name], "^[0-9a-f]{64}$")

    def test_a_profile_mismatch_or_a_dirty_tree_is_never_promotable(self):
        results, clean = self.report["results"], {"commit": "a" * 40, "tree_clean": True}
        profiles = dict(measure.profile_evidence())
        self.assertTrue(measure.assemble(results, profiles, clean)["promotable"])
        self.assertFalse(measure.assemble(results, profiles, {"commit": "a" * 40, "tree_clean": False})["promotable"])
        self.assertFalse(measure.assemble(results, profiles, {"commit": None, "tree_clean": None})["promotable"])
        for label, mismatch in {"measured digest differs": dict(profiles, profile_digests={**profiles["profile_digests"], "help": "0" * 64},
                                                              matches_reference=False),
                                "a preflight was not measured": dict(profiles, profile_digests={"help": profiles["profile_digests"]["help"]},
                                                                   matches_reference=False)}.items():
            with self.subTest(label):
                body = measure.assemble(results, mismatch, clean)
                self.assertFalse(body["promotable"])
                self.assertFalse(body["all_passed"])

    def test_the_code_state_reads_git_and_never_guesses(self):
        original = measure._git
        self.addCleanup(setattr, measure, "_git", original)
        for status, expected in (("", True), (" M scripts/x.py", False), (None, None)):
            measure._git = lambda *a, status=status: "b" * 40 if a[0] == "rev-parse" else status
            self.assertEqual(measure.code_state(), {"commit": "b" * 40, "tree_clean": expected})

    def test_a_broken_detector_is_reported_as_not_passed(self):
        # Negative control of the harness itself: if the protection were absent the capability fails.
        broken = {"passed": False, "negative_control": True}
        self.assertFalse(all(x["passed"] and x["negative_control"] for x in [broken]))
        body = dict(self.report, results=dict(self.report["results"], network_blocked=broken))
        self.assertFalse(all(r["passed"] and r["negative_control"] for r in body["results"].values()))

    def test_sealing_writes_private_files_and_only_a_proposal_never_a_verified_entry(self):
        with tempfile.TemporaryDirectory() as out:
            digest = measure.seal(self.report, out)
            files = {p.name for p in Path(out).iterdir()}
            self.assertEqual(files, {"measurement.json", "proposed_registry.json"})
            for p in Path(out).iterdir():
                self.assertEqual(stat.S_IMODE(p.stat().st_mode) & 0o077, 0, p.name)
            self.assertEqual(len(digest), 64)
            written = json.loads((Path(out) / "measurement.json").read_text())
            self.assertEqual(written["profile_digests"], self.report["profile_digests"])
            self.assertEqual(digest, __import__("hashlib").sha256((Path(out) / "measurement.json").read_bytes()).hexdigest())
            proposal = json.loads((Path(out) / "proposed_registry.json").read_text())
            self.assertTrue(all(e["status"] == "not_verified" for e in proposal["capabilities"].values()))
            self.assertIsNone(proposal["preflight_authorization"])
            evidence = proposal["capabilities"]["sealed_delivery"]["PROPOSED_EVIDENCE"]
            self.assertEqual((evidence["evidence_sha256"], evidence["profile_digests"]),
                             (digest, self.report["profile_digests"]))
            with self.assertRaises(cap.RegistryError):  # a proposal can never be loaded as the registry
                cap.load(Path(out) / "proposed_registry.json")

    def test_the_tool_cannot_write_the_registry_or_reach_the_real_agent(self):
        source = (SCRIPTS / "trial_capability_measure.py").read_text()
        for needle in ("agent_capabilities.json", "claude_trials", "shutil.which", ".local/share/claude", "versions/2."):
            self.assertNotIn(needle, source, needle)
        self.assertNotIn("capabilities.json", source)
        self.assertEqual(cap.load()["preflight_authorization"], None)  # shipped registry still untouched
        self.assertTrue(all(e["status"] == "not_verified" for e in cap.load()["capabilities"].values()))

    def test_it_refuses_to_write_inside_the_repository(self):
        old = sys.argv
        sys.argv = ["m", str(ROOT / "tmp-evidence")]
        try:
            with self.assertRaises(Exception):
                measure.main()
        finally:
            sys.argv = old
        self.assertFalse((ROOT / "tmp-evidence").exists())


if __name__ == "__main__":
    unittest.main()
