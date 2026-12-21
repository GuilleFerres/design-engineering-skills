"""9b.1: launcher contract and policy (LAUNCHER.md section 9)."""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_bwrap_launcher as launcher
import trial_bwrap_experiments as experiments
import trial_bwrap_sealed_copy as sealed_copy
import trial_bwrap_seccomp as seccomp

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
        # Root inventory negative control (active_runtime): only adds a mount point.
        self.assertEqual(experimental((minimal, V.ExtraTmpfs("/extra")), fixture=None).spec.fixture, None)
        for other in (V.NoBootstrap(), V.Relay(1), V.HostBinds((V.HostBind("/srv", "/srv", "ro"),)),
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
               lambda: V.HostBind("/a", "/", "ro"), lambda: V.HostBind("/a", "/b", 1),
               lambda: V.HostBind("/a", "/b", "rbind"), lambda: V.ExtraTmpfs("/"),
               lambda: V.ExtraTmpfs("x"), lambda: V.SealedFileOverride("/abs", "/etc/hostname"),
               lambda: V.SealedFileOverride("a.txt", "rel"), lambda: V.MountPlanSource(object()))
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


@unittest.skipUnless(launcher.seccomp.supported(), "seccomp filter defined for x86_64 only")
class DerivationTests(unittest.TestCase):
    def setUp(self):
        self.base = tuple(launcher.startup.probe_command()[:-3])
        self.filter = ("--seccomp", str(launcher.seccomp.filter_fd()))
        self.mounts = tuple(launcher.sealed_copy.mount_args(["sub"], {"a.txt": 5, "sub/b": 6}))

    def delta(self, *variants, **changes):
        changed = experimental(variants, **changes).args
        reference = production().args
        self.assertEqual(changed[:len(reference)], reference)
        return changed[len(reference):]

    def test_production_equals_the_previous_boundary(self):
        # Pin: the old build_boundary produced exactly this argv.
        self.assertEqual(production().args, self.base + ("--cap-drop", "ALL") + self.mounts + self.filter)
        self.assertEqual(production(info_fd=9).args[-2:], ("--info-fd", "9"))

    def test_each_appended_variant_adds_exactly_its_arguments(self):
        self.assertEqual(self.delta(V.ShareNet()), ("--share-net",))
        self.assertEqual(self.delta(V.AsPid1()), ("--as-pid-1",))
        self.assertEqual(self.delta(V.ExtraTmpfs("/extra")), ("--tmpfs", "/extra"))
        self.assertEqual(self.delta(V.WritableMarker("/tmp/m")), ("--bind", "/tmp/m", "/marker"))
        self.assertEqual(self.delta(V.HostBinds((V.HostBind("/etc", "/tmp/leak", "ro"),
                                                 V.HostBind("/usr", "/usr", "rw"),
                                                 V.HostBind("/dev/zero", "/dev/null", "dev")))),
                         ("--ro-bind", "/etc", "/tmp/leak", "--bind", "/usr", "/usr",
                          "--dev-bind", "/dev/zero", "/dev/null"))
        self.assertEqual(self.delta(V.LeakedFds((20,))), ())

    def test_removing_variants(self):
        reference = production().args
        self.assertEqual(experimental((V.NoSeccomp(),)).args, reference[:-2])
        self.assertEqual(experimental((V.NoUsernsRestriction(),)).args,
                         tuple(a for a in reference if a not in ("--unshare-user", "--disable-userns")))
        self.assertEqual(experimental((V.BackendOverride("/tmp/x/bwrap"),)).args,
                         ("/tmp/x/bwrap",) + reference[1:])

    def test_fixture_replacements(self):
        ro = experimental((V.RoBindFixture("/tmp/f"),), fixture=None).args
        self.assertEqual(ro, self.base + ("--cap-drop", "ALL", "--ro-bind", "/tmp/f", "/atlas") + self.filter)
        anchored = experimental((V.AnchoredSource(11, "/atlas"),), fixture=None).args
        self.assertIn("/proc/self/fd/11", anchored)
        override = experimental((V.SealedFileOverride("a.txt", "/etc/hostname"),)).args
        mounts = list(self.mounts)
        at = mounts.index("/atlas/a.txt")
        self.assertEqual(mounts[at-4:at], ["--perms", "0400", "--ro-bind-data", "5"])
        expected = mounts[:at-4] + ["--ro-bind", "/etc/hostname", "/atlas/a.txt"] + mounts[at+1:]
        self.assertEqual(override, self.base + ("--cap-drop", "ALL") + tuple(expected) + self.filter)

    def test_minimal_root(self):
        boundary = experimental((V.MinimalRoot(11),), fixture=None)
        for absent in ("/usr", "/lib", "/lib64", "--proc", "--dev", "--tmpfs", "/atlas"):
            self.assertNotIn(absent, boundary.args)
        self.assertEqual(boundary.args[-2:], self.filter)
        self.assertEqual(boundary.runtime("/runtime/bin/probe")[-2:], ["--", "/runtime/bin/probe"])
        for path in ("/usr/bin/python3", "/runtime/../usr/bin/sh", "runtime/x"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                boundary.runtime(path)
        with self.assertRaises(ValueError):
            boundary.python("print(1)")
        with self.assertRaises(ValueError):
            production().runtime("/runtime/bin/probe")
        control = experimental((V.MinimalRoot(11), V.ExtraTmpfs("/extra")), fixture=None)
        self.assertEqual(control.args, boundary.args + ("--tmpfs", "/extra"))

    def test_python_payload_goes_through_the_bootstrap(self):
        argv = production().python("print(1)", "a")
        tail = ["--", "/usr/bin/python3", "-I", "-B", "-c", launcher.anchored.BOOTSTRAP, "print(1)", "a"]
        self.assertEqual(argv[-len(tail):], tail)
        control = experimental((V.NoBootstrap(),)).python("print(1)", "a")
        self.assertNotIn(launcher.anchored.BOOTSTRAP, control)
        with self.assertRaises(ValueError):
            production().python("print(1)", 3)

    def test_relay_runs_after_the_bootstrap(self):
        # D6: intermediate relays start with descriptors above 2 closed.
        python = ["--", "/usr/bin/python3", "-I", "-B", "-c"]
        relayed = experimental((V.Relay(2),)).python("print(1)", "a")
        tail = python + [launcher.anchored.BOOTSTRAP, launcher.RELAY, "2", "print(1)", "a"]
        self.assertEqual(relayed[-len(tail):], tail)
        self.assertEqual(relayed[:-len(tail)], list(production().args))
        bare = experimental((V.Relay(1), V.NoBootstrap())).python("print(1)")
        self.assertEqual(bare[-len(python)-3:], python + [launcher.RELAY, "1", "print(1)"])

    @patch.object(launcher, "_check_sealed", lambda fixture: None)  # fake fds; sealing tested apart
    def test_pass_fds(self):
        fds = production(info_fd=9).pass_fds()
        self.assertEqual(fds[:3], (5, 6, 9))
        self.assertEqual(fds[3], launcher.seccomp.filter_fd())
        self.assertEqual(experimental((V.NoSeccomp(), V.LeakedFds((20, 21)))).pass_fds(), (5, 6, 20, 21))

    def test_digest(self):
        self.assertEqual(production().digest(), production().digest())
        digests = {production().digest(), production(info_fd=9).digest(),
                   experimental((V.ShareNet(),)).digest(), experimental((V.NoSeccomp(),)).digest(),
                   experimental((V.LeakedFds((20,)),)).digest()}
        self.assertEqual(len(digests), 5)  # profile is covered even with identical argv
        original = launcher.seccomp.program
        try:
            launcher.seccomp.program = lambda: b"\0" * 8
            changed = production().digest()
        finally:
            launcher.seccomp.program = original
        self.assertNotEqual(changed, production().digest())


@unittest.skipUnless(launcher.seccomp.supported()
                     and launcher.startup.startup_probe()["startup"] == "observed_success",
                     "Bubblewrap startup and x86_64 seccomp required")
class ProductionStartTests(unittest.TestCase):
    """D3: startup stays outside the contract; this checks a production launch starts."""

    def test_production_boundary_starts_a_trivial_payload(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                launcher.synthetic_fixture(Path(directory) / "atlas", {"f.txt": b"start"}) as sealed:
            boundary = launcher.production(fixture=sealed)
            code = "import os; print(open('/atlas/f.txt').read(), sorted(os.listdir('/proc/self/fd')))"
            result = subprocess.run(boundary.python(code), cwd="/", env={"LANG": "C"},
                                    stdin=subprocess.DEVNULL, capture_output=True,
                                    pass_fds=boundary.pass_fds(), close_fds=True, timeout=10, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        # The bootstrap left only the standard descriptors (plus listdir's own).
        self.assertEqual(result.stdout, b"start ['0', '1', '2', '3']\n")
        self.assertEqual(boundary.profile, "production")


@unittest.skipUnless(launcher.seccomp.supported(), "seccomp filter defined for x86_64 only")
class RecordingTests(unittest.TestCase):
    """9b.7: reports record the profile and digest of every launch they made."""

    def test_records_a_real_production_launch(self):
        if launcher.startup.startup_probe()["startup"] != "observed_success":
            self.skipTest("Bubblewrap startup required")
        with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                launcher.synthetic_fixture(Path(directory) / "atlas", {"f.txt": b"rec"}) as sealed:
            boundary = launcher.production(fixture=sealed)
            argv, digest = boundary.python("print(1)"), boundary.digest()
            with launcher.recording() as launches:
                result = subprocess.run(boundary.python("print(1)"), cwd="/", env={"LANG": "C"},
                                        stdin=subprocess.DEVNULL, capture_output=True,
                                        pass_fds=boundary.pass_fds(), close_fds=True, timeout=10, check=False)
            self.assertEqual((result.returncode, result.stdout), (0, b"1\n"))
            self.assertEqual(launches, [{"profile": "production", "digest": digest}])
            # Recording never changes what is launched.
            self.assertEqual((boundary.python("print(1)"), boundary.digest()), (argv, digest))

    def test_inert_outside_the_context(self):
        boundary = production()
        with launcher.recording() as launches:
            pass
        boundary.python("pass")
        self.assertEqual(launches, [])
        self.assertEqual(launcher._RECORDERS, [])

    def test_dedupes_in_first_seen_order_and_nests(self):
        first, second = production(), experimental((V.NoSeccomp(),))
        with launcher.recording() as outer:
            first.python("pass")
            with launcher.recording() as inner:
                second.python("pass")
                first.python("pass")
            second.python("pass")
        self.assertEqual([e["profile"] for e in outer], ["production", "experimental:no_seccomp"])
        self.assertEqual([e["profile"] for e in inner], ["experimental:no_seccomp", "production"])
        self.assertEqual(outer[0]["digest"], first.digest())

    @patch.object(launcher, "_check_sealed", lambda fixture: None)  # fake fds; sealing tested apart
    def test_records_the_boundary_that_built_the_argv(self):
        # descendants passes the original descriptors with a Relay argv.
        original = production()
        relayed = experimental((V.Relay(1),))
        with launcher.recording() as launches:
            relayed.python("pass")
            original.pass_fds()
        self.assertEqual(launches, [{"profile": "experimental:relay", "digest": relayed.digest()}])

    def test_mutating_the_record_does_not_reach_other_recorders(self):
        with launcher.recording() as outer, launcher.recording() as inner:
            production().python("pass")
            inner[0]["profile"] = "tampered"
        self.assertEqual(outer[0]["profile"], "production")

    def test_adopt_validates_child_entries(self):
        digest = production().digest()
        good = [{"profile": "experimental:as_pid_1", "digest": digest}]
        with launcher.recording() as launches:
            launcher.adopt(good)
            launcher.adopt(good)
        self.assertEqual(launches, good)
        for bad in (None, {}, [{"profile": "production"}],
                    [{"profile": "experimental:unknown", "digest": digest}],
                    [{"profile": "production", "digest": "x" * 64}],
                    [{"profile": "production", "digest": digest, "argv": ["--share-net"]}]):
            with self.subTest(bad=bad), launcher.recording() as launches:
                with self.assertRaises(ValueError):
                    launcher.adopt(bad)
                self.assertEqual(launches, [])

    def test_report_key(self):
        @launcher.reports_launches
        def probe():
            production().python("pass")
            return {"schema_version": 1}
        report = probe()
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual([e["profile"] for e in report["launches"]], ["production"])
        self.assertNotIn("launches_unavailable", report)

        @launcher.reports_launches
        def lost():
            production().python("pass")
            launcher.unavailable("child_report_missing")
            return {"schema_version": 1}
        report = lost()
        self.assertIsNone(report["launches"])
        self.assertEqual(report["launches_unavailable"], "child_report_missing")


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
        for needle in ("trial_bwrap_experiments", "__import__"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, source)

    def test_runner_reaches_only_the_authorized_boundary_entries(self):
        # D3 (B01.5, 2026-12-18): the runner may import the production launcher and the
        # sealed delivery, and call only their authorized entries.
        runner = SCRIPTS / "claude_trials.py"
        self.assertEqual({name for name in self.imports(runner) if "bwrap" in name},
                         {"trial_bwrap_agent_delivery", "trial_bwrap_launcher"})
        tree = ast.parse(runner.read_text())
        # reference_profile_digests builds placeholders only (D6.1): it never launches or reads an agent.
        allowed = {"launcher": {"agent", "run_preflight", "synthetic_fixture", "reference_profile_digests"},
                   "agent_delivery": {"delivered", "DeliveryError"}}
        used = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                    and node.value.id in allowed:
                used.setdefault(node.value.id, set()).add(node.attr)
        self.assertEqual(set(used), set(allowed))
        for module, attrs in used.items():
            self.assertLessEqual(attrs, allowed[module], module)

    def test_runner_has_no_alternative_execution_path(self):
        # D3: a closed whitelist, so a new import or alias cannot slip in unnoticed.
        runner = SCRIPTS / "claude_trials.py"
        tree = ast.parse(runner.read_text())
        self.assertEqual(self.imports(runner), {
            "argparse", "io", "json", "os", "re", "shutil", "stat", "subprocess", "sys", "tarfile", "tempfile",
            "time", "uuid", "pathlib", "acceptance", "skills", "trial_bwrap_agent_delivery",
            "trial_bwrap_launcher", "trial_capabilities", "trial_resources", "trial_storage", "importlib.util"})
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:  # no aliasing of the process-starting modules
                    if alias.name in ("os", "subprocess", "shutil", "trial_resources"):
                        self.assertIsNone(alias.asname, alias.name)
            if isinstance(node, ast.ImportFrom) and node.module in ("os", "posix", "subprocess", "shutil", "trial_resources"):
                self.fail("from-import of a process-starting module: " + node.module)
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"posix", "eval", "exec", "compile", "getattr", "setattr", "globals", "vars"}, node.id)
        enclosing = {}
        for function in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            for node in ast.walk(function):
                enclosing.setdefault(id(node), function.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                base = node.func.value.id if isinstance(node.func.value, ast.Name) else None
                call = f"{base}.{node.func.attr}"
                if base == "os":
                    self.assertFalse(node.func.attr.startswith(("exec", "spawn", "popen", "system", "posix_spawn", "fork")), call)
                if base == "subprocess":
                    # Only the git helper may start a process; the agent never goes through it.
                    self.assertEqual(enclosing.get(id(node)), "git", call)
                if base == "trial_resources":
                    self.assertIn(node.func.attr, {"sigterm_as_interrupt", "native_verified", "turn_status"}, call)

    def test_the_static_check_catches_known_bypasses(self):
        # Negative controls for the check above: each mutant must be seen.
        for mutant in ("import subprocess as sp\nsp.run(['x'])", "from os import execv", "import posix\nposix.system('x')",
                       "import trial_resources\ntrial_resources.run_group", "getattr(os, 'system')('x')"):
            with self.subTest(mutant=mutant):
                tree = ast.parse(mutant)
                hit = False
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import) and any(a.asname for a in node.names):
                        hit = True
                    if isinstance(node, ast.ImportFrom) and node.module in ("os", "posix", "subprocess", "shutil", "trial_resources"):
                        hit = True
                    if isinstance(node, ast.Name) and node.id in {"posix", "getattr"}:
                        hit = True
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                            and node.value.id == "trial_resources" \
                            and node.attr not in {"sigterm_as_interrupt", "native_verified", "turn_status"}:
                        hit = True
                self.assertTrue(hit)

    def test_importing_the_runner_loads_no_experimental_module(self):
        # 9b.6 verifier F4: transitive, not only direct imports. After B01.5 the runner
        # loads the production launcher and its helpers, never the experiments.
        code = ("import sys; sys.path.insert(0, %r); import claude_trials; "
                "print(sorted(m for m in sys.modules if 'bwrap' in m or 'launcher' in m))") % str(SCRIPTS)
        out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                             check=True, cwd=str(SCRIPTS.parent)).stdout
        loaded = set(ast.literal_eval(out.strip()))
        self.assertNotIn("trial_bwrap_experiments", loaded)
        self.assertLessEqual(loaded, {"trial_bwrap_agent_delivery", "trial_bwrap_launcher", "trial_bwrap_anchor",
                                      "trial_bwrap_anchor_mount", "trial_bwrap_probe", "trial_bwrap_sealed_copy",
                                      "trial_bwrap_seccomp", "trial_bwrap_mounts"})

    def test_production_module_does_not_import_experiments(self):
        self.assertNotIn("trial_bwrap_experiments", self.imports(SCRIPTS / "trial_bwrap_launcher.py"))

    def test_variants_are_a_closed_set(self):
        self.assertEqual({cls.__name__ for cls in launcher.VARIANTS}, {
            "ShareNet", "NoSeccomp", "NoBootstrap", "NoUsernsRestriction", "AsPid1",
            "HostBinds", "ExtraTmpfs", "SealedFileOverride", "RoBindFixture", "AnchoredSource", "MountPlanSource", "MinimalRoot",
            "BackendOverride", "WritableMarker", "LeakedFds", "Relay", "NoRemountRo"})


