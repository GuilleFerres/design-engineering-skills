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


class IntegrityGapTests(unittest.TestCase):
    """Mutants of the store that survived the first suite (5.19, D): each of these alterations has its own test."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-evidence-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.root = self.tmp / "evidence"
        os.environ.pop(ev.ANCHOR_ENV, None)
        patch = mock.patch.object(ev, "code_binding", return_value=CLEAN)
        patch.start()
        self.addCleanup(patch.stop)
        self.entry = ev.write("experimental", body(), root=self.root)

    def test_an_entry_directory_replaced_by_a_symlink_is_flagged(self):
        real = Path(self.entry["dir"])
        moved = self.tmp / "moved"
        real.rename(moved)
        real.symlink_to(moved)
        self.assertTrue(ev.verify(self.root))

    def test_a_binding_that_cites_another_report_is_flagged(self):
        directory = Path(self.entry["dir"])
        binding = json.loads((directory / "binding.json").read_bytes())
        binding["report_sha256"] = "9" * 64
        data = ev.skills.json_bytes(binding)
        (directory / "binding.json").write_bytes(data)
        index = self.root / ev.INDEX
        entry = json.loads(index.read_bytes())
        entry["binding_sha256"] = hashlib.sha256(data).hexdigest()
        index.write_bytes((json.dumps(entry, sort_keys=True) + "\n").encode())
        self.assertTrue(any("cita otro informe" in p for p in ev.verify(self.root)))

    def test_a_partial_last_index_line_and_an_open_root_are_flagged(self):
        index = self.root / ev.INDEX
        index.write_bytes(index.read_bytes() + b'{"seq": 2')
        self.assertTrue(any("incompleta" in p for p in ev.verify(self.root)))
        index.write_bytes(index.read_bytes()[:-len(b'{"seq": 2')])
        self.assertEqual(ev.verify(self.root), [])
        os.chmod(self.root, 0o755)
        self.assertTrue(any("0700" in p for p in ev.verify(self.root)))

    def test_a_secret_hidden_in_a_key_is_refused(self):
        with self.assertRaises(ev.EvidenceError):
            ev.write("experimental", body(results={"password = hunter2hunter2": {"passed": True, "negative_control": True, "observed": {}}}),
                     root=self.root)

    def test_the_index_is_appended_under_an_exclusive_lock(self):
        import fcntl
        with mock.patch.object(ev.fcntl, "flock", wraps=fcntl.flock) as flock:
            ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True, "observed": {"k": 1}}}),
                     root=self.root)
        self.assertTrue(any(call.args[1] == fcntl.LOCK_EX for call in flock.call_args_list))


class AnchorTests(unittest.TestCase):
    """The external reference of the chain head, and what it does and does not protect."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-evidence-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.root = self.tmp / "evidence"
        self.anchor = self.tmp / "anchor" / "head.jsonl"
        self.anchor.parent.mkdir(mode=0o700)
        for patch in (mock.patch.object(ev, "code_binding", return_value=CLEAN),
                      mock.patch.dict(os.environ, {ev.ANCHOR_ENV: str(self.anchor)})):
            patch.start()
            self.addCleanup(patch.stop)

    def put(self, n=1):
        return [ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True,
                                                                         "observed": {"n": i}}}), root=self.root) for i in range(n)]

    def test_every_write_appends_the_new_head_and_a_consistent_store_agrees_with_it(self):
        self.put(3)
        records = [json.loads(line) for line in self.anchor.read_text().splitlines()]
        self.assertEqual([r["seq"] for r in records], [1, 2, 3])
        self.assertEqual(records[-1], {**ev.anchor_record(self.root), "at": records[-1]["at"]})
        self.assertEqual(ev.verify(self.root), [])
        self.assertEqual(stat.S_IMODE(self.anchor.stat().st_mode), 0o600)

    def test_removing_the_tail_which_the_chain_alone_cannot_see_is_now_detected(self):
        entries = self.put(3)
        last = Path(entries[-1]["dir"])
        index = self.root / ev.INDEX
        index.write_bytes(b"".join(index.read_bytes().splitlines(keepends=True)[:-1]))
        __import__("shutil").rmtree(last)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(ev.ANCHOR_ENV)
            self.assertEqual(ev.verify(self.root), [], "without a reference the truncation is invisible (documented limit)")
        self.assertTrue(any("quitado entradas" in p for p in ev.verify(self.root)))
        with self.assertRaises(ev.EvidenceError):
            ev.locate(entries[0]["report_sha256"], self.root)

    def test_a_rewritten_history_with_a_recomputed_chain_is_detected(self):
        self.put(3)
        index = self.root / ev.INDEX
        lines = [json.loads(l) for l in index.read_bytes().splitlines()]
        lines[0]["commit"] = "f" * 40                      # alter the first entry and recompute every later link
        previous, out = ev.GENESIS, []
        for entry in lines:
            entry["prev"] = previous
            raw = (json.dumps(entry, sort_keys=True) + "\n").encode()
            out.append(raw)
            previous = ev._line_hash(raw)
        index.write_bytes(b"".join(out))
        problems = ev.verify(self.root)
        self.assertTrue(any("historia reescrita" in p for p in problems), problems)

    def test_an_unreadable_or_malformed_reference_fails_closed_and_a_bad_location_is_refused(self):
        self.put(1)
        for content in (b"", b"not json\n", json.dumps({"seq": 1}).encode() + b"\n",
                        json.dumps({"schema_version": 1, "seq": -1, "head": "0" * 64, "at": "x"}).encode() + b"\n"):
            self.anchor.write_bytes(content)
            self.assertTrue(ev.verify(self.root), content)
        self.anchor.unlink()
        self.assertTrue(any("referencia externa" in p for p in ev.verify(self.root)))
        for bad, why in (("relative/head.jsonl", "absoluta"), (str(self.root / "head.jsonl"), "dentro del almacén"),
                         (str(Path(ev.skills.ROOT) / "head.jsonl"), "dentro del almacén")):
            with self.subTest(bad), mock.patch.dict(os.environ, {ev.ANCHOR_ENV: bad}):
                self.assertTrue(any(why in p for p in ev.verify(self.root)), ev.verify(self.root))
        link = self.tmp / "link.jsonl"
        link.symlink_to(self.tmp / "target.jsonl")
        with mock.patch.dict(os.environ, {ev.ANCHOR_ENV: str(link)}), self.assertRaises(ev.EvidenceError):
            self.put(1)                                                   # a symlinked reference is never followed

    def test_the_gate_citation_does_not_pass_when_the_store_disagrees_with_the_reference(self):
        entries = self.put(2)
        self.assertEqual(ev.locate(entries[0]["report_sha256"], self.root)["id"], entries[0]["id"])
        self.anchor.write_text(json.dumps({"schema_version": 1, "seq": 9, "head": "0" * 64, "at": "x"}) + "\n")
        with self.assertRaises(ev.EvidenceError):
            ev.locate(entries[0]["report_sha256"], self.root)


