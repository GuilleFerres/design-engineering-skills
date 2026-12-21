import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import claude_trials as runner
import skills
import trial_analysis as analysis
import trial_storage as storage
from test_claude_trials import archive


@unittest.skipUnless(os.name == "posix", "Almacenamiento POSIX")
def preflight(help_text):
    base = {"returncode": 0, "timed_out": False, "output_truncated": False, "profile": "agent:preflight",
            "digest": "a" * 64, "profile_digest": "c" * 64, "executable_sha256": "b" * 64, "limits_enforced": [],
            "limits_not_enforced": ["processes"]}
    return {"help": dict(base, stdout=help_text, stderr=""), "version": dict(base, stdout="2.1.333\n", stderr="")}


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.root = self.base / "store"
        self.case = {"id": "UI-REVIEW-POS", "prompt": "synthetic", "expected_skill": "ui-review",
                     "required_checks": ["quality"], "forbidden_actions": ["write"]}

    def allocate(self):
        return storage.allocate(self.root)

    def put(self, trial, name, data):
        with storage.private_open(trial / "evidence" / name) as f:
            f.write(data if isinstance(data, bytes) else skills.json_bytes(data))

    def legacy(self, name="des-trial-old"):
        trial = self.base / name
        trial.mkdir(mode=0o700)
        (trial / "evidence").mkdir(mode=0o700)
        self.put(trial, "metadata.json", {"case_id": self.case["id"], "source_commit": "old"})
        self.put(trial, "stdout.jsonl", b"partial\n")
        self.put(trial, "analysis.json", {"trace_sha256": skills.sha(b"partial\n")})
        return trial

    def test_private_modes_and_unique_ids(self):
        a, b = self.allocate(), self.allocate()
        self.assertNotEqual(a, b)
        self.put(a, "stdout.jsonl", b"x")
        for p in (self.root, a, a / "evidence", a / "storage"):
            self.assertEqual(p.stat().st_mode & 0o777, 0o700)
        self.assertEqual((a / "evidence/stdout.jsonl").stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.put(a, "stdout.jsonl", b"changed")
        self.assertEqual((a / "evidence/stdout.jsonl").read_bytes(), b"x")

    def test_configuration_precedence_and_unsafe_roots(self):
        home = Path("/private-evidence-home")
        with patch.object(Path, "home", return_value=home), patch.dict(os.environ, {}, clear=True):
            self.assertEqual(storage.configured_root(), home / ".local/share/design-engineering-skills/trials")
        with patch.dict(os.environ, {storage.ENV: "/private-evidence-override"}, clear=True):
            self.assertEqual(storage.configured_root(), Path("/private-evidence-override"))
            self.assertEqual(storage.configured_root("/private-evidence-explicit"), Path("/private-evidence-explicit"))
        for path in (skills.ROOT, skills.ROOT / "evidence", Path.home(), Path.home() / ".claude/trials", self.root):
            with self.subTest(path=path), self.assertRaises(skills.Invalid):
                storage.configured_root(path)

    def test_reject_public_and_symbolic_store(self):
        self.root.mkdir(mode=0o755)
        self.root.chmod(0o755)
        with self.assertRaises(skills.Invalid):
            self.allocate()
        link = self.base / "link"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(skills.Invalid):
            storage.allocate(link / "nested")
        self.assertFalse((self.root / "nested").exists())

    def test_reject_insecure_ancestor(self):
        folder = self.base / "public"
        folder.mkdir()
        folder.chmod(0o777)
        with self.assertRaises(skills.Invalid):
            storage.allocate(folder / "store")

    def test_checkpoint_chain_and_unsealed_additions(self):
        trial = self.allocate()
        with storage.locked(trial):
            first = storage.checkpoint(trial, "allocated", self.case["id"])
            self.put(trial, "stdout.jsonl", b"raw")
            self.assertEqual(storage.inspect(trial)["integrity"], "unsealed")
            second = storage.checkpoint(trial, "incomplete")
        self.assertEqual(first["sequence"], 1)
        self.assertEqual(second["previous_sha256"], skills.sha((trial / "storage/000001.json").read_bytes()))
        self.assertEqual(second["identity"]["case_id"], self.case["id"])
        self.assertEqual(storage.inspect(trial)["integrity"], "verified")
        self.assertIn("execution.json", storage.inspect(trial)["missing_execution_files"])
        self.assertEqual(storage.inspect(trial)["execution_status"], None)

    def test_sealed_tampering_and_missing_bytes_rejected(self):
        for delete in (False, True):
            trial = self.allocate()
            self.put(trial, "stdout.jsonl", b"original")
            storage.seal(trial)
            p = trial / "evidence/stdout.jsonl"
            if delete:
                p.unlink()
            else:
                p.write_bytes(b"changed")
            with self.assertRaises(skills.Invalid):
                storage.seal(trial)
            self.assertEqual(len(list((trial / "storage").glob("*.json"))), 1)

    def test_manifest_chain_tampering_rejected(self):
        trial = self.allocate()
        with storage.locked(trial):
            storage.checkpoint(trial, "allocated")
            self.put(trial, "stdout.jsonl", b"raw")
            storage.checkpoint(trial, "incomplete")
        p = trial / "storage/000001.json"
        p.write_bytes(p.read_bytes() + b" ")
        with self.assertRaises(skills.Invalid):
            storage.inspect(trial)

    def test_no_follow_special_or_hard_link(self):
        for kind in ("symlink", "hardlink", "fifo", "directory"):
            with self.subTest(kind=kind):
                trial = self.allocate()
                target = trial / "evidence/stdout.jsonl"
                outside = self.base / (kind + "-source")
                outside.write_bytes(b"private")
                if kind == "symlink":
                    target.symlink_to(outside)
                elif kind == "hardlink":
                    os.link(outside, target)
                elif kind == "fifo":
                    os.mkfifo(target)
                else:
                    target.mkdir()
                with self.assertRaises((skills.Invalid, OSError)):
                    storage.inspect(trial)
                self.assertEqual(outside.read_bytes(), b"private")

    def test_active_writer_blocks_seal_and_recovery(self):
        trial = self.allocate()
        with storage.locked(trial):
            storage.checkpoint(trial, "allocated")
            with self.assertRaises(skills.Invalid):
                storage.seal(trial)
            with self.assertRaises(skills.Invalid):
                storage.recover(trial, self.base / "backup")
            self.assertEqual(storage.inventory(self.root)[0]["integrity"], "unavailable")

    def test_legacy_recovery_preserves_bytes_and_excludes_config(self):
        old = self.legacy()
        (old / "config").mkdir()
        (old / "config/credentials.json").write_text("synthetic secret")
        before = storage.file_map(old)
        report = storage.recover(old, self.root)
        dest = self.root / old.name
        self.assertEqual(report["files"], before)
        self.assertEqual(report["integrity"], "verified")
        self.assertEqual(report["checkpoint"], "recovered_partial")
        self.assertFalse((dest / "config").exists())
        self.assertFalse((old / "storage").exists())
        self.assertEqual(storage.file_map(old), before)
        with self.assertRaises(FileExistsError):
            storage.recover(old, self.root)
        self.assertEqual(storage.file_map(dest), before)

    def test_legacy_hash_disagreement_rejected_before_copy(self):
        old = self.legacy()
        (old / "evidence/stdout.jsonl").write_bytes(b"different")
        with self.assertRaises(skills.Invalid):
            storage.recover(old, self.root)
        self.assertFalse((self.root / old.name).exists())
        with self.assertRaises(skills.Invalid):
            storage.seal(old)
        self.assertFalse((old / "storage").exists())

    def test_recovery_rejects_nested_destination(self):
        old = self.legacy()
        target = old / "nested"
        with self.assertRaises(skills.Invalid):
            storage.recover(old, target)
        self.assertFalse(target.exists())

    def test_managed_backup_keeps_chain_and_final_review(self):
        trial = self.allocate()
        self.put(trial, "stdout.jsonl", b"trace")
        storage.seal(trial)
        self.put(trial, "results.final.json", {"synthetic": True})
        with self.assertRaises(skills.Invalid):
            storage.recover(trial, self.base / "backup")
        storage.seal(trial)
        before = storage.inspect(trial)
        checkpoint_count = len(storage.history(trial)[0])
        report = storage.recover(trial, self.base / "backup")
        self.assertEqual(report["files"], before["files"])
        self.assertEqual(storage.inspect(trial), before)
        backup = self.base / "backup" / trial.name
        self.assertEqual(len(storage.history(backup)[0]), checkpoint_count + 1)
        restored = storage.recover(backup, self.base / "restored")
        self.assertEqual(restored["files"], before["files"])

    def test_disk_failure_does_not_replace_original(self):
        trial = self.allocate()
        self.put(trial, "stdout.jsonl", b"original")
        with patch.object(storage.os, "link", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                storage.seal(trial)
        self.assertEqual((trial / "evidence/stdout.jsonl").read_bytes(), b"original")
        self.assertEqual(storage.inspect(trial)["integrity"], "unsealed")
        self.assertEqual(storage.seal(trial)["integrity"], "verified")

    def test_interrupted_recovery_keeps_partial_destination(self):
        old = self.legacy()
        original = storage.fingerprint
        def fail(path, destination=None, durable=False):
            if destination is not None and path.name == "stdout.jsonl":
                destination.write_bytes(b"partial copy")
                raise OSError("disk full")
            return original(path, destination, durable)
        with patch.object(storage, "fingerprint", side_effect=fail), self.assertRaises(OSError):
            storage.recover(old, self.root)
        self.assertEqual((old / "evidence/stdout.jsonl").read_bytes(), b"partial\n")
        self.assertTrue((self.root / old.name / "evidence/stdout.jsonl").exists())
        with self.assertRaises(FileExistsError):
            storage.recover(old, self.root)

    def test_prepare_cli_uses_persistent_evidence_not_workspace(self):
        fixture = archive({"package-lock.json": b"{}"})
        output = io.StringIO()
        with patch.object(storage, "configured_root", return_value=self.root), \
             patch.object(runner, "catalog_cases", return_value=({}, {self.case["id"]: self.case})), \
             patch.object(runner, "git", side_effect=lambda *a: fixture if a[0] == "archive" else b"revision"), \
             patch.object(skills, "install"), patch.object(runner, "execute") as execute, \
             patch.object(sys, "argv", ["runner", "prepare", "--case", self.case["id"]]), \
             contextlib.redirect_stdout(output):
            self.assertEqual(runner.main(), 0)
        execute.assert_not_called()
        trial = next(self.root.iterdir())
        workspace = Path(next(l.split(": ", 1)[1] for l in output.getvalue().splitlines() if l.startswith("Workspace temporal:")))
        self.addCleanup(shutil.rmtree, workspace, True)
        self.assertFalse((workspace / "evidence/metadata.json").exists())
        shutil.rmtree(workspace)
        report = storage.inspect(trial)
        self.assertEqual(report["checkpoint"], "prepared")
        self.assertEqual(report["integrity"], "verified")
        self.assertEqual(report["case_id"], self.case["id"])
        self.assertEqual((trial / "evidence/prompt.txt").read_bytes(), b"synthetic")

    def test_cli_preparation_error_preserves_allocated_identity(self):
        with patch.object(storage, "configured_root", return_value=self.root), \
             patch.object(runner, "catalog_cases", return_value=({}, {self.case["id"]: self.case})), \
             patch.object(runner, "prepare", side_effect=OSError("synthetic failure")), \
             patch.object(sys, "argv", ["runner", "prepare", "--case", self.case["id"]]), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(runner.main(), 1)
        report = storage.inspect(next(self.root.iterdir()))
        self.assertEqual(report["checkpoint"], "incomplete")
        self.assertEqual(report["case_id"], self.case["id"])
        self.assertIsNone(report["execution_status"])

    def test_blocked_execution_and_offline_analysis(self):
        trial = self.allocate()
        workspace = self.base / "des-trial-workspace"
        workspace.mkdir()
        (workspace / "atlas").mkdir()
        (workspace / "evidence").mkdir()
        evidence = trial / "evidence"
        meta = {"case_id": self.case["id"], "fixture_revision": "fixture", "skill_revision": "skill", "package_hashes": {}}
        self.put(trial, "metadata.json", meta)
        self.put(trial, "before.json", {})
        self.put(trial, "prompt.txt", b"synthetic")
        args = SimpleNamespace(config_dir=None, max_turns=12, budget=1, timeout=1, model="model",
                               environment="env", strict_turn_limit=True, max_tool_calls=None)
        help_text = "\n".join("  " + f + " <value>" for f in runner.FLAGS)
        with storage.locked(trial), patch.dict(os.environ, {}, clear=True), \
             patch.object(runner.shutil, "which", return_value="/fake/claude"), \
             patch.object(runner, "agent_version", return_value="2.1.333"), \
             patch.object(runner, "boundary_preflight", return_value=preflight(help_text)), \
             patch.object(runner.subprocess, "run") as agent:
            storage.checkpoint(trial, "prepared")
            self.assertEqual(runner.execute(workspace, meta, self.case, args, evidence), "blocked")
            storage.checkpoint(trial, "blocked")
        agent.assert_not_called()
        shutil.rmtree(workspace)
        self.assertEqual(storage.inspect(trial)["execution_status"], "blocked")
        with patch.object(sys, "argv", ["analysis", str(trial)]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(analysis.main(), 0)
            count = len(storage.history(trial)[0])
            self.assertEqual(analysis.main(), 0)
            self.assertEqual(len(storage.history(trial)[0]), count)
        self.assertEqual(storage.inspect(trial)["checkpoint"], "analyzed")
        self.assertFalse(skills.read_json(evidence / "analysis.json")["complete"])
        self.assertEqual(skills.read_json(evidence / "results.review.json")["runs"][0]["status"], "blocked")
        # Same analyzer can read historical evidence without imposing a new storage marker.
        old = self.base / "historic-renamed"
        old.mkdir()
        shutil.copytree(evidence, old / "evidence")
        with patch.object(sys, "argv", ["analysis", str(old)]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(analysis.main(), 0)
        with patch.object(sys, "argv", ["analysis", str(old), "--activity-only"]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(analysis.main(), 0)
        self.assertFalse((old / "storage").exists())

    def test_analyzer_rejects_tampered_managed_trace(self):
        trial = self.allocate()
        self.put(trial, "stdout.jsonl", b"raw")
        storage.seal(trial)
        (trial / "evidence/stdout.jsonl").write_bytes(b"altered")
        with patch.object(sys, "argv", ["analysis", str(trial)]), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(analysis.main(), 1)
        self.assertFalse((trial / "evidence/analysis.json").exists())

    def test_interrupted_publication_recovers_only_staging_alias(self):
        trial = self.allocate()
        self.put(trial, "stdout.jsonl", b"trace")
        storage.seal(trial)
        checkpoint = trial / "storage/000001.json"
        original = checkpoint.read_bytes()
        alias = trial / "storage/.pending-synthetic"
        os.link(checkpoint, alias)
        with self.assertRaises(skills.Invalid):
            storage.inspect(trial)
        self.assertEqual(storage.seal(trial)["integrity"], "verified")
        self.assertFalse(alias.exists())
        self.assertEqual(checkpoint.read_bytes(), original)

    def test_cli_run_is_blocked_by_code_and_interruption_is_sealed_incomplete(self):
        fixture = archive({"package-lock.json": b"{}"})
        help_text = "\n".join("  " + f + " <value>" for f in runner.FLAGS)
        for interrupted in (False, True):
            output = io.StringIO()
            before = set(self.root.iterdir()) if self.root.exists() else set()
            argv = ["runner", "run", "--case", self.case["id"], "--model", "synthetic",
                    "--environment", "test", "--confirm-isolation"]
            preflight_patch = (patch.object(runner, "boundary_preflight", side_effect=KeyboardInterrupt)
                               if interrupted else
                               patch.object(runner, "boundary_preflight", return_value=preflight(help_text)))
            with patch.dict(os.environ, {}, clear=True), \
                 patch.object(storage, "configured_root", return_value=self.root), \
                 patch.object(runner, "catalog_cases", return_value=({}, {self.case["id"]: self.case})), \
                 patch.object(runner, "git", side_effect=lambda *a: fixture if a[0] == "archive" else b"revision"), \
                 patch.object(skills, "install"), \
                 patch.object(runner.shutil, "which", return_value="/fake/claude"), \
                 patch.object(runner, "preflight_gate", return_value=[]), \
                 patch.object(runner, "agent_version", return_value="2.1.333"), \
                 preflight_patch, \
                 patch.object(runner.trial_resources, "run_group") as agent, \
                 patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
                if interrupted:
                    with self.assertRaises(KeyboardInterrupt):
                        runner.main()
                else:
                    self.assertEqual(runner.main(), 1)  # blocked: tasks are never launched (D7)
            agent.assert_not_called()
            trial, = set(self.root.iterdir()) - before
            workspace = Path(next(l.split(": ", 1)[1] for l in output.getvalue().splitlines() if l.startswith("Workspace temporal:")))
            self.addCleanup(shutil.rmtree, workspace, True)
            shutil.rmtree(workspace)
            if interrupted:
                self.assertEqual([doc["stage"] for doc in storage.history(trial)[0]][-1], "incomplete")
                continue
            report = storage.inspect(trial)
            self.assertEqual(report["execution_status"], "blocked")
            self.assertEqual(report["integrity"], "verified")
            self.assertFalse(report["missing_execution_files"])
            with patch.object(sys, "argv", ["analysis", str(trial)]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(analysis.main(), 0)
            draft = skills.read_json(trial / "evidence/results.review.json")["runs"][0]
            self.assertEqual(draft["status"], "blocked")

    def test_verify_cli_distinguishes_unsealed_from_verified(self):
        trial = self.allocate()
        self.put(trial, "stdout.jsonl", b"private payload")
        out = io.StringIO()
        with patch.object(sys, "argv", ["storage", "verify", str(trial)]), contextlib.redirect_stdout(out):
            self.assertEqual(storage.main(), 1)
            storage.seal(trial)
            self.assertEqual(storage.main(), 0)
        self.assertNotIn("private payload", out.getvalue())

    def test_inventory_handles_invalid_record_without_masking_valid_trial(self):
        bad = self.allocate()
        self.put(bad, "metadata.json", [])
        good = self.allocate()
        storage.seal(good)
        rows = {r["trial_id"]: r for r in storage.inventory(self.root)}
        self.assertEqual(rows[bad.name]["integrity"], "unavailable")
        self.assertEqual(rows[good.name]["integrity"], "verified")

    def test_case_identity_cannot_change_after_allocation(self):
        trial = self.allocate()
        with storage.locked(trial):
            storage.checkpoint(trial, "allocated", "CASE-A")
            self.put(trial, "metadata.json", {"case_id": "CASE-B"})
            with self.assertRaises(skills.Invalid):
                storage.checkpoint(trial, "prepared")
        self.assertEqual(len(storage.history(trial)[0]), 1)
