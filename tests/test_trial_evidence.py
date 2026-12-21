"""B01.5.5 T19: the persistent evidence store (RUNNER-BOUNDARY.md 5.18). Pure file tests, no sandbox, no agent."""
import hashlib
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import skills
import trial_capabilities as cap
import trial_capability_measure as measure
import trial_evidence as ev

SHA = "a" * 64


def body(**extra):
    base = {"schema_version": 2, "stage": "A", "fingerprint": {"manifest": SHA}, "profile_digests": {"help": "b" * 64, "version": "c" * 64},
            "reference_profile_digests": {"help": "b" * 64, "version": "c" * 64},
            "host": {"kernel": "7.0.0", "arch": "x86_64", "python": "3.12.3", "bwrap": "bubblewrap 0.9.0",
                     "agent_version": "9.9.9", "synthetic": True},
            "results": {"sealed_delivery": {"passed": True, "negative_control": True, "observed": {"x": 1}}},
            "promotable": True, "all_passed": True}
    return {**base, **extra}


CLEAN = ("0123456789abcdef" * 2 + "01234567", True, None)
DIRTY = ("0123456789abcdef" * 2 + "01234567", False, "d" * 64)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-evidence-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.root = self.tmp / "evidence"
        patch = mock.patch.object(ev, "code_binding", return_value=CLEAN)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, kind="experimental", **extra):
        return ev.write(kind, body(**extra), root=self.root)

    # --- layout, binding, privacy ---------------------------------------------------------------------------
    def test_an_entry_is_two_private_files_in_a_private_directory_and_is_indexed(self):
        stored = self.put()
        directory = Path(stored["dir"])
        self.assertEqual(sorted(p.name for p in directory.iterdir()), ["binding.json", "report.json"])
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        for name in ("binding.json", "report.json"):
            self.assertEqual(stat.S_IMODE((directory / name).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
        self.assertEqual(ev.verify(self.root), [])
        self.assertRegex(directory.name, r"^\d{8}T\d{6}Z-0123456-[0-9a-f]{8}$")

    def test_the_report_is_the_exact_measurement_so_its_hash_is_the_registry_evidence_hash(self):
        stored = self.put()
        data = (Path(stored["dir"]) / "report.json").read_bytes()
        self.assertEqual(data, skills.json_bytes(body()))
        self.assertEqual(stored["report_sha256"], hashlib.sha256(data).hexdigest())

    def test_the_binding_has_exactly_the_closed_fields_and_binds_commit_profile_detectors_and_environment(self):
        binding = json.loads((Path(self.put()["dir"]) / "binding.json").read_text())
        self.assertEqual(set(binding), set(ev.BINDING_FIELDS))
        self.assertEqual(set(binding["environment"]), set(ev.ENVIRONMENT_FIELDS))
        self.assertEqual((binding["commit"], binding["tree_clean"], binding["diff_sha256"]), (CLEAN[0], True, None))
        self.assertEqual(binding["profile_digests"], body()["profile_digests"])
        self.assertEqual(set(binding["detector_sha256"]), {*cap.BOUNDARY_FILES, *cap.DETECTOR_FILES})
        for name, digest in binding["detector_sha256"].items():
            self.assertEqual(digest, hashlib.sha256((ROOT / "scripts" / name).read_bytes()).hexdigest(), name)
        self.assertEqual(binding["agent"], {"version": "9.9.9", "synthetic": True})
        self.assertEqual(binding["kernel" if "kernel" in binding else "environment"]["kernel"] if False else binding["environment"]["kernel"], "7.0.0")

    def test_a_binding_with_an_extra_or_missing_field_is_refused(self):
        good = json.loads((Path(self.put()["dir"]) / "binding.json").read_text())
        for broken in ({**good, "extra": 1}, {k: v for k, v in good.items() if k != "commit"},
                       {**good, "environment": {**good["environment"], "path": "/x"}}, {**good, "kind": "other"},
                       {**good, "report_sha256": "short"}):
            with self.subTest(keys=sorted(set(broken) ^ set(good))), self.assertRaises(ev.EvidenceError):
                ev._validate_binding(broken)

    # --- no secrets --------------------------------------------------------------------------------------------
    def test_anything_that_looks_like_a_secret_or_the_users_home_is_refused_and_nothing_is_written(self):
        for label, poison in (("api key", "sk-abcdefghijklmnopqrstuvwxyz012345"), ("private key", "-----BEGIN RSA PRIVATE KEY-----"),
                              ("bearer", "Authorization: Bearer abcdefghijklmnop1234"), ("password", "password = hunter2hunter2"),
                              ("home", f"{Path.home()}/.config/claude"), ("aws", "AKIAABCDEFGHIJKLMNOP")):
            with self.subTest(label), self.assertRaises(ev.EvidenceError):
                ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True,
                                                                           "observed": {"note": poison}}}), root=self.root)
        self.assertEqual(ev.verify(self.root), [])
        self.assertFalse((self.root / ev.INDEX).exists())

    def test_ordinary_measurement_content_is_not_mistaken_for_a_secret(self):
        self.put(results={"env_isolated": {"passed": True, "negative_control": True,
                                           "observed": {"inside_env_keys": ["CLAUDE_CONFIG_DIR", "HOME", "LANG", "PATH", "TMPDIR"]}}})
        self.assertEqual(ev.verify(self.root), [])

    # --- experimental and promotable are kept apart --------------------------------------------------------------
    def test_promotable_needs_a_clean_tree_a_matching_profile_and_everything_passed(self):
        self.assertTrue(self.put("promotable")["promotable"])
        with mock.patch.object(ev, "code_binding", return_value=DIRTY):
            with self.assertRaises(ev.EvidenceError):
                self.put("promotable")
            dirty = self.put("experimental")
        self.assertFalse(dirty["promotable"])
        for bad in ({"promotable": False}, {"all_passed": False}):
            with self.subTest(bad), self.assertRaises(ev.EvidenceError):
                self.put("promotable", **bad)
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.is_dir()), ["experimental", "promotable"])
        self.assertEqual(ev.verify(self.root), [])

    def test_unknown_kinds_and_roots_inside_the_repository_are_refused(self):
        with self.assertRaises(ev.EvidenceError):
            ev.write("official", body(), root=self.root)
        with self.assertRaises(ev.EvidenceError):
            ev.write("experimental", body(), root=ROOT / "evidence-inside")
        self.assertFalse((ROOT / "evidence-inside").exists())

    def test_a_root_that_is_not_private_is_refused(self):
        self.root.mkdir(mode=0o755)
        os.chmod(self.root, 0o755)
        with self.assertRaises(ev.EvidenceError):
            self.put()

    # --- integrity: every kind of alteration is detected ----------------------------------------------------------
    def tamper_cases(self):
        stored = [self.put() for _ in range(3)]
        return stored, [Path(s["dir"]) for s in stored]

    def test_alterations_are_detected(self):
        _, dirs = self.tamper_cases()
        index = self.root / ev.INDEX
        original = index.read_bytes()
        lines = original.splitlines(keepends=True)
        cases = {
            "report altered": lambda: (dirs[1] / "report.json").write_bytes(b"{}\n"),
            "binding altered": lambda: (dirs[1] / "binding.json").write_bytes((dirs[1] / "binding.json").read_bytes() + b" "),
            "report deleted": lambda: (dirs[2] / "report.json").unlink(),
            "extra file": lambda: (dirs[0] / "notes.txt").write_text("x"),
            "mode opened": lambda: os.chmod(dirs[0] / "report.json", 0o644),
            "directory mode opened": lambda: os.chmod(dirs[0], 0o755),
            "directory removed": lambda: __import__("shutil").rmtree(dirs[2]),
            "first line removed": lambda: index.write_bytes(b"".join(lines[1:])),
            "middle line removed": lambda: index.write_bytes(lines[0] + lines[2]),
            "lines swapped": lambda: index.write_bytes(lines[1] + lines[0] + lines[2]),
            "line edited": lambda: index.write_bytes(lines[0] + lines[1].replace(b'"seq": 2', b'"seq": 9') + lines[2]),
            "line edited keeping its sequence": lambda: index.write_bytes(lines[0] + lines[1].replace(b'"created_at": "2', b'"created_at": "3') + lines[2]),
            "last line truncated": lambda: index.write_bytes(original[:-5]),
            "garbage line": lambda: index.write_bytes(original + b"not json\n"),
            "hash edited": lambda: index.write_bytes(lines[0].replace(b'"report_sha256": "', b'"report_sha256": "0') + lines[1] + lines[2]),
            "unindexed directory": lambda: (self.root / "experimental" / "20260101T000000Z-aaaaaaa-deadbeef").mkdir(mode=0o700),
            "incomplete write left behind": lambda: (self.root / "experimental" / ".tmp-x").mkdir(mode=0o700),
        }
        for name, alter in cases.items():
            with self.subTest(name):
                self.assertEqual(ev.verify(self.root), [], "the store must be consistent before the alteration")
                snapshot = {p: (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in self.root.rglob("*") if p.is_file()}
                alter()
                self.assertTrue(ev.verify(self.root), f"{name} went unnoticed")
                with self.assertRaises(ev.EvidenceError):
                    ev.require_consistent(self.root)
                self.restore(snapshot, dirs)

    def restore(self, snapshot, dirs):
        for path in sorted(self.root.rglob("*"), reverse=True):
            if path.is_dir() and not any(str(path).startswith(str(d)) for d in dirs) and path.parent.name in ev.KINDS:
                if path.name.startswith(".tmp-") or path.name.startswith("2026"):
                    path.rmdir()
        for d in dirs:
            d.mkdir(mode=0o700, exist_ok=True)
            os.chmod(d, 0o700)
        for path, (data, mode) in snapshot.items():
            path.write_bytes(data)
            os.chmod(path, mode)
        for extra in [p for d in dirs for p in d.iterdir() if p.name not in ev.FILES]:
            extra.unlink()

    # --- atomicity ---------------------------------------------------------------------------------------------------
    def test_a_symlinked_kind_directory_is_refused_on_write_and_flagged_on_verify(self):
        self.put()
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        shutil_rmtree = __import__("shutil").rmtree
        shutil_rmtree(self.root / "research", True)
        (self.root / "research").symlink_to(elsewhere)
        with self.assertRaises(ev.EvidenceError):
            self.put("research")
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertTrue(any("enlace simbólico" in p for p in ev.verify(self.root)))

    def test_strays_and_open_kind_directories_in_the_root_are_flagged(self):
        entry = self.put()
        self.assertEqual(ev.verify(self.root), [])
        (self.root / "stray.txt").write_text("x")
        self.assertTrue(any("ajeno" in p for p in ev.verify(self.root)))
        (self.root / "stray.txt").unlink()
        os.chmod(self.root / "experimental", 0o755)
        self.assertTrue(any("tipo" in p for p in ev.verify(self.root)), entry)

    def test_a_failure_while_writing_leaves_no_entry_no_partial_directory_and_no_index_line(self):
        real = ev.trial_storage.private_open
        calls = []

        def failing(path):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("disk full")
            return real(path)
        with mock.patch.object(ev.trial_storage, "private_open", failing), self.assertRaises(OSError):
            self.put()
        self.assertEqual(ev.verify(self.root), [])
        self.assertEqual([p.name for p in (self.root / "experimental").iterdir()], [])
        self.assertFalse((self.root / ev.INDEX).exists())

    def test_a_crash_between_the_rename_and_the_index_is_reported_not_trusted(self):
        with mock.patch.object(ev, "_append_index", side_effect=OSError("killed")), self.assertRaises(OSError):
            self.put()
        problems = ev.verify(self.root)
        self.assertTrue(any("sin entrada en el índice" in p for p in problems), problems)
        with self.assertRaises(ev.EvidenceError):
            ev.locate(hashlib.sha256(skills.json_bytes(body())).hexdigest(), self.root)

    def test_concurrent_writers_keep_the_chain_valid(self):
        threads = [threading.Thread(target=self.put) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        entries = ev._entries(self.root)
        self.assertEqual([e["seq"] for _, e in entries], list(range(1, 7)))
        self.assertEqual(ev.verify(self.root), [])

    # --- citations and retention ------------------------------------------------------------------------------------
    def test_locate_finds_a_verified_entry_by_its_report_hash_and_never_on_trust(self):
        stored = self.put()
        found = ev.locate(stored["report_sha256"], self.root)
        self.assertEqual((found["id"], found["path"]), (stored["id"], stored["dir"]))
        with self.assertRaises(ev.EvidenceError):
            ev.locate("f" * 64, self.root)
        (Path(stored["dir"]) / "report.json").write_bytes(b"{}")
        with self.assertRaises(ev.EvidenceError):
            ev.locate(stored["report_sha256"], self.root)

    def test_retention_classifies_and_never_deletes(self):
        cited, uncited = self.put(stage="A1"), self.put(stage="A2")      # different bodies, so different report hashes
        registry = {"capabilities": {"x": {"evidence_sha256": cited["report_sha256"]}}}
        before = sorted(str(p) for p in self.root.rglob("*"))
        later = __import__("time").time() + 200 * 86400
        old = {v["id"]: v["retention"] for v in ev.retention(self.root, now=later, registry=registry)}
        self.assertTrue(old[cited["id"]].startswith("referenced"))
        self.assertIn("eligible for manual removal", old[uncited["id"]])
        fresh = {v["id"]: v["retention"] for v in ev.retention(self.root, registry=registry)}
        self.assertTrue(fresh[cited["id"]].startswith("referenced"))
        self.assertIn("under 90 days", fresh[uncited["id"]])
        self.assertEqual(sorted(str(p) for p in self.root.rglob("*")), before, "retention must not touch the store")

    def test_the_module_has_no_way_to_delete_evidence(self):
        source = (ROOT / "scripts" / "trial_evidence.py").read_text()
        for needle in ("rmtree", "os.remove", "os.rmdir", "shutil", "os.unlink"):
            self.assertNotIn(needle, source, needle)
        public = [n for n in dir(ev) if not n.startswith("_")]
        self.assertFalse([n for n in public if any(w in n.lower() for w in ("delete", "remove", "prune", "purge", "clean"))])

    # --- the measurement tool stores through it only when asked ----------------------------------------------------------
    def test_measure_records_only_with_the_flag_and_keeps_the_sealed_hash_equal_to_the_stored_one(self):
        fake = body(code={"commit": CLEAN[0], "tree_clean": True})
        out = self.tmp / "out"
        env = {"XDG_DATA_HOME": str(self.tmp / "xdg")}
        for flag in ([], ["--record"]):
            with self.subTest(flag=flag), mock.patch.dict(os.environ, env), mock.patch.object(measure, "report", return_value=fake), \
                    mock.patch.object(sys, "argv", ["m", str(out), *flag]), mock.patch("builtins.print") as printed:
                measure.main()
            printed_json = json.loads(printed.call_args[0][0])
            if flag:
                root = self.tmp / "xdg" / "design-engineering-skills" / "evidence"
                self.assertEqual(printed_json["stored"]["report_sha256"], printed_json["evidence_sha256"])
                self.assertEqual(ev.verify(root), [])
                self.assertEqual(len(ev._entries(root)), 1)
            else:
                self.assertIsNone(printed_json["stored"])
                self.assertFalse((self.tmp / "xdg").exists())
            for leftover in out.glob("*"):
                leftover.unlink()


if __name__ == "__main__":
    unittest.main()
