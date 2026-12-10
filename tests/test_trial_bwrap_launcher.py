"""9b.1: launcher contract and policy (LAUNCHER.md section 9)."""
import ast
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_bwrap_launcher as launcher
import trial_bwrap_experiments as experiments

V = launcher


def fixture(**changes):
    values = {"directories": ("sub",), "sealed": {"a.txt": 5, "sub/b": 6}}
    values.update(changes)
    return launcher.sealed_fixture(**values)


def production(**changes):
    values = {"fixture": fixture()}
    values.update(changes)
    return launcher.production(**values)


def experimental(variants, **changes):
    values = {"fixture": fixture(), "variants": variants,
              "justification": "negative control for a unit test"}
    values.update(changes)
    return experiments.build(**values)


class ProductionContractTests(unittest.TestCase):
    def test_production_boundary(self):
        boundary = production()
        self.assertEqual(boundary.profile, "production")
        self.assertEqual(boundary.spec.variants, ())
        self.assertIs(launcher.require_production(boundary), boundary)

    def test_info_fd_is_the_only_production_extension(self):
        self.assertEqual(production(info_fd=9).spec.info_fd, 9)
        with self.assertRaises(TypeError):
            launcher.production(fixture=fixture(), variants=(V.ShareNet(),))
        with self.assertRaises(TypeError):
            launcher.production(fixture=fixture(), extra_args=("--share-net",))

    def test_boundary_cannot_be_built_directly(self):
        spec = launcher.LaunchSpec(fixture())
        with self.assertRaises(TypeError):
            launcher.Boundary(spec)
        with self.assertRaises(PermissionError):
            launcher.Boundary(spec, _gate=object())

    def test_boundary_is_immutable(self):
        boundary = production()
        with self.assertRaises(AttributeError):
            boundary.profile = "production"
        with self.assertRaises(AttributeError):
            boundary.spec = None

    def test_fixture_is_required(self):
        for bad in (None, {"a": 5}, ("a", 5)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                launcher.production(fixture=bad)

    def test_fixture_paths_validated(self):
        for path in ("", "/abs", "../up", "a/../b", "a//b", "a\nb", "a\0b", "--x", ".", 7):
            with self.subTest(path=path), self.assertRaises(ValueError):
                fixture(sealed={path: 5})
        with self.assertRaises(ValueError):
            fixture(directories=("/abs",))

    def test_descriptors_validated(self):
        for fd in (-1, 0, 2, True, 3.0, "5", None):
            with self.subTest(fd=fd), self.assertRaises(ValueError):
                fixture(sealed={"a.txt": fd})
        with self.assertRaises(ValueError):
            fixture(sealed={"a.txt": 5, "b.txt": 5})
        with self.assertRaises(ValueError):
            production(info_fd=5)  # collides with a sealed descriptor
        for fd in (True, 1, "9"):
            with self.subTest(info_fd=fd), self.assertRaises(ValueError):
                production(info_fd=fd)

    def test_target_and_executables_closed(self):
        self.assertEqual(fixture(target="/immutable").target, "/immutable")
        for target in ("/tmp", "/usr", "/atlas/x", "atlas"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                fixture(target=target)
        self.assertEqual(fixture(executables=frozenset({"a.txt"})).executables, frozenset({"a.txt"}))
        with self.assertRaises(ValueError):
            fixture(executables=frozenset({"missing"}))
        with self.assertRaises(ValueError):
            fixture(executables=("a.txt",))

    def test_require_production_rejects_experimental(self):
        with self.assertRaises(PermissionError):
            launcher.require_production(experimental((V.ShareNet(),)))
        for other in (None, "production", launcher.LaunchSpec(fixture())):
            with self.subTest(other=other), self.assertRaises(PermissionError):
                launcher.require_production(other)


class ExperimentalContractTests(unittest.TestCase):
    def test_profile_names_every_variant(self):
        boundary = experimental((V.ShareNet(), V.NoSeccomp()))
        self.assertEqual(boundary.profile, "experimental:no_seccomp+share_net")
        self.assertEqual(boundary.justification, "negative control for a unit test")

    def test_requires_variants_and_justification(self):
        with self.assertRaises(ValueError):
            experimental(())
        for text in ("", "short", None, 7):
            with self.subTest(text=text), self.assertRaises(ValueError):
                experimental((V.ShareNet(),), justification=text)

    def test_unknown_or_duplicate_variants_rejected(self):
        for variants in (("--share-net",), (object(),), (V.ShareNet(), V.ShareNet()),
                         [V.ShareNet()]):
            with self.subTest(variants=variants), self.assertRaises(ValueError):
                experimental(variants)

    def test_one_fixture_source(self):
        ro = V.RoBindFixture("/tmp/des-fixture")
        anchored = V.AnchoredSource(11, "/atlas")
        self.assertEqual(experimental((ro,), fixture=None).spec.fixture, None)
        with self.assertRaises(ValueError):
            experimental((ro,))  # sealed fixture and a replacement
        with self.assertRaises(ValueError):
            experimental((ro, anchored), fixture=None)
        with self.assertRaises(ValueError):
            experimental((V.ShareNet(),), fixture=None)

    def test_minimal_root_incompatibilities(self):
        minimal = V.MinimalRoot(11)
        self.assertEqual(experimental((minimal, V.NoSeccomp()), fixture=None).spec.fixture, None)
        for other in (V.NoBootstrap(), V.Relay(1), V.HostBinds((V.HostBind("/srv", "/srv", False),)),
                      V.WritableMarker("/tmp/des-marker"), V.ShareNet()):
            with self.subTest(other=other), self.assertRaises(ValueError):
                experimental((minimal, other), fixture=None)

    def test_variant_parameters_validated(self):
        bad = (lambda: V.RoBindFixture("relative"), lambda: V.RoBindFixture("/a/../b"),
               lambda: V.RoBindFixture("/a\nb"), lambda: V.AnchoredSource(2, "/atlas"),
               lambda: V.AnchoredSource(11, "/usr"), lambda: V.MinimalRoot(True),
               lambda: V.BackendOverride("bwrap"), lambda: V.WritableMarker("/a/./b"),
               lambda: V.LeakedFds(()), lambda: V.LeakedFds((7, 7)), lambda: V.LeakedFds((1,)),
               lambda: V.Relay(0), lambda: V.Relay(3), lambda: V.Relay(True),
               lambda: V.HostBinds(()), lambda: V.HostBinds((("/a", "/b", False),)),
               lambda: V.HostBind("/a", "/", False), lambda: V.HostBind("/a", "/b", 1),
               lambda: V.HostBind("/a", "/atlas", False), lambda: V.MountPlanSource(object()))
        for make in bad:
            with self.subTest(make=make), self.assertRaises(ValueError):
                make()

    def test_descriptor_collisions_rejected(self):
        with self.assertRaises(ValueError):
            experimental((V.LeakedFds((5,)),))  # sealed descriptor
        with self.assertRaises(ValueError):
            experimental((V.LeakedFds((9,)),), info_fd=9)
        with self.assertRaises(ValueError):
            experimental((V.AnchoredSource(9, "/atlas"),), fixture=None, info_fd=9)

    def test_production_entry_refuses_experimental_specs(self):
        with self.assertRaises(TypeError):
            launcher.production(fixture=fixture(), variants=(V.NoSeccomp(),))
        spec = experimental((V.NoSeccomp(),)).spec
        with self.assertRaises(ValueError):
            launcher.production(fixture=spec)


class SeparationTests(unittest.TestCase):
    def imports(self, path):
        tree = ast.parse(path.read_text())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        return names

    def test_runner_cannot_reach_experimental_variants(self):
        runner = SCRIPTS / "claude_trials.py"
        self.assertNotIn("trial_bwrap_experiments", self.imports(runner))
        source = runner.read_text()
        # importlib is used legitimately for the policy renderers; the module
        # name check above and below covers loading experiments through it.
        for needle in ("trial_bwrap_experiments", "__import__", "bwrap"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, source)

    def test_production_module_does_not_import_experiments(self):
        self.assertNotIn("trial_bwrap_experiments", self.imports(SCRIPTS / "trial_bwrap_launcher.py"))

    def test_variants_are_a_closed_set(self):
        self.assertEqual({cls.__name__ for cls in launcher.VARIANTS}, {
            "ShareNet", "NoSeccomp", "NoBootstrap", "NoUsernsRestriction", "AsPid1",
            "HostBinds", "RoBindFixture", "AnchoredSource", "MountPlanSource", "MinimalRoot",
            "BackendOverride", "WritableMarker", "LeakedFds", "Relay"})


if __name__ == "__main__":
    unittest.main()
