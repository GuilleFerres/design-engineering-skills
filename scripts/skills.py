#!/usr/bin/env python3
"""Validate, build and install Design Engineering Skills (stdlib only)."""
import argparse
import hashlib
import io
import json
import os
import posixpath
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = frozenset('accessibility-review component-create design-qa design-system-audit design-token-sync enterprise-ui figma-to-react react-to-figma responsive-review storybook-create ui-redesign ui-review ux-review visual-regression'.split())
NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')
PART = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*\Z')
RESOURCE_ROOTS = {'references', 'assets', 'scripts'}
STATE = '.design-engineering-skills-state.json'
AGENTS = {'claude-code': '.claude', 'cursor': '.cursor'}


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def relative(value):
    require(isinstance(value, str) and value, 'Ruta vacía o inválida')
    parts = value.split('/')
    for p in parts:
        require(PART.fullmatch(p) and not p.endswith('.') and p.split('.')[0].upper() not in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}, f'Ruta insegura: {value}')
    return parts


def safe_join(root, value):
    path = root
    for part in relative(value):
        path = path / part
        require(not path.is_symlink(), f'Enlace simbólico no permitido: {path}')
    return path


def regular(path):
    require(not path.is_symlink() and path.is_file() and stat.S_ISREG(path.stat().st_mode), f'Archivo regular requerido: {path}')
    return path.read_bytes()


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'Clave JSON duplicada: {key}')
        result[key] = value
    return result


def read_json(path):
    return json.loads(regular(path).decode('utf-8'), object_pairs_hook=unique_pairs)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def hashes(files):
    return {p: sha(b) for p, b in sorted(files.items())}


def metadata(data, name):
    # Deliberately validate the repository's narrow, standard YAML subset, not arbitrary YAML.
    lines = data.decode('utf-8').splitlines()
    require(len(lines) > 5 and lines[0] == '---' and '---' in lines[1:], f'Frontmatter ausente: {name}')
    end = lines.index('---', 1)
    head = lines[1:end]
    require(len(head) >= 3 and head[0] == f'name: {name}' and head[1] == 'description: >-' and all(x.startswith('  ') and x.strip() for x in head[2:]), f'Frontmatter no admitido: {name}')
    description = ' '.join(x.strip() for x in head[2:])
    require(NAME.fullmatch(name) and len(name) <= 64 and 0 < len(description) <= 1024 and '\x00' not in description, f'Metadatos inválidos: {name}')
    require(any(x.strip() for x in lines[end + 1:]), f'Procedimiento vacío: {name}')
    return description


def markdown_links(data):
    fence = None
    for line in data.decode('utf-8').splitlines():
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line[marker.end():].strip():
                fence = None
            continue
        if fence or line.startswith(('    ', '\t')):
            continue
        line = re.sub(r'(`+).*?\1', '', line)
        for match in re.finditer(r'\[[^\]\n]*\]\(\s*(?:<([^>]+)>|([^\s)]+))', line):
            yield match.group(1) or match.group(2)
        definition = re.match(r'^ {0,3}\[[^\]]+\]:\s*(?:<([^>]+)>|(\S+))', line)
        if definition:
            yield definition.group(1) or definition.group(2)


def local_link(origin, target):
    url = urlsplit(target)
    if url.scheme in {'http', 'https', 'mailto'}:
        return None
    require(not url.scheme and not url.netloc, f'Enlace no portable: {origin}: {target}')
    path = unquote(url.path)
    if not path:
        return None
    require(not path.startswith('/') and '\\' not in path, f'Enlace absoluto: {origin}: {target}')
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(origin), path))
    relative(resolved)
    return resolved


def validate_links(files, name):
    graph = {}
    for path, data in files.items():
        if path.lower().endswith('.md'):
            links = {local_link(path, link) for link in markdown_links(data)} - {None}
            require(links <= files.keys(), f'{name}/{path}: enlaces ausentes: {sorted(links - files.keys())}')
            graph[path] = links
    reachable = {'SKILL.md'}
    pending = ['SKILL.md']
    while pending:
        for link in graph.get(pending.pop(), set()) - reachable:
            reachable.add(link)
            pending.append(link)
    require(all(p in reachable for p in files if p.startswith('references/')), f'{name}: referencias declaradas no alcanzables desde SKILL.md')