class RecoveryTests(unittest.TestCase):
    def test_a_quarantine_waits_for_a_write_in_flight_and_never_takes_it(self):
        import threading
        stored = ev.write("experimental", body(), root=self.root)
        real_rename = os.rename
        started, release = threading.Event(), threading.Event()
        moved = []

        def slow_rename(src, dst, *a, **k):
            if ".tmp-" in str(src):
                started.set()
                release.wait(5)
            return real_rename(src, dst, *a, **k)
        writer = threading.Thread(target=lambda: ev.write("experimental", body(results={"sealed_delivery": {
            "passed": True, "negative_control": True, "observed": {"w": 1}}}), root=self.root))
        with mock.patch.object(ev.os, "rename", slow_rename):
            writer.start()
            self.assertTrue(started.wait(5))
            quarantine = threading.Thread(target=lambda: moved.extend(ev.quarantine_incomplete(self.root)))
            quarantine.start()
            quarantine.join(0.5)
            self.assertTrue(quarantine.is_alive(), "quarantine must wait for the write that holds the lock")
            release.set()
            writer.join(10)
            quarantine.join(10)
        self.assertEqual(moved, [])
        self.assertEqual(ev.verify(self.root), [])
        self.assertEqual(len(ev._entries(self.root)), 2, stored)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-evidence-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.root = self.tmp / "evidence"
        patch = mock.patch.object(ev, "code_binding", return_value=CLEAN)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(ev.ANCHOR_ENV, None)

    def test_an_interrupted_write_is_quarantined_never_reconstructed_indexed_or_promoted(self):
        kept = ev.write("promotable", body(), root=self.root)
        orphan = self.root / "promotable" / "20261221T000000Z-0123456-deadbeef"
        orphan.mkdir(mode=0o700)
        (orphan / "report.json").write_bytes(b"{}\n")
        (self.root / "experimental").mkdir(mode=0o700, exist_ok=True)
        (self.root / "experimental" / ".tmp-half").mkdir(mode=0o700)
        self.assertTrue(ev.verify(self.root))
        index_before = (self.root / ev.INDEX).read_bytes()
        moved = ev.quarantine_incomplete(self.root)
        self.assertEqual(len(moved), 2)
        self.assertEqual(ev.verify(self.root), [])
        self.assertEqual((self.root / ev.INDEX).read_bytes(), index_before, "recovery never writes to the index")
        self.assertTrue((self.root / ev.QUARANTINE / moved[0]).exists() or (self.root / ev.QUARANTINE / moved[1]).exists())
        self.assertEqual(ev.locate(kept["report_sha256"], self.root)["id"], kept["id"])
        self.assertEqual(sorted(p.name for p in (self.root / "promotable").iterdir()), [Path(kept["dir"]).name])

    def test_quarantine_leaves_indexed_entries_and_symlinks_alone(self):
        kept = ev.write("experimental", body(), root=self.root)
        (self.root / "experimental" / "link").symlink_to(self.tmp)
        self.assertEqual(ev.quarantine_incomplete(self.root), [])
        self.assertTrue(Path(kept["dir"]).is_dir())


