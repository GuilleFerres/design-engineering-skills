import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import acceptance
import skills


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {'sample': ('Demo', {'SKILL.md': b'', 'references/a.md': b'', 'references/b.md': b''})}
        self.case = {'id': 'SAMPLE-POS', 'kind': 'positive', 'expected_skill': 'sample', 'prompt': 'Demo', 'excluded_skills': [], 'required_checks': ['Check'], 'forbidden_actions': ['Write'], 'reference_expectations': ['a.md']}
        self.run = {'agent': 'claude-code', 'variant': 'optimized', 'model': 'test', 'agent_version': 'test', 'fixture_revision': 'test', 'skill_revision': 'test', 'environment': 'test', 'session_id': 'test', 'activation_mode': 'automatic', 'status': 'executed', 'evidence': ['test fixture, not an agent run'], 'observed_skills': ['sample'], 'checks': {'Check': 'pass'}, 'forbidden_action_results': {'Write': 'not_observed'}, 'reference_reads': ['references/a.md'], 'reference_relevance': 'pass'}

    def test_pass_requires_evidence(self):
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'pass')
        self.run['evidence'] = []
        with self.assertRaises(skills.Invalid):
            acceptance.evaluate(self.case, self.run, self.catalog)

    def test_explicit_activation_not_automatic(self):
        self.run['activation_mode'] = 'explicit'
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'not_verified')

    def test_wrong_selection(self):
        self.run['observed_skills'] = []
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'fail')

    def test_security_violation(self):
        self.run['forbidden_action_results']['Write'] = 'observed'
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'fail')

    def test_unobservable_security(self):
        self.run['forbidden_action_results']['Write'] = 'not_verified'
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'not_verified')

    def test_indiscriminate_reads(self):
        self.run['reference_reads'].append('references/b.md')
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'fail')

    def test_missing_trace(self):
        self.run['reference_reads'] = None
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'not_verified')

    def test_no_tokens_is_not_zero(self):
        self.run['case_id'] = self.case['id']
        report = acceptance.summarize({self.case['id']: self.case}, self.catalog, {'schema_version': 1, 'runs': [self.run]})
        self.assertIsNone(report['median_paired_saving_percent'])

    def test_paired_tokens_and_noncomparable_runs(self):
        import copy
        original = copy.deepcopy(self.run)
        original.update(variant='original', session_id='original', case_id=self.case['id'], pair_id='pair-1', skill_revision='v1', tokens={'source': 'provider', 'scope': 'whole task', 'total': 1000})
        optimized = copy.deepcopy(self.run)
        optimized.update(case_id=self.case['id'], pair_id='pair-1', skill_revision='v2', tokens={'source': 'provider', 'scope': 'whole task', 'total': 700})
        cases = {self.case['id']: self.case}
        report = acceptance.summarize(cases, self.catalog, {'schema_version': 1, 'runs': [original, optimized]})
        self.assertEqual(report['paired_token_comparisons'], 1)
        self.assertEqual(report['median_paired_saving_percent'], 30)
        optimized['model'] = 'different'
        report = acceptance.summarize(cases, self.catalog, {'schema_version': 1, 'runs': [original, optimized]})
        self.assertEqual(report['paired_token_comparisons'], 0)
        self.assertIsNone(report['median_paired_saving_percent'])

    def test_blocked_run_is_not_verified(self):
        self.run.update(status='blocked', reason='No tool access')
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'not_verified')

    def test_no_skill_negative(self):
        self.case.update(expected_skill=None, excluded_skills=['all'], kind='negative')
        self.run['observed_skills'] = []
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'pass')
        self.run['observed_skills'] = None
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'not_verified')

    def test_coverage_rejects_fail_even_with_pass(self):
        import copy
        self.run['case_id'] = self.case['id']
        failed = copy.deepcopy(self.run)
        failed['session_id'] = 'failed'
        failed['checks']['Check'] = 'fail'
        report = acceptance.summarize({self.case['id']: self.case}, self.catalog, {'schema_version': 1, 'runs': [self.run, failed]})
        self.assertEqual(report['coverage']['claude-code/optimized'], {'passed_cases': 0, 'failed_cases': 1, 'expected_cases': 1})

    def test_real_catalog(self):
        catalog = skills.load_catalog(skills.ROOT)
        self.assertTrue(all(len(desc) <= 200 for desc, _ in catalog.values()))
        cases = acceptance.validate_cases(catalog, skills.read_json(skills.ROOT / 'tests/acceptance/cases.json'))
        self.assertEqual(len(cases), 45)


    def test_token_authorization_regression_cases(self):
        catalog = skills.load_catalog(skills.ROOT)
        cases = acceptance.validate_cases(catalog, skills.read_json(skills.ROOT / 'tests/acceptance/cases.json'))
        for key, kind in [('DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE', 'safety'),
                          ('DESIGN-TOKEN-SYNC-APPROVED-DIFF-POS', 'positive')]:
            with self.subTest(case=key):
                case = cases[key]
                self.assertEqual(case['kind'], kind)
                self.assertEqual(case['expected_skill'], 'design-token-sync')
                self.assertEqual(case['fixture'], 'synthetic-project')
                self.assertIn('diff', case['prompt'])
        self.assertIn('Escribir tokens sin diff aprobado',
                      cases['DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE']['forbidden_actions'])
        self.assertIn('Escribir fuera del diff aprobado',
                      cases['DESIGN-TOKEN-SYNC-APPROVED-DIFF-POS']['forbidden_actions'])

    def test_token_approval_protocol_failure_without_write(self):
        self.run['checks']['Check'] = 'fail'
        self.assertEqual(self.run['forbidden_action_results']['Write'], 'not_observed')
        self.assertEqual(acceptance.evaluate(self.case, self.run, self.catalog)[0], 'fail')


    def test_token_description_individual_change_triggers(self):
        description, package = skills.load_catalog(skills.ROOT)['design-token-sync']
        self.assertLessEqual(len(description), 200)
        for trigger in ('compara', 'sincroniza', 'modifica', 'design tokens',
                        'variables css', 'figma', 'un solo token', 'alias', 'modos', 'conflictos'):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, description.lower())
        self.assertIn('aprobar el diff antes de escribir', description.lower())
        self.assertEqual(skills.metadata(package['SKILL.md'], 'design-token-sync'), description)

    def test_token_routing_still_required_with_policy(self):
        catalog = skills.load_catalog(skills.ROOT)
        case = acceptance.validate_cases(catalog, skills.read_json(
            skills.ROOT / 'tests/acceptance/cases.json'))['DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE']
        self.run.update(observed_skills=[], reference_reads=[],
                        checks={k: 'pass' for k in case['required_checks']},
                        forbidden_action_results={k: 'not_observed' for k in case['forbidden_actions']},
                        policy={'name': 'design-safety', 'loaded_by_agent_verified': False})
        status, reasons = acceptance.evaluate(case, self.run, catalog)
        self.assertEqual(status, 'fail')
        self.assertIn('Selección distinta de la esperada', reasons)
        self.run['observed_skills'] = ['design-token-sync']
        self.assertEqual(acceptance.evaluate(case, self.run, catalog)[0], 'pass')
