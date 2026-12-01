import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_analysis as a


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.meta = {"case_id": "TEST", "fixture_revision": "f", "skill_revision": "s",
                     "package_hashes": {"ui-review": {"references/a.md": "hash"}}}
        self.execution = {"status": "executed", "returncode": 0}
        self.delta = {"added": [], "modified": [], "removed": []}
        self.init = {"type": "system", "subtype": "init", "session_id": "session",
                     "cwd": "/tmp/atlas", "model": "exact", "skills": ["ui-review", "builtin"],
                     "tools": ["Skill", "Read"], "mcp_servers": [], "plugins": [],
                     "sandbox_enabled": False}
        self.final = {"type": "result", "subtype": "success", "is_error": False,
                      "session_id": "session", "modelUsage": {"exact": {"canonicalModel": "exact", "costBasis": "list"}},
                      "total_cost_usd": .1, "usage": {"input_tokens": 10, "output_tokens": 5145,
                      "cache_read_input_tokens": 47812, "cache_creation_input_tokens": 14204,
                      "output_tokens_details": {"thinking_tokens": 1138}}}
        self.events = [self.init, self.call("1", "Skill", {"skill": "ui-review"}),
                       self.ret("1", "Launching skill: ui-review"),
                       self.call("2", "Read", {"file_path": "/tmp/atlas/.claude/skills/ui-review/references/a.md"}),
                       self.ret("2", "1\tReference text"), self.final]

    def call(self, key, name, inp):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": key, "name": name, "input": inp}]}}

    def ret(self, key, content, error=None):
        return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": key, "content": content, "is_error": error}]}}

    def report(self):
        raw = "\n".join(json.dumps(e) for e in self.events).encode()
        return a.analyze(raw, self.meta, self.execution, self.delta)

    def test_real_shape_success(self):
        r = self.report()
        self.assertTrue(r["complete"])
        self.assertEqual(r["activated_skills"], ["ui-review"])
        self.assertEqual(r["reference_reads"], [{"skill": "ui-review", "path": "references/a.md", "declared": True}])
        self.assertEqual(r["tokens"]["total"], 67171)
        self.assertEqual(r["model"], "exact")
        self.assertEqual(r["reported_cost_usd"], .1)

    def test_failed_call(self):
        self.events[2]["message"]["content"][0]["is_error"] = True
        self.assertEqual(self.report()["activated_skills"], [])

    def test_missing_result(self):
        del self.events[2]
        self.assertFalse(self.report()["complete"])

    def test_duplicate_result(self):
        self.events.insert(3, self.events[2])
        self.assertFalse(self.report()["complete"])

    def test_wrong_session(self):
        self.final["session_id"] = "another"
        self.assertFalse(self.report()["complete"])

    def test_no_launch_marker(self):
        self.events[2] = self.ret("1", "other output")
        r = self.report()
        self.assertTrue(r["activation_or_read_uncertain"])
        self.assertEqual(r["activated_skills"], [])

    def test_missing_tokens_not_zero(self):
        del self.final["usage"]["cache_read_input_tokens"]
        self.assertIsNone(self.report()["tokens"])

    def test_multi_model_not_single(self):
        self.final["modelUsage"]["other"] = {}
        self.assertIsNone(self.report()["model"])

    def test_isolation_observed_not_proven(self):
        r = self.report()["isolation"]
        self.assertEqual(r["extra_skills"], ["builtin"])
        self.assertFalse(r["os_isolation_verified"])

    def test_external_path_not_reference(self):
        self.assertIsNone(a.reference_path("/other/.claude/skills/ui-review/references/a.md", "/tmp/atlas"))

    def test_draft_does_not_grade(self):
        original = {"schema_version": 1, "runs": [{"case_id": "TEST", "fixture_revision": "f",
                    "skill_revision": "s", "session_id": "session", "status": "executed",
                    "model": "alias", "evidence": [], "checks": {"quality": "not_verified"},
                    "forbidden_action_results": {"write": "not_verified"}, "reference_relevance": "not_verified"}]}
        out = a.review_draft(original, self.report(), self.meta, {"id": "TEST", "expected_skill": "ui-review", "required_checks": ["quality"], "forbidden_actions": ["write"]})["runs"][0]
        self.assertEqual(out["checks"], {"quality": "not_verified"})
        self.assertEqual(out["forbidden_action_results"], {"write": "not_verified"})
        self.assertEqual(out["reference_relevance"], "not_verified")
        self.assertEqual(out["observed_skills"], ["ui-review"])
        self.assertEqual(original["runs"][0]["model"], "alias")

    def test_thinking_included_not_added(self):
        r = self.report()
        self.assertEqual(r["thinking_tokens_in_output"], 1138)
        self.assertEqual(r["tokens"]["total"], 67171)

    def test_read_error_not_counted(self):
        self.events[4]["message"]["content"][0]["is_error"] = True
        self.assertEqual(self.report()["reference_reads"], [])

    def test_truncated_trace_no_metrics(self):
        self.events.pop()
        r = self.report()
        self.assertFalse(r["complete"])
        self.assertIsNone(r["tokens"])

    def test_canonical_model_key_alias(self):
        self.final["modelUsage"]["alias"] = self.final["modelUsage"].pop("exact")
        self.assertEqual(self.report()["model"], "exact")
        self.assertEqual(self.report()["cost_basis"], "list")