class CitationTests(unittest.TestCase):
    """What the gate needs from the store: a registry entry is backed by consistent, promotable, matching evidence."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="des-evidence-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.root = self.tmp / "evidence"
        self.anchor = self.tmp / "anchor.jsonl"
        for patch in (mock.patch.object(ev, "code_binding", return_value=CLEAN), mock.patch.object(ev, "_git", return_value=b""),
                      mock.patch.dict(os.environ, {ev.ANCHOR_ENV: str(self.anchor)})):
            patch.start()
            self.addCleanup(patch.stop)
        self.stored = ev.write("promotable", body(), root=self.root)
        self.entry = {"evidence_sha256": self.stored["report_sha256"], "fingerprint": {"manifest": SHA},
                      "profile_digests": {"help": "b" * 64, "version": "c" * 64}}

    def check(self, entry=None, **kwargs):
        return ev.check_citation("sealed_delivery", entry or self.entry, root=self.root, **kwargs)

    def test_a_matching_promotable_citation_passes(self):
        self.assertEqual(self.check(), [])

    def test_each_mismatch_between_evidence_and_registry_blocks(self):
        cases = {
            "unknown evidence": ({**self.entry, "evidence_sha256": "e" * 64}, {}),
            "other fingerprint": ({**self.entry, "fingerprint": {"manifest": "0" * 64}}, {}),
            "other profiles": ({**self.entry, "profile_digests": {"help": "0" * 64, "version": "c" * 64}}, {}),
            "detectors changed": (self.entry, {"current_detectors": {"trial_capability_measure.py": "0" * 64}}),
        }
        for label, (entry, kwargs) in cases.items():
            with self.subTest(label):
                self.assertTrue(self.check(entry, **kwargs), label)

    def test_experimental_evidence_cannot_back_a_registry_entry(self):
        stored = ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True, "observed": {"y": 2}}}),
                          root=self.root)
        self.assertTrue(any("promovible" in r for r in self.check({**self.entry, "evidence_sha256": stored["report_sha256"]})))

    def test_a_commit_outside_the_current_history_blocks(self):
        with mock.patch.object(ev, "_git", return_value=None):
            self.assertTrue(any("historia actual" in r for r in self.check()))

    def test_an_inconsistent_store_blocks_every_citation(self):
        (Path(self.stored["dir"]) / "report.json").write_bytes(b"{}\n")
        self.assertTrue(any("no verificable" in r for r in self.check()))
        self.setUp()
        (self.root / "stray").write_text("x")
        self.assertTrue(any("no verificable" in r for r in self.check()))

    def test_a_truncated_tail_blocks_the_citation(self):
        second = ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True, "observed": {"z": 3}}}),
                          root=self.root)
        index = self.root / ev.INDEX
        index.write_bytes(b"".join(index.read_bytes().splitlines(keepends=True)[:-1]))
        __import__("shutil").rmtree(second["dir"])
        self.assertTrue(any("no verificable" in r for r in self.check()))

    def test_a_stale_last_line_in_the_reference_cannot_hide_a_truncation(self):
        second = ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True, "observed": {"z": 3}}}),
                          root=self.root)
        lines = self.anchor.read_text().splitlines()
        self.anchor.write_text("\n".join([lines[1], lines[0]]) + "\n")          # the older record is now the last one
        self.assertEqual(ev.read_anchor(self.anchor)["seq"], 2)
        index = self.root / ev.INDEX
        index.write_bytes(b"".join(index.read_bytes().splitlines(keepends=True)[:-1]))
        __import__("shutil").rmtree(second["dir"])
        self.assertTrue(any("no verificable" in r for r in self.check()))

    def test_without_a_configured_external_reference_the_citation_is_refused(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(ev.ANCHOR_ENV)
            self.assertTrue(any("referencia externa" in r for r in self.check()))

    def test_a_binding_commit_that_is_not_forty_hex_digits_is_refused_when_written(self):
        with mock.patch.object(ev, "code_binding", return_value=("--all", True, None)), self.assertRaises(ev.EvidenceError):
            ev.write("experimental", body(results={"sealed_delivery": {"passed": True, "negative_control": True, "observed": {"c": 1}}}),
                     root=self.root)


class SecretGapTests(unittest.TestCase):
    def test_a_key_and_its_value_are_read_together_and_more_token_formats_are_refused(self):
        for poison in ({"password": "hunter2hunter2"}, {"api_key": "Zk3j9QpL0aXv82mNcT4rYbH7"}, {"token": "abcDEF123456ghiJKL"},
                       {"n": ["authorization: bearer abcdefghijklmnop12"]}, {"u": "postgres://user:pw@db.example/x"},
                       {"w": "https://hooks.slack.com/services/T000/B000/XXXX"}, {"k": "sk_live_abcdefgh12345678"},
                       {"k": "npm_" + "a" * 36}, {"k": "glpat-abcdefghij1234"}, {"k": "ya29.abcdefghij12345"},
                       {"PRIVATE_KEY": "MIIEvQIBADANBgkqhkiG"}):
            with self.subTest(poison), self.assertRaises(ev.EvidenceError):
                ev.refuse_secrets(poison)
        for fine in ({"observed": {"errno": 111}}, {"note": "token budget"}, {"tokens": 12}, {"mode": "0500"}):
            ev.refuse_secrets(fine)

    def test_the_gaps_found_by_the_independent_verifier_are_closed_and_ordinary_text_still_passes(self):
        home = Path.home()
        for poison in ("ghp_" + "a" * 36, "gho_" + "b" * 30, "xoxb-1234567890-abcdefghij", "AIza" + "c" * 35,
                       "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc", "Authorization: Basic dXNlcjpwYXNz",
                       "Cookie: session=abcdef", "pwd=hunter2", "password = 'abc'", "token:abc12",
                       "aws_secret_access_key = " + "d" * 40, f"/home//{home.name}/x", "~/notes", f"/home/x/../{home.name}/y".replace("x/..", home.name + "/..")):
            with self.subTest(poison), self.assertRaises(ev.EvidenceError):
                ev.refuse_secrets({"note": poison})
        for fine in ("tcp_ipv4_host_no_activity", "the token budget is a number", "tokens: n/a", "CLAUDE_CONFIG_DIR",
                     "nothing to see: path /agent/claude", "version 2.1.352", "~ approximately"):
            ev.refuse_secrets({"note": fine})


if __name__ == "__main__":
    unittest.main()
