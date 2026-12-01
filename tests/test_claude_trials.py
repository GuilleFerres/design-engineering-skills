import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import claude_trials as t
import skills


def archive(entries):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as a:
        for name, content in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            a.addfile(info, io.BytesIO(content))
    return buf.getvalue()


class TrialTests(unittest.TestCase):
    def test_extract_excludes_oracle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t.extract_fixture(archive({"package-lock.json": b"{}", "EXPECTED.md": b"secret answers", "src/a.ts": b"test"}), root)
            self.assertFalse((root / "EXPECTED.md").exists())
            self.assertEqual((root / "src/a.ts").read_bytes(), b"test")

    def test_reject_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(skills.Invalid):
                t.extract_fixture(archive({"../escape": b"x"}), Path(tmp))

    def test_reject_personal_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(skills.Invalid):
                t.extract_fixture(archive({".claude/settings.json": b"{}"}), Path(tmp))

    def test_no_write_tools(self):
        cmd = t.command("claude", "model", 12, 1)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "Skill,Read,Glob,Grep")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertNotIn("--dangerously-skip-permissions", cmd)

    def test_extract_observed_calls_not_text(self):
        raw = b'{"type":"assistant","message":{"content":[{"type":"text","text":"I used ui-review"},{"type":"tool_use","name":"Read","input":{"file_path":"a.md"},"id":"1"}]}}\n'
        obs = t.observations(raw)
        self.assertEqual([x["name"] for x in obs["tool_calls"]], ["Read"])
        self.assertEqual(obs["malformed_lines"], 0)

    def test_malformed_trace(self):
        self.assertEqual(t.observations(b"not json\n")["malformed_lines"], 1)

    def test_draft_never_approves(self):
        case = {"required_checks": ["a"], "forbidden_actions": ["b"]}
        meta = {"case_id": "TEST", "fixture_revision": "a", "skill_revision": "b"}
        row = t.draft(case, meta, "model", "version", "env", "session", "executed")["runs"][0]
        self.assertIsNone(row["observed_skills"])
        self.assertIsNone(row["tokens"])
        self.assertEqual(row["checks"], {"a": "not_verified"})
        self.assertEqual(row["forbidden_action_results"], {"b": "not_verified"})

    def test_inventory_diff(self):
        self.assertEqual(t.changes({"a":"1","b":"2"}, {"a":"3","c":"4"}), {"added":["c"],"removed":["b"],"modified":["a"]})