class SingleLauncherTests(unittest.TestCase):
    """9b.6: no script outside the launcher spells Bubblewrap options."""
    ALLOWED = {"trial_bwrap_launcher.py",   # the single launcher
               "trial_bwrap_probe.py"}      # startup check, outside the contract (D3)
    # Only this function of sealed_copy may spell options: the launcher consumes it.
    ALLOWED_FUNCTIONS = {"trial_bwrap_sealed_copy.py": {"mount_args"}}
    OPTION = (r'(["\'])--(unshare-[a-z]+|share-net|disable-userns|die-with-parent|new-session|'
              r'(ro-|dev-)?bind(-try)?|bind-data|ro-bind-data|file|tmpfs|dir|proc|dev|mqueue|symlink|'
              r'remount-ro|chmod|perms|size|seccomp|add-seccomp-fd|cap-(drop|add)|info-fd|json-status-fd|'
              r'block-fd|userns-block-fd|userns2?|pidns|as-pid-1|clearenv|setenv|unsetenv|chdir|'
              r'hostname|uid|gid|lock-file|sync-fd|exec-label|file-label|argv0|level-prefix)\1')

    def scrub(self, path):
        import ast
        source = path.read_text(encoding="utf-8")
        allowed = self.ALLOWED_FUNCTIONS.get(path.name, set())
        lines = source.splitlines()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef) and node.name in allowed:
                for i in range(node.lineno - 1, node.end_lineno):
                    lines[i] = ""
        return "\n".join(lines)

    def offenders(self, scripts):
        import re
        option = re.compile(self.OPTION)
        return sorted(p.name for p in scripts.glob("*.py")
                      if p.name not in self.ALLOWED and option.search(self.scrub(p)))

    def test_only_the_launcher_builds_bubblewrap_options(self):
        self.assertEqual(self.offenders(SCRIPTS), [])

    def test_scan_catches_single_quotes_and_rare_options(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, text in (("a.py", "X = ['--share-net']"), ("b.py", 'X = ["--setenv", "A", "B"]'),
                               ("trial_bwrap_sealed_copy.py", 'def other():\n    return ["--bind"]\n')):
                (Path(directory) / name).write_text(text)
            (Path(directory) / "ok.py").write_text('def mount_args():\n    pass\nX = "--help"\n')
            self.assertEqual(self.offenders(Path(directory)), ["a.py", "b.py", "trial_bwrap_sealed_copy.py"])


@unittest.skipUnless(seccomp.supported(), "seccomp filter unsupported here")
class FixtureIntegrityTests(unittest.TestCase):
    """9b.6 verifier F1/F2: production refuses fixtures it cannot trust."""

    def test_patched_mount_args_without_remount_ro_is_refused(self):
        original = sealed_copy.mount_args
        with patch.object(sealed_copy, "mount_args", side_effect=lambda *a, **k: original(*a, **k)[:-2]):
            with self.assertRaises(ValueError):
                launcher.production(fixture=launcher.sealed_fixture([], {"f": 5})).args

    def test_no_remount_ro_is_a_typed_experimental_variant(self):
        fixture = launcher.sealed_fixture([], {"f": 5})
        control = experiments.build(fixture=fixture, variants=(experiments.NoRemountRo(),),
                                    justification="detector control for modification_denied")
        production = launcher.production(fixture=fixture)
        self.assertEqual(control.profile, "experimental:no_remount_ro")
        cut = production.args.index("--remount-ro")
        self.assertEqual(control.args, production.args[:cut] + production.args[cut+2:])
        with self.assertRaises(ValueError):
            experiments.build(fixture=None, variants=(experiments.NoRemountRo(),
                              experiments.RoBindFixture("/usr")), justification="not a sealed fixture")

    def test_unsealed_descriptor_is_refused_at_launch(self):
        with tempfile.TemporaryFile() as plain:
            boundary = launcher.production(fixture=launcher.sealed_fixture([], {"f": plain.fileno()}))
            with self.assertRaises(ValueError):
                boundary.pass_fds()


if __name__ == "__main__":
    unittest.main()
