"""Static contract tests; these do not simulate model selection."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import claude_trials as t
import skills


class RoutingCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = skills.load_catalog(t.ROOT)
        cls.source = (t.ROOT / "routing/skill-selection.md").read_text(encoding="utf-8")
        cls.rules = re.findall(r"^- `([a-z-]+)` — (.+)$", cls.source, re.M)

    def test_exact_catalog_coverage(self):
        names = [name for name, _ in self.rules]
        self.assertEqual(len(names), 14)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), set(self.catalog))
        catalog_source = (t.ROOT / "references/core/skill-routing.md").read_text(encoding="utf-8")
        self.assertEqual(set(names), set(re.findall(r"^\| `([a-z-]+)` \|", catalog_source, re.M)))

    def test_each_rule_has_exclusion_and_is_short(self):
        for name, rule in self.rules:
            with self.subTest(skill=name):
                self.assertIn("No ", rule)
                self.assertLessEqual(len(rule), 500)

    def test_total_context_bounded(self):
        payload, info = t.trial_routing.render(t.ROOT, "skill-selection")
        self.assertLessEqual(len(payload), 8192)
        self.assertEqual(info["rendered_sha256"], skills.sha(payload))
        self.assertFalse(info["loaded_by_agent_verified"])

    def test_not_case_specific(self):
        cases = skills.read_json(t.ROOT / "tests/acceptance/cases.json")["cases"]
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertNotIn(case["id"], self.source)
                self.assertNotIn(case["prompt"], self.source)
        self.assertNotIn("EXPECTED.md", self.source)

    def test_safety_and_no_skill(self):
        for phrase in ("Activar no autoriza escritura", "no actives una skill de diseño",
                       "no simules activación", "antes de investigar",
                       "No encadenar skills automáticamente", "entregables distintos"):
            self.assertIn(phrase, self.source)

    def test_critical_boundaries_present(self):
        rules = dict(self.rules)
        for name, phrases in {
            "design-token-sync": ("un solo token", "falta de aprobación", "incidental"),
            "design-system-audit": ("global", "sincronizar valores concretos"),
            "figma-to-react": ("Figma en React", "diseño desde código"),
            "react-to-figma": ("React existente", "Figma a código"),
            "design-qa": ("diseño aprobado", "versiones históricas"),
            "visual-regression": ("entre versiones", "diseño aprobado"),
            "component-create": ("API", "documentar solamente"),
            "storybook-create": ("contrato de producción intacto", "cambiar API"),
            "responsive-review": ("contenedor", "igual resolución"),
            "accessibility-review": ("WCAG", "adaptación de tamaño"),
        }.items():
            for phrase in phrases:
                with self.subTest(skill=name, phrase=phrase):
                    self.assertIn(phrase, rules[name])

    def test_policy_bytes_unchanged_in_composition(self):
        policy, pi = t.trial_policy.render(t.ROOT, "design-safety")
        routing, ri = t.trial_routing.render(t.ROOT, "skill-selection")
        combined, meta = t.trial_routing.compose(t.ROOT, "design-safety", "skill-selection", t.trial_policy)
        self.assertEqual(combined, policy + t.trial_routing.SEPARATOR + routing)
        self.assertEqual(meta["policy"], pi)
        self.assertEqual(meta["routing"], ri)
        self.assertEqual(meta["instruction_context"]["policy_bytes"], len(policy))
        self.assertEqual(meta["instruction_context"]["rendered_sha256"], skills.sha(combined))
        self.assertFalse(meta["instruction_context"]["loaded_by_agent_verified"])

    def test_no_procedures_embedded(self):
        payload, _ = t.trial_routing.render(t.ROOT, "skill-selection")
        for name, (_, files) in self.catalog.items():
            with self.subTest(skill=name):
                self.assertNotIn(files["SKILL.md"], payload)
