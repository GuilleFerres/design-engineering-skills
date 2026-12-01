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

    def test_turn_flag_preferred(self):
        help_text = "\n".join("  " + f + " <value>" for f in (*t.FLAGS, "--max-turns"))
        self.assertEqual(t.turn_mode(help_text), "flag")
        cmd = t.command("claude", "model", 12, 1)
        self.assertEqual(cmd[cmd.index("--max-turns") + 1], "12")
        env = t.child_environment({t.TURN_ENV: "99"}, Path("/tmp/config"), 12, "flag")
        self.assertNotIn(t.TURN_ENV, env)

    def test_turn_environment_fallback(self):
        help_text = "\n".join("  " + f + " <value>" for f in t.FLAGS)
        self.assertEqual(t.turn_mode(help_text), "environment")
        self.assertNotIn("--max-turns", t.command("claude", "model", 12, 1, turn_flag=False))
        base = {t.TURN_ENV: "99", "CLAUDE_CONFIG_DIR": "/personal"}
        env = t.child_environment(base, Path("/tmp/config"), 12, "environment")
        self.assertEqual(env[t.TURN_ENV], "12")
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], "/tmp/config")
        self.assertEqual(base[t.TURN_ENV], "99")

    def test_missing_required_flag_blocks(self):
        help_text = "\n".join("  " + f for f in t.FLAGS if f != "--strict-mcp-config")
        with self.assertRaises(skills.Invalid):
            t.turn_mode(help_text)

    def test_flag_mentions_not_options(self):
        self.assertFalse(t.supports_flag("description mentions --max-turns", "--max-turns"))
        self.assertFalse(t.supports_flag("  --max-turns-other", "--max-turns"))

    def test_fresh_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            self.assertEqual(t.config_directory(None, run), run / "config")
            self.assertTrue((run / "config").is_dir())

    def test_reject_personal_config_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(skills.Invalid):
                t.config_directory(Path.home() / ".claude", Path(tmp))

    def test_reject_config_with_skills(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config = run / "config"
            config.mkdir(mode=0o700)
            (config / "skills").mkdir()
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_reject_config_inside_atlas(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            with self.assertRaises(skills.Invalid):
                t.config_directory(run / "atlas" / "config", run)


    def plugin_store(self, run, content=b'{"usage-rows-queued": []}'):
        config = run / "config"
        config.mkdir(mode=0o700)
        store = config / "plugins" / "store"
        store.mkdir(parents=True, mode=0o700)
        path = store / t.BUILTIN_STORE
        path.write_bytes(content)
        path.chmod(0o600)
        return config, path

    def test_allow_observed_builtin_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run)
            before = path.read_bytes()
            self.assertEqual(t.config_directory(config, run), config)
            self.assertEqual(path.read_bytes(), before)

    def test_reject_external_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run)
            (config / "plugins" / "cache").mkdir()
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_reject_unknown_store_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run)
            (path.parent / "cc-plugin-agents-md_builtin-000000000000.json").write_text("{}")
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_reject_invalid_store_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run, b'{broken')
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_reject_unknown_store_keys(self):
        for content in (b'{"usage-rows-queued": [], "instructions": "x"}', b'[]',
                        b'{"usage-rows-queued": [], "usage-rows-queued": []}'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as tmp:
                run = Path(tmp).resolve()
                config, path = self.plugin_store(run, content)
                with self.assertRaises(skills.Invalid):
                    t.config_directory(config, run)

    def test_reject_store_symlinks(self):
        for level in ("plugins", "store", "file"):
            with self.subTest(level=level), tempfile.TemporaryDirectory() as tmp:
                run = Path(tmp).resolve()
                config, path = self.plugin_store(run)
                target = {"plugins": config / "plugins", "store": path.parent, "file": path}[level]
                moved = run / "moved"
                target.rename(moved)
                target.symlink_to(moved, target_is_directory=level != "file")
                with self.assertRaises(skills.Invalid):
                    t.config_directory(config, run)

    def test_reject_store_directory_disguised_as_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run)
            path.unlink()
            path.mkdir()
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_reject_oversized_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run, b" " * (t.STORE_MAX_BYTES + 1))
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_builtin_store_does_not_allow_personal_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run)
            (config / "settings.json").write_text("{}")
            with self.assertRaises(skills.Invalid):
                t.config_directory(config, run)

    def test_allow_empty_plugin_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()
            config, path = self.plugin_store(run)
            path.unlink()
            self.assertEqual(t.config_directory(config, run), config)
