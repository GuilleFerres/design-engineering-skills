"""B01.5.5 T7 (D6 condition 1): the profile digest identifies HOW the agent is confined.

It must not move with the executable, the fixture file names or the descriptor numbers, and it must
move with every change that matters for security. Canonicalization is code that could hide a real
change, so each security-relevant alteration is a mutant that has to change the digest."""
import hashlib
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import trial_bwrap_launcher as launcher
import trial_bwrap_seccomp as seccomp

README = {"README.txt": b"synthetic fixture\n"}


def build(files, content, preflight="help", limits=None):
    """(args, boundary) for a synthetic delivery; the real binary is never involved."""
    scratch = tempfile.TemporaryDirectory(prefix="des-pd-")
    stack = []
    fixture = launcher.synthetic_fixture(Path(scratch.name) / "fx", files)
    stack.append(fixture)
    sealed = fixture.__enter__()
    exe_cm = launcher._synthetic_executable(content)
    stack.append(exe_cm)
    exe = exe_cm.__enter__()
    boundary = launcher.agent(fixture=sealed, executable=exe, preflight=preflight, limits=limits)
    return boundary, lambda: [cm.__exit__(None, None, None) for cm in reversed(stack)] + [scratch.cleanup()]


class ProfileDigestTests(unittest.TestCase):
    def boundary(self, files=README, content=b"x" * 5000, **kwargs):
        boundary, close = build(files, content, **kwargs)
        self.addCleanup(close)
        return boundary

    def digest(self, **kwargs):
        return self.boundary(**kwargs).profile_digest()

    def test_it_does_not_depend_on_descriptors_executable_or_fixture_names(self):
        base = self.digest()
        self.assertRegex(base, "^[0-9a-f]{64}$")
        self.assertEqual(base, self.digest(content=b"y" * 90000))  # other executable, other size
        self.assertEqual(base, self.digest(files={"MODE": b"hang", "README.txt": b"other\n"}))
        self.assertEqual(base, self.digest(files={"a.txt": b"1", "b.txt": b"2", "c.txt": b"3"}))
        first, second = self.boundary(), self.boundary()
        self.assertNotEqual(first.digest(), second.digest())  # the per-launch digest still moves with fds
        self.assertEqual(first.profile_digest(), second.profile_digest())

    def test_the_two_closed_preflights_have_different_profiles(self):
        self.assertNotEqual(self.digest(preflight="help"), self.digest(preflight="version"))

    def test_it_matches_the_reference_profiles_the_gate_and_the_runner_use(self):
        reference = launcher.reference_profile_digests()
        self.assertEqual(set(reference), {"help", "version"})
        for name in ("help", "version"):
            with self.subTest(name):
                self.assertEqual(reference[name], self.digest(preflight=name))

    def test_the_executable_digest_the_profile_digest_and_the_launch_digest_are_different_things(self):
        boundary = self.boundary(content=b"z" * 4096)
        executable = hashlib.sha256(b"z" * 4096).hexdigest()
        self.assertEqual(boundary.spec.executable.sha256, executable)
        self.assertEqual(len({executable, boundary.profile_digest(), boundary.digest()}), 3)

    def test_limits_that_define_the_confinement_change_it(self):
        base = self.digest()
        for name, value in (("memory_bytes", 1024**3), ("output_bytes", 1024), ("home_bytes", 1024**2),
                            ("processes", 8), ("cpu_percent", 50)):
            with self.subTest(name):
                self.assertNotEqual(base, self.digest(limits=launcher.AgentLimits(**{name: value})))

    def test_the_scope_mechanism_and_its_guard_are_part_of_the_profile(self):
        base = self.digest()
        with mock.patch.object(launcher, "SCOPE_GUARD", launcher.SCOPE_GUARD + "\n# weakened"):
            self.assertNotEqual(base, self.digest())
        with mock.patch.object(launcher, "scope_properties", lambda limits: ["TasksMax=1000000"]):
            self.assertNotEqual(base, self.digest())
        with mock.patch.object(launcher, "scope_files", lambda limits: {"pids.max": "max"}):
            self.assertNotEqual(base, self.digest())

    def test_the_timeout_is_enforced_by_the_runner_and_is_outside_the_profile(self):
        self.assertEqual(self.digest(), self.digest(limits=launcher.AgentLimits(timeout_s=2)))


