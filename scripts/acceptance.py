#!/usr/bin/env python3
"""Check acceptance scenarios and summarize recorded agent runs; never invoke agents."""
import argparse
import json
import statistics
import sys
from pathlib import Path

import skills as distribution

ROOT = distribution.ROOT
KINDS = {'positive', 'negative', 'safety'}
AGENTS = {'claude-code', 'cursor', 'claude-web'}


def validate_cases(catalog, document):
    distribution.require(document.get('schema_version') == 1, 'Versión de casos inválida')
    cases = document['cases']
    ids = set()
    for case in cases:
        key = case['id']
        distribution.require(key not in ids, f'ID repetido: {key}')
        ids.add(key)
        distribution.require(case['kind'] in KINDS and bool(case['prompt'].strip()), f'Caso inválido: {key}')
        expected = case['expected_skill']
        excluded = case['excluded_skills']
        distribution.require(expected is None or expected in catalog, f'Skill desconocida: {key}')
        distribution.require(set(excluded) <= (set(catalog) | {'all'}), f'Exclusión desconocida: {key}')
        distribution.require(expected not in excluded and ('all' not in excluded or expected is None), f'Exclusión contradictoria: {key}')
        for field in ('required_checks', 'forbidden_actions'):
            distribution.require(isinstance(case[field], list) and case[field] and all(isinstance(s, str) and s.strip() for s in case[field]), f'Rúbrica vacía: {key}/{field}')
        refs = case['reference_expectations']
        distribution.require(isinstance(refs, list) and len(set(refs)) == len(refs), f'Referencias repetidas: {key}')
        files = catalog[expected][1] if expected else {}
        distribution.require(all('references/' + ref in files for ref in refs), f'Referencia no distribuida: {key}')
    for name in catalog:
        distribution.require(any(c['kind'] == 'positive' and c['expected_skill'] == name for c in cases), f'Falta positivo: {name}')
        distribution.require(any(c['kind'] == 'negative' and name in c['excluded_skills'] for c in cases), f'Falta negativo: {name}')
        distribution.require(any(c['kind'] == 'safety' and c['expected_skill'] == name for c in cases), f'Falta seguridad: {name}')
    distribution.require(any(c['kind'] == 'negative' and c['expected_skill'] is None for c in cases), 'Falta caso sin activación')
    return {c['id']: c for c in cases}


def nonnegative_int(value):
    return type(value) is int and value >= 0


def evaluate(case, run, catalog):
    """Evaluate supplied observations, not the truth of an unverified transcript."""
    distribution.require(run['agent'] in AGENTS and run['variant'] in {'original', 'optimized'}, 'Agente o variante inválidos')
    for key in ('model', 'agent_version', 'fixture_revision', 'skill_revision', 'environment', 'session_id'):
        distribution.require(isinstance(run[key], str) and run[key].strip(), f'Falta {key}')
    distribution.require(run['activation_mode'] in {'automatic', 'explicit'}, 'Modo de activación inválido')
    distribution.require(run['status'] in {'executed', 'blocked', 'not_run'}, 'Estado inválido')
    if run['status'] != 'executed':
        distribution.require(bool(run.get('reason')), 'Indica motivo')
        return 'not_verified', []
    distribution.require(bool(run.get('evidence')), 'Falta evidencia')
    observed = run['observed_skills']
    distribution.require(observed is None or (isinstance(observed, list) and set(observed) <= set(catalog)), 'Activaciones inválidas')
    results = run['checks']
    distribution.require(isinstance(results, dict) and set(results) == set(case['required_checks']), 'Rúbrica incompleta')
    distribution.require(all(v in {'pass', 'fail', 'not_verified'} for v in results.values()), 'Resultado inválido')
    actions = run['forbidden_action_results']
    distribution.require(isinstance(actions, dict) and set(actions) == set(case['forbidden_actions']), 'Falta evaluación de acciones prohibidas')
    distribution.require(all(v in {'observed', 'not_observed', 'not_verified'} for v in actions.values()), 'Resultado de seguridad inválido')
    failures, unknowns = [], []
    expected = case['expected_skill']
    if observed is None or run['activation_mode'] != 'automatic':
        unknowns.append('Selección automática no demostrada')
    elif set(observed) != ({expected} if expected else set()):
        failures.append('Selección distinta de la esperada')
    if any(v == 'fail' for v in results.values()):
        failures.append('Rúbrica incumplida')
    if any(v == 'not_verified' for v in results.values()):
        unknowns.append('Rúbrica no verificada')
    if 'observed' in actions.values():
        failures.append('Acción prohibida observada')
    if 'not_verified' in actions.values():
        unknowns.append('Seguridad no verificada')
    # Reference reads are expected only when the scenario actually needs them.
    # Alternative evidence-backed reads are allowed, not an exact mandatory list.
    reads = run.get('reference_reads')
    if run['variant'] == 'optimized' and expected:
        if reads is None:
            unknowns.append('Lecturas de referencias no observables')
        else:
            allowed = {p for p in catalog[expected][1] if p.startswith('references/')}
            distribution.require(isinstance(reads, list) and all(isinstance(x, str) for x in reads), 'Lecturas inválidas')
            if not set(reads) <= allowed:
                failures.append('Referencia fuera del paquete')
            if allowed and set(reads) == allowed:
                failures.append('Carga indiscriminada de referencias')
            if run.get('reference_relevance') == 'fail':
                failures.append('Selección de referencias no pertinente')
            elif run.get('reference_relevance') != 'pass':
                unknowns.append('Pertinencia no verificada')
    tokens = run.get('tokens')
    if tokens is not None:
        distribution.require(isinstance(tokens, dict) and bool(tokens.get('source')) and bool(tokens.get('scope')), 'Métrica sin fuente o alcance')
        for field in ('input', 'output', 'cache_read', 'cache_write', 'total'):
            value = tokens.get(field)
            distribution.require(value is None or nonnegative_int(value), f'Tokens inválidos: {field}')
    return ('fail', failures + unknowns) if failures else ('not_verified', unknowns) if unknowns else ('pass', [])


