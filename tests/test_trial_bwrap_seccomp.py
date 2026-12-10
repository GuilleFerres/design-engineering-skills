from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_seccomp as sc

SUPPORTED = sc.supported()


class ProgramTests(unittest.TestCase):
    def test_assemble_resolves_forward_labels(self):
        code = sc.assemble([(sc.JEQ, 7, "yes", None), (sc.RET, 1, None, None),
                            "yes", (sc.RET, 2, None, None)])
        self.assertEqual(struct.unpack("=HBBI", code[:8]), (sc.JEQ, 1, 0, 7))

    def test_assemble_rejects_backward_jumps(self):
        with self.assertRaises(ValueError):
            sc.assemble(["back", (sc.JEQ, 1, "back", None)])

    @unittest.skipUnless(SUPPORTED, "x86_64 Linux only")
    def test_program_denies_by_default_on_foreign_arch(self):
        code = sc.program()
        self.assertEqual(len(code) % 8, 0)
        first = [struct.unpack("=HBBI", code[i:i + 8]) for i in (0, 8)]
        self.assertEqual(first[0], (sc.LD_ABS, 0, 0, sc.OFFSET_ARCH))
        self.assertEqual(first[1][0], sc.JEQ)
        self.assertEqual(first[1][3], sc.AUDIT_ARCH_X86_64)
        self.assertIn(struct.pack("=HBBI", sc.RET, 0, 0, sc.RET_EPERM), code)

    def test_unsupported_host_fails_closed(self):
        original = sc.supported
        sc.supported = lambda: False
        try:
            with self.assertRaises(OSError):
                sc.program()
        finally:
            sc.supported = original

    def test_report_never_authorizes(self):
        report = sc.empty_report()
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])
        self.assertEqual(report["seccomp"], "not_verified")


@unittest.skipUnless(SUPPORTED, "x86_64 Linux only")
class RealTests(unittest.TestCase):
    def test_filtered_and_control_runs(self):
        with tempfile.TemporaryDirectory(prefix="des-seccomp-test-", dir="/tmp") as directory:
            filtered, control = sc.observe(Path(directory))
        self.assertEqual(filtered["seccomp_status"], "2")
        self.assertEqual(control["seccomp_status"], "0")
        for name in sc.DENIED_CALLS:
            with self.subTest(call=name):
                self.assertEqual(filtered[name], "EPERM")
        for name in sc.DISCRIMINATING:
            with self.subTest(control=name):
                self.assertNotEqual(control[name], "EPERM")
        for name in sc.ALLOWED_CALLS:
            with self.subTest(allowed=name):
                self.assertNotEqual(filtered[name], "EPERM")

    def test_probe_observed_success(self):
        report = sc.probe()
        self.assertEqual(report["seccomp"], "observed_success", report)
        self.assertEqual(set(report["checks"]), sc.expected_checks())
        self.assertTrue(all(report["checks"].values()))


if __name__ == "__main__":
    unittest.main()
