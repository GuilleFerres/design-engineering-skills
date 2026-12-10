import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_immutable as immutable

sealed_copy = immutable.sealed_copy


def bwrap_ready():
    return sys.platform == "linux" and immutable.startup.startup_probe()["startup"] == "observed_success"


class ReportTests(unittest.TestCase):
    def result(self, checks=None, code=0, stderr=b""):
        payload = dict.fromkeys(immutable.CHILD, True) if checks is None else checks
        return subprocess.CompletedProcess([], code, json.dumps(payload).encode(), stderr)

    def test_exact_report(self):
        self.assertEqual(immutable.decode(self.result()), dict.fromkeys(immutable.CHILD, True))

    def test_invalid_reports_rejected(self):
        for result in (self.result({}), self.result(dict.fromkeys(immutable.CHILD, 1)),
                       self.result(code=1), self.result(stderr=b"x")):
            with self.subTest(result=result), self.assertRaises(ValueError):
                immutable.decode(result)

    def probe_with(self, checks):
        with patch.object(immutable.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(immutable, "run", return_value=checks):
            return immutable.probe()

    def test_success_never_authorizes(self):
        report = self.probe_with(dict.fromkeys(immutable.EXPECTED, True))
        self.assertEqual(report["immutable_delivery"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_any_false_check_fails(self):
        for name in immutable.EXPECTED:
            with self.subTest(check=name):
                checks = dict.fromkeys(immutable.EXPECTED, True)
                checks[name] = False
                self.assertEqual(self.probe_with(checks)["immutable_delivery"], "failed")

    def test_executables_copied_not_bound(self):
        args = sealed_copy.mount_args(["bin"], {"bin/tool": 7, "data.txt": 8}, "/t",
                                      frozenset(("bin/tool",)))
        self.assertEqual(args[args.index("/t/bin/tool")-2:args.index("/t/bin/tool")], ["--file", "7"])
        self.assertEqual(args[args.index("/t/data.txt")-2:args.index("/t/data.txt")], ["--ro-bind-data", "8"])
        self.assertEqual(args[-2:], ["--remount-ro", "/t"])

    def test_shared_launchers_disable_nested_user_namespaces(self):
        import trial_bwrap_minimal_runtime as minimal
        for name, args in (("probe", immutable.startup.probe_command()),
                           ("minimal", minimal.boundary(3).args)):
            with self.subTest(launcher=name):
                self.assertIn("--unshare-user", args)
                self.assertIn("--disable-userns", args)

    DIRECTORIES = ["runtime", "runtime/bin"]
    SEALED = {immutable.RUNTIME: 7, "profile/settings.json": 8}

    def test_command_disables_nested_user_namespaces(self):
        args = immutable.command(immutable.boundary(self.DIRECTORIES, self.SEALED), {})
        self.assertIn("--disable-userns", args)
        control = immutable.command(immutable.boundary(self.DIRECTORIES, self.SEALED, False), {})
        self.assertNotIn("--disable-userns", control)
        self.assertNotIn("--unshare-user", control)

    def test_boundary_is_production_at_the_immutable_target(self):
        # 9b.4 group 4: the full production base with the /immutable target
        # and the runtime delivered with --file (execve needs a real file).
        boundary = immutable.boundary(self.DIRECTORIES, self.SEALED)
        self.assertEqual(boundary.profile, "production")
        self.assertEqual(boundary.spec.fixture.target, "/immutable")
        args = list(boundary.args)
        self.assertIn("--seccomp", args)
        self.assertEqual(args[args.index("/immutable/" + immutable.RUNTIME)-2], "--file")
        self.assertEqual(args[args.index("/immutable/profile/settings.json")-2], "--ro-bind-data")
        argv = immutable.command(boundary, {})
        self.assertEqual(argv[argv.index("-c")+1:argv.index("-c")+3],
                         [immutable.anchored.BOOTSTRAP, immutable.PAYLOAD])

    def test_control_removes_only_the_userns_restriction(self):
        production = list(immutable.boundary(self.DIRECTORIES, self.SEALED).args)
        control = immutable.boundary(self.DIRECTORIES, self.SEALED, False)
        self.assertEqual(control.profile, "experimental:no_userns_restriction")
        self.assertEqual(list(control.args),
                         [a for a in production if a not in ("--unshare-user", "--disable-userns")])


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup required")
class RealImmutableTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = immutable.probe()
        self.assertEqual(report["immutable_delivery"], "observed_success", report)

    def test_nested_userns_allowed_without_flag(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            checks = immutable.run(Path(directory), disable_userns=False)
        self.assertFalse(checks["nested_userns_denied"])
        self.assertTrue(checks["modification_denied"])

    def test_missing_remount_ro_detected(self):
        original = sealed_copy.mount_args
        def writable(*args, **kwargs):
            return original(*args, **kwargs)[:-2]
        with tempfile.TemporaryDirectory(dir="/tmp") as directory, \
                patch.object(sealed_copy, "mount_args", side_effect=writable):
            checks = immutable.run(Path(directory))
        self.assertFalse(checks["modification_denied"])
        self.assertTrue(checks["host_untouched_files_unchanged"])


if __name__ == "__main__":
    unittest.main()