def validate_paths(files):
    seen, spellings = set(), {}
    for path in files:
        parts = relative(path)
        key = path.casefold()
        require(key not in seen, f'Colisión de rutas: {path}')
        seen.add(key)
        for i in range(1, len(parts) + 1):
            prefix = '/'.join(parts[:i])
            require(spellings.setdefault(prefix.casefold(), prefix) == prefix, f'Colisión de mayúsculas/minúsculas: {prefix}')
    for key in seen:
        parts = key.split('/')
        require(not any('/'.join(parts[:i]) in seen for i in range(1, len(parts))), f'Colisión archivo/directorio: {key}')


def load_skill(root, name):
    require(NAME.fullmatch(name) and len(name) <= 64, f'Nombre inválido: {name}')
    folder = safe_join(root, f'skills/{name}')
    require(folder.is_dir(), f'Skill ausente: {name}')
    skill = regular(safe_join(folder, 'SKILL.md'))
    description = metadata(skill, name)
    manifest = read_json(safe_join(folder, 'manifest.json'))
    require(isinstance(manifest, dict) and set(manifest) == {'schema_version', 'name', 'resources'} and type(manifest['schema_version']) is int and manifest['schema_version'] == 1 and manifest['name'] == name and isinstance(manifest['resources'], list), f'Manifiesto inválido: {name}')
    files = {'SKILL.md': skill}
    for resource in manifest['resources']:
        require(isinstance(resource, dict) and set(resource) == {'source', 'destination'}, f'Recurso inválido: {name}')
        source, dest = resource['source'], resource['destination']
        src_parts, dst_parts = relative(source), relative(dest)
        require(len(src_parts) > 1 and len(dst_parts) > 1 and src_parts[0] in RESOURCE_ROOTS and src_parts[0] == dst_parts[0], f'Raíz de recurso inválida: {name}: {source} -> {dest}')
        require(dest not in files, f'Destino duplicado: {name}/{dest}')
        files[dest] = regular(safe_join(root, source))
    validate_paths(files)
    validate_links(files, name)
    return description, files


def load_catalog(root, expected=EXPECTED):
    folder = safe_join(root, 'skills')
    require(folder.is_dir(), 'Directorio skills ausente')
    children = list(folder.iterdir())
    require(not any(p.is_symlink() for p in children), 'Enlace simbólico en skills/')
    names = {p.name for p in children if p.is_dir()}
    require(names == set(expected), f'Catálogo distinto del esperado: faltan {sorted(set(expected) - names)}, sobran {sorted(names - set(expected))}')
    return {name: load_skill(root, name) for name in sorted(names)}


def version_of(root):
    version = regular(safe_join(root, 'VERSION')).decode('utf-8').strip()
    require(re.fullmatch(r'\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?', version), 'VERSION inválida')
    return version


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_STORED) as archive:
        for path, content in sorted(files.items()):
            info = zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, content)
    return buffer.getvalue()


def generated(catalog, version):
    all_files, zips = {}, {}
    for name, (_, files) in catalog.items():
        entries = {f'{name}/{path}': content for path, content in files.items()}
        all_files.update(entries)
        zips[f'{name}.zip'] = zip_bytes(entries)
    zips['design-engineering-skills.zip'] = zip_bytes(all_files)
    combined = {**{f'skills/{p}': b for p, b in all_files.items()}, **{f'zips/{p}': b for p, b in zips.items()}}
    index = {'schema_version': 1, 'version': version, 'files': hashes(combined), 'skills': {n: {'description_length': len(d), 'files': hashes(f)} for n, (d, f) in catalog.items()}}
    return all_files, zips, json_bytes(index)