class CanonicalizationMutantTests(unittest.TestCase):
    """Every alteration a reviewer would call a weaker boundary must change the digest."""

    @classmethod
    def setUpClass(cls):
        boundary, close = build(README, b"x" * 5000)
        cls.addClassCleanup(close)
        cls.boundary = boundary
        cls.args = list(boundary.args)

    def digest(self, args, **override):
        parts = dict(profile=self.boundary.profile, argv=self.boundary.argv, env=self.boundary.env,
                     limits=self.boundary.limits)
        parts.update(override)
        return launcher.profile_digest_from(args, **parts)

    def index(self, *tokens):
        for at in range(len(self.args) - len(tokens) + 1):
            if self.args[at:at + len(tokens)] == list(tokens):
                return at
        self.fail(f"{tokens} not in the derived arguments")

    def test_the_unmodified_arguments_reproduce_the_boundary_digest(self):
        self.assertEqual(self.digest(self.args), self.boundary.profile_digest())

    def test_argument_mutants(self):
        base = self.digest(self.args)
        args = self.args
        drop = lambda *t: args[:self.index(*t)] + args[self.index(*t) + len(t):]
        mutants = {
            "share-net": args + ["--share-net"],
            "no unshare-all": drop("--unshare-all"),
            "no disable-userns": drop("--disable-userns"),
            "no cap-drop": drop("--cap-drop", "ALL"),
            "no die-with-parent": drop("--die-with-parent"),
            "bind of a host directory over HOME": args + ["--bind", "/dev/shm", "/home/agent"],
            "read-only bind of /etc": args + ["--ro-bind", "/etc", "/etc"],
            "dev bind": args + ["--dev-bind", "/dev", "/dev"],
            "agent mount left writable": drop("--remount-ro", "/agent"),
            "fixture mount left writable": drop("--remount-ro", "/atlas"),
            "agent copy mode": args[:self.index("--perms", "0500", "--file") + 1] + ["0777"]
                               + args[self.index("--perms", "0500", "--file") + 2:],
            "fixture file mode": args[:self.index("--perms", "0400", "--ro-bind-data") + 1] + ["0777"]
                                 + args[self.index("--perms", "0400", "--ro-bind-data") + 2:],
            "HOME size": args[:self.index("--tmpfs", "/home/agent") - 1] + ["999999999"]
                         + args[self.index("--tmpfs", "/home/agent"):],
            "other working directory": [("/" if args[i - 1] == "--chdir" else a) for i, a in enumerate(args)],
            "no seccomp": drop("--seccomp", args[self.index("--seccomp") + 1]),
            "extra tmpfs": args + ["--tmpfs", "/mnt"],
            "dir mode": args[:self.index("--perms", "0700", "--dir") + 1] + ["0777"]
                        + args[self.index("--perms", "0700", "--dir") + 2:],
        }
        for label, mutant in mutants.items():
            with self.subTest(label):
                self.assertNotEqual(mutant, args, "the mutant must really differ")
                self.assertNotEqual(base, self.digest(mutant))

    def test_alterations_outside_the_arguments_are_also_mutants(self):
        base = self.digest(self.args)
        env = tuple(self.boundary.env) + (("LD_PRELOAD", "/x"),)
        for label, change in {
                "environment": dict(env=env),
                "closed argv": dict(argv=("--help", "--model")),
                "profile name": dict(profile="agent:task"),
                "memory limit": dict(limits=launcher.AgentLimits(memory_bytes=1024**3))}.items():
            with self.subTest(label):
                self.assertNotEqual(base, self.digest(self.args, **change))

    def test_seccomp_and_bootstrap_are_part_of_the_profile(self):
        base = self.digest(self.args)
        original = seccomp.digest
        seccomp.digest = lambda: "0" * 64
        self.addCleanup(setattr, seccomp, "digest", original)
        self.assertNotEqual(base, self.digest(self.args))
        seccomp.digest = original
        bootstrap = launcher.AGENT_BOOTSTRAP
        launcher.AGENT_BOOTSTRAP = bootstrap.replace("os._exit(97)", "pass")
        self.addCleanup(setattr, launcher, "AGENT_BOOTSTRAP", bootstrap)
        self.assertNotEqual(base, self.digest(self.args))

    def test_only_descriptor_numbers_and_sizes_and_fixture_names_are_normalized_away(self):
        args = list(self.args)
        renumbered = [(str(int(a) + 40) if i and args[i - 1] in ("--seccomp",) else a) for i, a in enumerate(args)]
        at = self.index("--file")
        renumbered[at + 1] = str(int(args[at + 1]) + 41)
        at = self.index("--ro-bind-data")
        renumbered[at + 1] = str(int(args[at + 1]) + 42)
        renamed = [a.replace("/atlas/README.txt", "/atlas/other-name.md") for a in renumbered]
        self.assertNotEqual(renamed, args)
        self.assertEqual(self.digest(args), self.digest(renamed))
        size_at = self.index("--tmpfs", "/agent") - 1
        resized = list(args)
        resized[size_at] = str(int(args[size_at]) * 3)
        self.assertEqual(self.digest(args), self.digest(resized))

    def test_negative_control_an_over_normalizing_canonicalizer_would_hide_these_mutants(self):
        """If the canonicalization dropped the modes, a weaker mount mode would go unnoticed;
        this proves the mutant tests above can fail, i.e. that they are not vacuous."""
        original = launcher.canonical_agent_args
        launcher.canonical_agent_args = lambda args: [a for a in original(args) if not a.startswith("0")]
        self.addCleanup(setattr, launcher, "canonical_agent_args", original)
        at = self.index("--perms", "0500", "--file")
        loosened = self.args[:at + 1] + ["0777"] + self.args[at + 2:]
        self.assertEqual(self.digest(self.args), self.digest(loosened))
        launcher.canonical_agent_args = original
        self.assertNotEqual(self.digest(self.args), self.digest(loosened))

    def test_malformed_or_unrecognized_descriptors_fail_closed(self):
        def canon(args):
            launcher.canonical_agent_args(args)
        bad = {
            "file without operands": ["--file"],
            "file with a non numeric descriptor": ["--file", "x", "/agent/claude"],
            "file to an unknown destination": ["--file", "5", "/etc/passwd"],
            "ro-bind-data to an unknown destination": ["--ro-bind-data", "5", "/tmp/x"],
            "seccomp without a descriptor": ["--seccomp"],
            "seccomp with a non numeric descriptor": ["--seccomp", "../x"],
            "info-fd without a descriptor": ["--info-fd"],
            "descriptor path in a bind": ["--ro-bind", "/proc/self/fd/9", "/atlas"],
            "descriptor path anywhere": ["--tmpfs", "/proc/self/fd/9"],
            "writable data option": ["--bind-data", "5", "/atlas/x"],
            "sync descriptor": ["--sync-fd", "4"],
            "namespace descriptor": ["--userns", "3"],
        }
        for label, args in bad.items():
            with self.subTest(label), self.assertRaises(ValueError):
                canon(args)


    def test_the_host_side_launch_environment_and_command_shape_move_the_digest(self):
        base = self.digest(self.args)
        with mock.patch.dict(launcher.BWRAP_ENV, {"EXTRA": "1"}):
            self.assertNotEqual(self.digest(self.args), base, "the environment bwrap is launched with")
        for name, value in (("SCOPE_MECHANISM", "something else"), ("SCOPE_FLAGS", ("--user", "--scope")),
                            ("GUARD_PYTHON_FLAGS", ())):
            with self.subTest(name), mock.patch.object(launcher, name, value):
                self.assertNotEqual(self.digest(self.args), base)

    def test_the_launch_flags_are_pinned_literally(self):
        # --collect removes a failed scope by itself; --user keeps it in the user manager; --scope keeps the runner out.
        self.assertEqual(launcher.SCOPE_FLAGS, ("--user", "--scope", "--quiet", "--collect"))
        self.assertEqual(launcher.GUARD_PYTHON_FLAGS, ("-I",))

    def test_the_command_is_built_from_the_flags_the_digest_records(self):
        command = launcher.scope_command(["bwrap"], launcher.AgentLimits(), "unit")
        self.assertEqual(command[1:1 + len(launcher.SCOPE_FLAGS)], list(launcher.SCOPE_FLAGS))
        guard = command.index(sys.executable)
        self.assertEqual(command[guard + 1:guard + 1 + len(launcher.GUARD_PYTHON_FLAGS)], list(launcher.GUARD_PYTHON_FLAGS))
        self.assertIn("-I", launcher.GUARD_PYTHON_FLAGS)


if __name__ == "__main__":
    unittest.main()
