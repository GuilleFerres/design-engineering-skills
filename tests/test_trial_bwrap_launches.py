"""9b.7: every probe report records the launcher profiles and digests it used."""
import importlib
import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

# module -> top-level probe function, every __main__ probe except startup (D3).
PROBES = {
    "abrupt": "probe", "active_runtime": "probe", "anchor_mount": "probe",
    "backend": "diagnose", "bind_mounts": "probe", "boundary": "probe",
    "descendants": "descendants_probe", "evidence": "evidence_probe",
    "fail_closed": "probe", "filesystem": "filesystem_probe", "host_decoys": "probe",
    "immutable": "probe", "inherited_fds": "probe", "integration": "integration_probe",
    "invalid_output": "probe", "lifecycle": "lifecycle_probe",
    "minimal_runtime": "probe", "network_external": "network_external_probe",
    "network": "network_probe", "processes": "process_probe", "sealed_copy": "probe",
    "seccomp": "probe", "supervisor_crash": "probe", "supervisor_signals": "probe",
}


def module(name):
    return importlib.import_module("trial_bwrap_" + name)


def profiles(report):
    entries = report["launches"]
    for entry in entries:
        assert set(entry) == {"profile", "digest"} and len(entry["digest"]) == 64, entry
    return [entry["profile"] for entry in entries]


class InventoryTests(unittest.TestCase):
    def test_every_main_probe_is_listed(self):
        main = re.compile(r'^if __name__ ?== ?"__main__":', re.M)
        found = {p.stem[len("trial_bwrap_"):] for p in SCRIPTS.glob("trial_bwrap_*.py")
                 if main.search(p.read_text())}
        self.assertEqual(found - {"probe"}, set(PROBES))

    def test_nothing_launched_is_an_empty_list(self):
        down = {"startup": "not_verified"}
        # The minimal-root probes do not need the startup check; they launch anyway.
        for name, function in PROBES.items():
            if name in ("active_runtime", "minimal_runtime"):
                continue
            with self.subTest(probe=name), patch.object(startup, "startup_probe", return_value=down):
                report = getattr(module(name), function)()
                self.assertEqual(report["launches"], [])
                self.assertNotIn("launches_unavailable", report)


@unittest.skipUnless(sys.platform == "linux" and launcher.seccomp.supported()
                     and startup.startup_probe()["startup"] == "observed_success",
                     "Bubblewrap startup and x86_64 seccomp required")
class RealLaunchTests(unittest.TestCase):
    def test_network(self):
        net = module("network")
        self.assertEqual(profiles(net.network_probe()), ["production"])
        self.assertEqual(profiles(net.network_probe(net.control_boundary)),
                         ["experimental:no_bootstrap+no_seccomp"])

    def test_filesystem(self):
        self.assertEqual(profiles(module("filesystem").filesystem_probe()),
                         ["experimental:ro_bind_fixture"])

    def test_descendants_include_relayed_launches(self):
        report = module("descendants").descendants_probe()
        self.assertEqual(report["descendants"], "observed_success", report)
        found = set(profiles(report))
        self.assertTrue({"production", "experimental:relay", "experimental:ro_bind_fixture",
                         "experimental:relay+ro_bind_fixture"} <= found, found)

    def test_abrupt_worker_launch_reaches_the_report(self):
        report = module("abrupt").probe()
        self.assertEqual(report["abrupt_death"], "observed_success", report)
        self.assertEqual(profiles(report), ["production"])

    def test_supervisor_signals_launches_reach_the_report(self):
        report = module("supervisor_signals").probe()
        self.assertEqual(report["supervisor_signals"], "observed_success", report)
        self.assertEqual(set(profiles(report)), {"production"})

    def test_as_pid_1_profile_only_in_the_control_run(self):
        crash = module("supervisor_crash")
        report = crash.probe()
        self.assertEqual(report["supervisor_crash"], "observed_success", report)
        self.assertEqual(profiles(report), ["production"])
        with tempfile.TemporaryDirectory(prefix="des-launches-", dir="/tmp") as directory:
            base = Path(directory)
            (base / "store").mkdir(mode=0o700)
            (base / "backup").mkdir(mode=0o700)
            with launcher.recording() as launches:
                crash.run(base / "store", base / "backup", as_pid_1=True)
        self.assertEqual([e["profile"] for e in launches], ["experimental:as_pid_1"])


if __name__ == "__main__":
    unittest.main()