def inventory(folder):
    require(not folder.is_symlink() and folder.is_dir(), f'Directorio regular requerido: {folder}')
    files, dirs = {}, set()
    for root, subdirs, names in os.walk(folder, followlinks=False):
        for entry in subdirs:
            path = Path(root) / entry
            require(not path.is_symlink(), f'Enlace simbólico no permitido: {path}')
            dirs.add(path.relative_to(folder).as_posix())
        for entry in names:
            path = Path(root) / entry
            files[path.relative_to(folder).as_posix()] = sha(regular(path))
    validate_paths(files)
    expected_dirs = {'/'.join(parts[:i]) for p in files for parts in [p.split('/')] for i in range(1, len(parts))}
    require(dirs == expected_dirs, f'Directorios adicionales o vacíos: {folder}')
    return files


def exists(path):
    return path.exists() or path.is_symlink()


@contextmanager
def lock(base, name):
    path = base / name
    try:
        path.mkdir()
    except FileExistsError as exc:
        raise Invalid(f'Operación bloqueada: {path}. Comprueba que no hay otro proceso antes de retirar un bloqueo residual.') from exc
    try:
        yield
    finally:
        path.rmdir()


def write_payload(path, payload):
    if isinstance(payload, bytes):
        path.write_bytes(payload)
    else:
        path.mkdir()
        for rel, content in payload.items():
            target = safe_join(path, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


def replace_batch(base, replacements):
    """Stage on the same filesystem; restore moved originals on ordinary failures."""
    stage = Path(tempfile.mkdtemp(prefix='.des-stage-', dir=base))
    moved = []
    try:
        for i, (_, payload) in enumerate(replacements):
            write_payload(stage / f'new-{i}', payload)
        for i, (target, _) in enumerate(replacements):
            old, new = stage / f'old-{i}', stage / f'new-{i}'
            require(not target.is_symlink(), f'Destino simbólico: {target}')
            record = [target, old, new, False, False]
            moved.append(record)
            if exists(target):
                target.rename(old)
                record[3] = True
            require(not exists(target), f'Destino ocupado durante escritura: {target}')
            new.rename(target)
            record[4] = True
    except BaseException:
        try:
            for target, old, new, had_old, installed in reversed(moved):
                if installed:
                    target.rename(new)
                if had_old:
                    require(not exists(target), f'Destino ocupado durante reversión: {target}')
                    old.rename(target)
        except BaseException as exc:
            raise Invalid(f'Reversión incompleta. Conserva los archivos de recuperación en {stage}: {exc}') from exc
        shutil.rmtree(stage)
        raise
    shutil.rmtree(stage)


def build(root, catalog, version):
    output = safe_join(root, 'dist')
    output.mkdir(exist_ok=True)
    all_files, zips, index = generated(catalog, version)
    with lock(output, '.des-build.lock'):
        index_path = output / 'index.json'
        targets = [output / 'skills', output / 'zips']
        if exists(index_path):
            previous = read_json(index_path)
            require(isinstance(previous, dict) and previous.get('schema_version') == 1 and isinstance(previous.get('files'), dict), 'Índice de distribución inválido')
            actual = {f'{target.name}/{p}': h for target in targets for p, h in inventory(target).items()}
            require(actual == previous['files'], 'dist contiene cambios ajenos o archivos ausentes; no se sobrescribe')
            if regular(index_path) == index:
                return False
        else:
            require(not any(exists(t) for t in targets), 'dist/skills o dist/zips preexistentes sin índice; no se sobrescriben')
        replace_batch(output, [(targets[0], all_files), (targets[1], zips), (index_path, index)])
    return True


def read_state(base):
    path = base / STATE
    if not exists(path):
        return {'schema_version': 1, 'skills': {}}
    state = read_json(path)
    require(isinstance(state, dict) and set(state) == {'schema_version', 'skills'} and type(state['schema_version']) is int and state['schema_version'] == 1 and isinstance(state['skills'], dict), f'Registro de instalación inválido: {path}')
    for name, item in state['skills'].items():
        require(NAME.fullmatch(name) and isinstance(item, dict) and set(item) == {'version', 'files'} and isinstance(item['version'], str) and isinstance(item['files'], dict) and 'SKILL.md' in item['files'], f'Registro inválido: {name}')
        validate_paths(item['files'])
        require(all(isinstance(h, str) and re.fullmatch(r'[0-9a-f]{64}', h) for h in item['files'].values()), f'Hashes inválidos: {name}')
    return state


def plan_install(base, catalog, version, mode, selected):
    require(not base.is_symlink() and (not exists(base) or base.is_dir()), f'Destino inválido: {base}')
    skills_dir = safe_join(base, 'skills')
    require(not exists(skills_dir) or skills_dir.is_dir(), f'Destino inválido: {skills_dir}')
    state = read_state(base)
    existing_names = {p.name for p in skills_dir.iterdir()} if skills_dir.is_dir() else set()
    names = sorted(set(selected) if selected else (set(catalog) if mode == 'install' else set(state['skills'])))
    require(names, 'No hay skills gestionadas para actualizar')
    require(set(names) <= catalog.keys(), f'Skills desconocidas: {sorted(set(names) - catalog.keys())}')
    changes, messages = [], []
    for name in names:
        require(not any(p.casefold() == name.casefold() and p != name for p in existing_names), f'{name}: colisión con instalación de nombre equivalente')
        target = safe_join(skills_dir, name)
        old = state['skills'].get(name)
        files = catalog[name][1]
        desired = hashes(files)
        if old is None:
            require(not exists(target), f'{name}: instalación ajena existente; no se sobrescribe')
            require(mode == 'install', f'{name}: no está gestionada; usa install')
            action = 'instalar'
        else:
            require(exists(target) and inventory(target) == old['files'], f'{name}: instalación modificada o ausente; conserva los cambios y resuelve manualmente')
            if old['files'] == desired:
                messages.append(f'{name}: sin cambios')
                continue
            require(mode == 'update', f'{name}: ya instalada con otra versión; usa update')
            action = 'actualizar'
        messages.append(f'{name}: {action}')
        changes.append((target, files))
        state['skills'][name] = {'version': version, 'files': desired}
    if changes:
        changes.append((base / STATE, json_bytes(state)))
    return changes, messages


def install(base, catalog, version, mode, selected=None, dry_run=False):
    changes, messages = plan_install(base, catalog, version, mode, selected)
    if dry_run or not changes:
        return messages
    base.mkdir(exist_ok=True)
    with lock(base, '.des-install.lock'):
        changes, messages = plan_install(base, catalog, version, mode, selected)
        if changes:
            safe_join(base, 'skills').mkdir(exist_ok=True)
            replace_batch(base, changes)
    return messages


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    validate = commands.add_parser('validate')
    validate.add_argument('--claude-app', action='store_true', help='Exigir límite documental de 200 caracteres')
    commands.add_parser('build')
    for command in ('install', 'update'):
        sub = commands.add_parser(command)
        sub.add_argument('--target', required=True, choices=AGENTS)
        sub.add_argument('--scope', choices=('user', 'project'), default='user')
        sub.add_argument('--project', type=Path)
        sub.add_argument('--skill', action='append', choices=sorted(EXPECTED))
        sub.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    try:
        catalog = load_catalog(ROOT)
        version = version_of(ROOT)
        warnings = [f'{n}: {len(d)} caracteres (máximo documentado: 200)' for n, (d, _) in catalog.items() if len(d) > 200]
        if args.command in ('validate', 'build') and warnings:
            print('Compatibilidad Claude web pendiente:\n' + '\n'.join(warnings), file=sys.stderr)
        if args.command == 'validate':
            require(not args.claude_app or not warnings, 'Hay descripciones incompatibles con el límite documentado de Claude web')
            print(f'{len(catalog)} skills válidas para el contrato de autoría v1 ({version}).')
        elif args.command == 'build':
            changed = build(ROOT, catalog, version)
            print(f'dist: {len(catalog)} paquetes individuales + ZIP colectivo; ' + ('generados' if changed else 'sin cambios'))
        else:
            require((args.scope == 'project') == (args.project is not None), 'Para ámbito project indica --project; no lo uses con user')
            parent = args.project.expanduser().resolve(strict=True) if args.project else Path.home().resolve(strict=True)
            require(parent.is_dir(), f'Directorio base inválido: {parent}')
            base = parent / AGENTS[args.target]
            print(f'{"Simulación" if args.dry_run else "Destino"}: {base / "skills"}')
            for message in install(base, catalog, version, args.command, args.skill, args.dry_run):
                print(message)
        return 0
    except (OSError, ValueError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(cli())
