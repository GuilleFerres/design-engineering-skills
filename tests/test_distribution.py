import importlib.util
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'skills.py'
if not SCRIPT.is_file():
    SCRIPT = Path(__file__).with_name('skills.py')
spec = importlib.util.spec_from_file_location('distribution', SCRIPT)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'source'
        self.root.mkdir()
        self.base = self.root.parent / '.claude'
        self.name = 'sample-skill'
        self.folder = self.root / 'skills' / self.name
        self.folder.mkdir(parents=True)
        self.reference = self.root / 'references' / 'core' / 'example.md'
        self.reference.parent.mkdir(parents=True)
        self.reference.write_text('# Ejemplo\n', encoding='utf-8')
        self.skill = self.folder / 'SKILL.md'
        self.skill.write_text('---\nname: sample-skill\ndescription: >-\n  Revisa un ejemplo.\n---\n\n# Procedimiento\n[Ejemplo](references/example.md)\n', encoding='utf-8')
        self.manifest = self.folder / 'manifest.json'
        self.resource = {'source': 'references/core/example.md', 'destination': 'references/example.md'}
        self.write_manifest([self.resource])
        (self.root / 'VERSION').write_text('2.0.0-alpha.7\n', encoding='utf-8')

    def write_manifest(self, resources):
        self.manifest.write_bytes(d.json_bytes({'schema_version': 1, 'name': self.name, 'resources': resources}))

    def catalog(self):
        return d.load_catalog(self.root, {self.name})

    def test_build_reproducible_and_autonomous(self):
        dist = self.root / 'dist'
        dist.mkdir()
        (dist / 'README.md').write_text('keep', encoding='utf-8')
        catalog = self.catalog()
        self.assertTrue(d.build(self.root, catalog, '2.0.0-alpha.7'))
        self.assertFalse(d.build(self.root, catalog, '2.0.0-alpha.7'))
        first = (dist / 'zips' / f'{self.name}.zip').read_bytes()
        with zipfile.ZipFile(BytesIO(first)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), {f'{self.name}/SKILL.md', f'{self.name}/references/example.md'})
            self.assertEqual(z.read(f'{self.name}/SKILL.md'), self.skill.read_bytes())
        self.assertEqual(first, (dist / 'zips' / 'design-engineering-skills.zip').read_bytes())
        self.assertEqual((dist / 'README.md').read_text(), 'keep')
        self.reference.write_text('# Cambio\n', encoding='utf-8')
        self.assertTrue(d.build(self.root, self.catalog(), '2.0.0-alpha.8'))
        self.assertNotEqual(first, (dist / 'zips' / f'{self.name}.zip').read_bytes())

    def test_build_refuses_modified_output(self):
        d.build(self.root, self.catalog(), '2.0.0-alpha.7')
        extra = self.root / 'dist' / 'skills' / self.name / 'foreign.md'
        extra.write_text('keep', encoding='utf-8')
        with self.assertRaises(d.Invalid):
            d.build(self.root, self.catalog(), '2.0.0-alpha.7')
        self.assertEqual(extra.read_text(), 'keep')

    def test_dry_run_and_install_update(self):
        catalog = self.catalog()
        self.assertEqual(d.install(self.base, catalog, '1', 'install', dry_run=True), [f'{self.name}: instalar'])
        self.assertFalse(self.base.exists())
        d.install(self.base, catalog, '1', 'install')
        installed = self.base / 'skills' / self.name
        self.assertEqual(d.inventory(installed), d.hashes(catalog[self.name][1]))
        self.assertFalse((installed / 'manifest.json').exists())
        self.assertFalse((self.base / 'skills' / 'manifest.json').exists())
        self.assertEqual(d.install(self.base, catalog, '1', 'install'), [f'{self.name}: sin cambios'])
        foreign = self.base / 'skills' / 'foreign'
        foreign.mkdir()
        (foreign / 'SKILL.md').write_text('keep', encoding='utf-8')
        self.reference.write_text('# Cambio\n', encoding='utf-8')
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '2', 'install')
        d.install(self.base, self.catalog(), '2', 'update')
        self.assertEqual(d.inventory(installed), d.hashes(self.catalog()[self.name][1]))
        self.assertEqual((foreign / 'SKILL.md').read_text(), 'keep')
        self.assertEqual(d.read_state(self.base)['skills'][self.name]['version'], '2')

    def test_unknown_installation_is_not_adopted(self):
        target = self.base / 'skills' / self.name
        target.mkdir(parents=True)
        (target / 'SKILL.md').write_bytes(self.skill.read_bytes())
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '1', 'install')
        self.assertFalse((self.base / d.STATE).exists())

    def test_local_changes_block_update(self):
        d.install(self.base, self.catalog(), '1', 'install')
        target = self.base / 'skills' / self.name / 'SKILL.md'
        target.write_text('custom', encoding='utf-8')
        old_state = (self.base / d.STATE).read_bytes()
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '2', 'update')
        self.assertEqual(target.read_text(), 'custom')
        self.assertEqual((self.base / d.STATE).read_bytes(), old_state)

    def test_case_collision_and_symlink_in_installed_tree(self):
        foreign = self.base / 'skills' / self.name.upper()
        foreign.mkdir(parents=True)
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '1', 'install')
        foreign.rmdir()
        d.install(self.base, self.catalog(), '1', 'install')
        target = self.base / 'skills' / self.name / 'references' / 'example.md'
        target.unlink()
        try:
            target.symlink_to(self.reference)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '1', 'update')

    def test_update_without_ownership(self):
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '1', 'update')
        self.assertFalse(self.base.exists())

    def test_missing_source_and_broken_link(self):
        self.reference.unlink()
        with self.assertRaises(d.Invalid):
            self.catalog()
        self.reference.write_text('[missing](other.md)\n', encoding='utf-8')
        with self.assertRaises(d.Invalid):
            self.catalog()

    def test_escape_and_collisions(self):
        for path in ('../outside.md', '/tmp/outside.md', 'references/../../escape.md', 'references\\escape.md', 'references/C:foo.md', 'references/.env'):
            with self.subTest(path=path):
                self.write_manifest([dict(self.resource, destination=path)])
                with self.assertRaises(d.Invalid):
                    self.catalog()
        self.write_manifest([self.resource, self.resource])
        with self.assertRaises(d.Invalid):
            self.catalog()
        self.write_manifest([self.resource, dict(self.resource, destination='references/Example.md')])
        with self.assertRaises(d.Invalid):
            self.catalog()
        with self.assertRaises(d.Invalid):
            d.validate_paths({'references/Foo/a.md': b'a', 'references/foo/b.md': b'b'})

    def test_symbolic_resource_and_target(self):
        self.reference.unlink()
        try:
            self.reference.symlink_to(self.skill)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        with self.assertRaises(d.Invalid):
            self.catalog()
        self.reference.unlink()
        self.reference.write_text('# Ejemplo\n', encoding='utf-8')
        self.base.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(d.Invalid):
            d.install(self.base, self.catalog(), '1', 'install')

    def test_metadata_and_duplicate_json(self):
        original = self.skill.read_bytes()
        self.skill.write_bytes(original.replace(b'name: sample-skill', b'name: other'))
        with self.assertRaises(d.Invalid):
            self.catalog()
        self.skill.write_bytes(original)
        self.manifest.write_text('{"schema_version":1,"schema_version":1}', encoding='utf-8')
        with self.assertRaises(d.Invalid):
            self.catalog()

    def test_markdown_transitive_and_code_examples(self):
        second = self.reference.with_name('second.md')
        second.write_text('# Segunda\n', encoding='utf-8')
        self.reference.write_text('[Segunda](second.md#heading)\n```md\n[Example](not-real.md)\n```\n', encoding='utf-8')
        self.write_manifest([self.resource, {'source': 'references/core/second.md', 'destination': 'references/second.md'}])
        self.assertIn('references/second.md', self.catalog()[self.name][1])
        self.reference.write_text('[Escape](../../outside.md)\n', encoding='utf-8')
        with self.assertRaises(d.Invalid):
            self.catalog()

    def test_rollback_on_rename_failure(self):
        a, b = self.root / 'a', self.root / 'b'
        a.write_bytes(b'old-a')
        b.write_bytes(b'old-b')
        rename = Path.rename
        def fail_once(path, target):
            if path.name == 'new-1':
                raise OSError('simulated failure')
            return rename(path, target)
        with patch.object(Path, 'rename', fail_once):
            with self.assertRaises(OSError):
                d.replace_batch(self.root, [(a, b'new-a'), (b, b'new-b')])
        self.assertEqual(a.read_bytes(), b'old-a')
        self.assertEqual(b.read_bytes(), b'old-b')
        self.assertFalse(list(self.root.glob('.des-stage-*')))


class RepositoryTests(unittest.TestCase):
    def test_catalog_and_all_packages(self):
        root = SCRIPT.resolve().parents[1]
        if not (root / 'skills').is_dir():
            self.skipTest('checkout not available')
        catalog = d.load_catalog(root)
        self.assertEqual(set(catalog), d.EXPECTED)
        all_files, zips, index = d.generated(catalog, d.version_of(root))
        self.assertEqual(len(zips), 15)
        with zipfile.ZipFile(BytesIO(zips['design-engineering-skills.zip'])) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), set(all_files))
        self.assertEqual(d.generated(catalog, d.version_of(root)), (all_files, zips, index))
        for name, (_, files) in catalog.items():
            with zipfile.ZipFile(BytesIO(zips[f'{name}.zip'])) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(set(z.namelist()), {f'{name}/{p}' for p in files})
                for p, content in files.items():
                    self.assertEqual(z.read(f'{name}/{p}'), content)
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve() / '.cursor'
            d.install(base, catalog, d.version_of(root), 'install')
            for name, (_, files) in catalog.items():
                self.assertEqual(d.inventory(base / 'skills' / name), d.hashes(files))


if __name__ == '__main__':
    unittest.main()
