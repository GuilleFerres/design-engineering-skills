import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import trial_bwrap_active_runtime as active
import trial_bwrap_experiments as experiments


class ActiveRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"runtime"
        active.prepare(self.root)

    def test_static_image_and_manifest(self):
        data=active.image()
        self.assertEqual(data[:4],b"\x7fELF")
        self.assertEqual(struct.unpack_from("<H",data,18)[0],62)
        self.assertEqual(struct.unpack_from("<H",data,56)[0],1)
        with active.anchor.anchor(str(self.root)) as (fd,_):
            active.verify(fd)

    def test_tamper_rejected(self):
        path=self.root/"bin/probe"
        path.chmod(0o700)
        path.write_bytes(b"tampered")
        path.chmod(0o500)
        with active.anchor.anchor(str(self.root)) as (fd,_),self.assertRaises(ValueError):
            active.verify(fd)

    def test_extra_file_rejected(self):
        path=self.root/"extra"
        path.write_bytes(b"extra")
        path.chmod(0o600)
        with active.anchor.anchor(str(self.root)) as (fd,_),self.assertRaises(ValueError):
            active.verify(fd)

    def test_host_negative_control(self):
        if sys.platform!="linux" or active.platform.machine()!="x86_64":
            self.skipTest("Linux x86-64 required")
        result=subprocess.run([str(self.root/"bin/probe")],env={},capture_output=True,timeout=5)
        self.assertEqual(active.FAILURES.get(result.returncode),"absent:/usr")
        self.assertEqual(result.stdout,b"")

    def test_unsupported_host(self):
        with patch.object(active.platform,"machine",return_value="other"):
            self.assertEqual(active.probe()["active_runtime"],"not_verified")

    def simulated(self, result):
        with patch.object(active.platform,"machine",return_value="x86_64"),patch.object(active.os,"geteuid",return_value=1000),patch.object(active.os,"access",return_value=True),patch.object(active.subprocess,"run",return_value=result):
            return active.probe()

    def test_success_never_authorizes(self):
        report=self.simulated(subprocess.CompletedProcess([],0,active.EXPECTED,b""))
        self.assertEqual(report["active_runtime"],"observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])

    def test_missing_marker_fails(self):
        report=self.simulated(subprocess.CompletedProcess([],0,b"",b""))
        self.assertEqual(report["active_runtime"],"failed")

    def test_nonzero_exit_fails(self):
        report=self.simulated(subprocess.CompletedProcess([],1,active.EXPECTED,b""))
        self.assertEqual(report["active_runtime"],"failed")

    def test_stderr_fails(self):
        report=self.simulated(subprocess.CompletedProcess([],0,active.EXPECTED,b"unexpected"))
        self.assertEqual(report["active_runtime"],"failed")

    def test_failure_stage_reported(self):
        for code, stage in active.FAILURES.items():
            with self.subTest(stage=stage):
                report=self.simulated(subprocess.CompletedProcess([],code,b"",b""))
                self.assertEqual(report["active_runtime"],"failed")
                self.assertEqual(report["failed_stage"],stage)
                self.assertEqual(report["returncode"],code)

    def test_unknown_failure_not_guessed(self):
        report=self.simulated(subprocess.CompletedProcess([],127,b"",b""))
        self.assertEqual(report["failed_stage"],"unclassified")

    def test_unexpected_environment_rejected_by_real_elf(self):
        if sys.platform!="linux" or active.platform.machine()!="x86_64":
            self.skipTest("Linux x86-64 required")
        for env in ({"DES_SYNTHETIC_ENV":"sentinel"}, {"PWD":"/other"},
                    {"PWD":"/","DES_SYNTHETIC_ENV":"sentinel"}):
            with self.subTest(env=env):
                result=subprocess.run([str(self.root/"bin/probe")],env=env,
                                      capture_output=True,timeout=5,check=False)
                self.assertEqual(active.FAILURES.get(result.returncode),"empty_environment")
                self.assertEqual(result.stdout,b"")


class RootInventoryTests(unittest.TestCase):
    def setUp(self):
        if sys.platform!="linux" or active.platform.machine()!="x86_64" or os.geteuid()==0:
            self.skipTest("Linux x86-64 unprivileged host required")
        if not os.access(active.minimal.startup.BWRAP,os.X_OK):
            self.skipTest("Bubblewrap required")
        tmp=tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"runtime"
        active.prepare(self.root)

    def run_with(self, extra):
        # Negative controls are typed experimental variants, never raw argv.
        with active.anchor.anchor(str(self.root)) as (fd,_):
            boundary=experiments.build(fixture=None,variants=(experiments.MinimalRoot(fd),*extra),
                                       justification="root inventory negative control (active_runtime)")
            return subprocess.run(active.minimal.command(boundary),cwd="/",env={"LANG":"C"},
                                  stdin=subprocess.DEVNULL,capture_output=True,
                                  pass_fds=boundary.pass_fds(),close_fds=True,timeout=10,check=False)

    def test_closed_inventory_documented(self):
        self.assertEqual(active.ROOT_ENTRIES,(".","..","runtime"))
        self.assertIn("root_inventory",active.FAILURES.values())

    def test_expected_root_accepted(self):
        result=self.run_with([])
        self.assertEqual((result.returncode,result.stdout,result.stderr),(0,active.EXPECTED,b""))

    def test_additional_root_entry_rejected(self):
        # Formerly "--dir /name"; the closed set expresses the extra entry
        # as a tmpfs mount point, which getdents reports the same way.
        for name in ("extra","runtimex",".x","r"):
            with self.subTest(name=name):
                result=self.run_with([experiments.ExtraTmpfs("/"+name)])
                self.assertEqual(active.FAILURES.get(result.returncode),"root_inventory")
                self.assertEqual(result.stdout,b"")

    def test_launch_is_filtered_by_seccomp(self):
        seen={}
        def fake_run(argv,**kwargs):
            seen.update(argv=argv,pass_fds=kwargs["pass_fds"])
            return subprocess.CompletedProcess(argv,0,active.EXPECTED,b"")
        with patch.object(active.subprocess,"run",side_effect=fake_run):
            report=active.probe()
        self.assertEqual(report["active_runtime"],"observed_success",report)
        self.assertIn("--seccomp",seen["argv"])
        self.assertIn(active.minimal.launcher.seccomp.filter_fd(),seen["pass_fds"])

    def test_additional_mount_rejected(self):
        result=self.run_with([experiments.ExtraTmpfs("/tmp")])
        self.assertEqual(active.FAILURES.get(result.returncode),"root_inventory")
        self.assertEqual(result.stdout,b"")
