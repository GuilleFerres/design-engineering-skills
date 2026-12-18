"""B01.5.1: agent() contract (RUNNER-BOUNDARY.md 4, 5.1, 5.3, 8).

Only the specification is validated: no argv is derived and nothing is
launched. Executable delivery (sealed memfd, manifest) is B01.5.2.
"""
import ast
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_bwrap_launcher as launcher
import trial_bwrap_experiments as experiments

SHA = "a" * 64


def fixture(**changes):
    values = {"directories": (), "sealed": {"a.txt": 5}}
    values.update(changes)
    return launcher.sealed_fixture(**values)


def executable(**changes):
    values = {"fd": 7, "sha256": SHA, "size": 305 * 1024 * 1024, "version": "2.1.352"}
    values.update(changes)
    return launcher._mint_executable(**values)


def agent(**changes):
    values = {"fixture": fixture(), "executable": executable(), "preflight": "version"}
    values.update(changes)
    return launcher.agent(**values)


class AgentContractTests(unittest.TestCase):
    def test_agent_boundary(self):
        boundary = agent()
        self.assertEqual(boundary.profile, "agent:preflight")
        self.assertIs(launcher.require_agent(boundary), boundary)
        self.assertEqual(boundary.argv, ("--version",))
        self.assertEqual(agent(preflight="help").argv, ("--help",))

    def test_only_the_closed_preflight_argv_exists(self):
        self.assertEqual(launcher.AGENT_PREFLIGHT, {"help": ("--help",), "version": ("--version",)})
        for mode in ("run", "task", "", "--help", "HELP", None, ("--help",), ["--help"]):
            with self.assertRaises(ValueError, msg=repr(mode)):
                agent(preflight=mode)

    def test_free_argv_and_extensions_are_refused(self):
        for extra in ({"argv": ("--help",)}, {"args": ["-p", "hi"]}, {"env": {"A": "b"}},
                      {"variants": ()}, {"extra_args": ("--share-net",)}, {"network": True},
                      {"home": "/home/x"}, {"cwd": "/"}):
            with self.assertRaises(TypeError, msg=str(extra)):
                launcher.agent(fixture=fixture(), executable=executable(),
                               preflight="help", **extra)

    def test_environment_is_a_fixed_positive_list(self):
        env = dict(agent().env)
        self.assertEqual(set(env), {"HOME", "CLAUDE_CONFIG_DIR", "PATH", "LANG", "TMPDIR"})
        self.assertEqual(env["HOME"], launcher.AGENT_HOME)
        self.assertTrue(env["CLAUDE_CONFIG_DIR"].startswith(launcher.AGENT_HOME + "/"))
        self.assertEqual(agent().env, agent(preflight="help").env)
        self.assertNotIn("ANTHROPIC_API_KEY", env)

    def test_fixture_must_be_sealed_and_target_atlas(self):
        for bad in (None, "x", {"a": 5}):
            with self.assertRaises(ValueError):
                agent(fixture=bad)
        with self.assertRaises(ValueError):
            agent(fixture=fixture(target="/immutable"))

    def test_executable_fields_are_validated(self):
        bad = ({"fd": 2}, {"fd": "7"}, {"fd": True}, {"sha256": "A" * 64}, {"sha256": "a" * 63},
               {"sha256": "g" * 64}, {"size": 0}, {"size": -1}, {"size": True},
               {"size": launcher.MAX_AGENT_BYTES + 1}, {"version": ""}, {"version": "latest"},
               {"version": "2.1"}, {"version": "2.1.352\n"}, {"version": "../2.1.352"})
        for changes in bad:
            with self.assertRaises(ValueError, msg=str(changes)):
                executable(**changes)
        self.assertEqual(executable(size=launcher.MAX_AGENT_BYTES).size, launcher.MAX_AGENT_BYTES)
        self.assertEqual(launcher.MAX_AGENT_BYTES, 512 * 1024 * 1024)
        with self.assertRaises(ValueError):
            agent(executable="claude")
        with self.assertRaises(ValueError):
            agent(executable=None)

    def test_executables_only_come_from_delivery(self):
        with self.assertRaises(PermissionError):
            launcher.AgentExecutable(7, SHA, 10, "2.1.352")
        with self.assertRaises(PermissionError):
            launcher.AgentExecutable(7, SHA, 10, "2.1.352", _token=object())
        exe = executable()
        launcher._retire_executable(exe)
        with self.assertRaises(ValueError):
            agent(executable=exe)  # no longer delivered: its descriptor may be reused

    def test_descriptors_must_be_distinct(self):
        with self.assertRaises(ValueError):
            agent(executable=executable(fd=5))  # also a fixture descriptor
        with self.assertRaises(ValueError):
            agent(info_fd=7)
        with self.assertRaises(ValueError):
            agent(info_fd=5)
        self.assertEqual(agent(info_fd=9).descriptors(), (5, 7, 9))
        self.assertEqual(agent().descriptors(), (5, 7))
        with self.assertRaises(ValueError):
            agent(info_fd=2)

    def test_limits_are_typed_and_bounded(self):
        limits = launcher.AgentLimits()
        self.assertEqual(agent().limits, limits)
        self.assertEqual(launcher.MAX_CONCURRENT_AGENTS, 1)
        for changes in ({"timeout_s": 0}, {"timeout_s": launcher.AGENT_LIMIT_CAPS["timeout_s"] + 1},
                        {"memory_bytes": 1}, {"processes": 0}, {"output_bytes": 0},
                        {"home_bytes": 0}, {"timeout_s": 1.5}, {"timeout_s": True},
                        {"home_bytes": launcher.AGENT_LIMIT_CAPS["home_bytes"] + 1}):
            with self.assertRaises(ValueError, msg=str(changes)):
                launcher.AgentLimits(**changes)
        tight = launcher.AgentLimits(timeout_s=5, home_bytes=1024 * 1024)
        self.assertEqual(agent(limits=tight).limits, tight)
        with self.assertRaises(ValueError):
            agent(limits={"timeout_s": 5})

    def test_boundary_is_gated_and_immutable(self):
        spec = agent().spec
        with self.assertRaises(TypeError):
            launcher.AgentBoundary(spec)
        with self.assertRaises(PermissionError):
            launcher.AgentBoundary(spec, _gate=object())
        boundary = agent()
        with self.assertRaises(AttributeError):
            boundary.spec = None
        with self.assertRaises(AttributeError):
            del boundary.spec
        with self.assertRaises(AttributeError):
            executable().fd = 8

    def test_argv_is_derived_from_the_spec_only(self):
        args = agent().args
        self.assertIsInstance(args, tuple)
        self.assertNotIn("--", args)

    def test_separation_from_production_and_experiments(self):
        boundary = agent()
        with self.assertRaises(PermissionError):
            launcher.require_production(boundary)
        production = launcher.production(fixture=fixture())
        with self.assertRaises(PermissionError):
            launcher.require_agent(production)
        with self.assertRaises(PermissionError):
            launcher.require_agent("agent:preflight")
        self.assertFalse([v for v in launcher.VARIANTS if "Agent" in v.__name__])
        self.assertFalse(hasattr(experiments, "agent"))

    def test_runner_still_cannot_reach_experiments(self):
        tree = ast.parse((SCRIPTS / "claude_trials.py").read_text(encoding="utf-8"))
        names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                 for a in n.names}
        self.assertFalse({n for n in names if "experiments" in n})


class PreviousBehaviourTests(unittest.TestCase):
    """Production and experimental entry points keep their contract."""

    def test_production_unchanged(self):
        boundary = launcher.production(fixture=fixture(), info_fd=9)
        self.assertEqual(boundary.profile, "production")
        with self.assertRaises(TypeError):
            launcher.production(fixture=fixture(), variants=(launcher.ShareNet(),))

    def test_experimental_unchanged(self):
        boundary = experiments.build(fixture=fixture(), variants=(launcher.ShareNet(),),
                                     justification="negative control for a unit test")
        self.assertEqual(boundary.profile, "experimental:share_net")
        with self.assertRaises(PermissionError):
            launcher.require_production(boundary)


if __name__ == "__main__":
    unittest.main()