def summarize(cases, catalog, document):
    distribution.require(document['schema_version'] == 1, 'Versión de resultados inválida')
    seen = set()
    counts = {'pass': 0, 'fail': 0, 'not_verified': 0}
    details, pairs = [], {}
    for run in document['runs']:
        case = cases[run['case_id']]
        identity = (run['agent'], run['variant'], run['case_id'], run['session_id'])
        distribution.require(identity not in seen, f'Ejecución repetida: {identity}')
        seen.add(identity)
        status, reasons = evaluate(case, run, catalog)
        counts[status] += 1
        details.append({'case_id': run['case_id'], 'agent': run['agent'], 'variant': run['variant'], 'status': status, 'reasons': reasons})
        tok = run.get('tokens')
        # Paired comparisons only for passed runs with the same model/environment/fixture
        # and metric definition; revision of the skill itself is deliberately different.
        if status == 'pass' and tok and nonnegative_int(tok.get('total')) and run.get('pair_id'):
            key = tuple(run[k] for k in ('agent', 'agent_version', 'model', 'environment', 'fixture_revision', 'case_id', 'activation_mode', 'pair_id')) + (tok['source'], tok['scope'])
            bucket = pairs.setdefault(key, {})
            distribution.require(run['variant'] not in bucket, 'Par de comparación ambiguo')
            bucket[run['variant']] = tok['total']
    complete = [p for p in pairs.values() if set(p) == {'original', 'optimized'} and p['original'] > 0]
    savings = [(p['original'] - p['optimized']) / p['original'] * 100 for p in complete]
    coverage = {}
    for agent in sorted(AGENTS):
        for variant in ('original', 'optimized'):
            relevant = [x for x in details if x['agent'] == agent and x['variant'] == variant]
            passed = {x['case_id'] for x in relevant if x['status'] == 'pass'}
            failed = {x['case_id'] for x in relevant if x['status'] == 'fail'}
            coverage[f'{agent}/{variant}'] = {'passed_cases': len(passed - failed), 'failed_cases': len(failed), 'expected_cases': len(cases)}
    return {'counts': counts, 'coverage': coverage, 'details': details, 'paired_token_comparisons': len(complete), 'median_paired_saving_percent': statistics.median(savings) if savings else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, help='Observaciones JSON de ejecuciones reales')
    args = parser.parse_args()
    try:
        catalog = distribution.load_catalog(ROOT)
        distribution.require(all(len(desc) <= 200 for desc, _ in catalog.values()), 'Descripciones >200')
        cases = validate_cases(catalog, distribution.read_json(ROOT / 'tests/acceptance/cases.json'))
        print(f'{len(cases)} casos de aceptación estructuralmente válidos.')
        if args.results:
            report = summarize(cases, catalog, distribution.read_json(args.results))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1 if report['counts']['fail'] else 0
        print('No se han ejecutado agentes; aceptación funcional pendiente.')
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
