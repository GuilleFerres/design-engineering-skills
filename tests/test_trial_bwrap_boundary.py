import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import trial_bwrap_boundary as boundary_probe

Boundary = boundary_probe.Boundary
ZERO = "0" * 16


def bwrap_ready():
    return sys.platform == "linux" and boundary_probe.startup.startup_probe()["startup"] == "observed_success"


def good_fingerprint():
    return {
        "mounts": [["/", "ro", "tmpfs"], ["/usr", "ro", "ext4"], ["/atlas", "ro", "tmpfs"]],
        "caps": dict.fromkeys(("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"), ZERO),
        "no_new_privs": "1", "seccomp": "0", "uid_map": ["1000", "1000", "1"],
        "nested_userns": "denied:28", "net_devices": ["lo"], "hostname": "x",
        "env": [], "fds": [0, 1, 2, 3], "cwd": "/",
        "root": ["atlas", "dev", "usr"], "pid": 2, "ppid": 1,
        "namespaces_differ": dict.fromkeys(boundary_probe.NAMESPACES, True),
    }


class BoundaryTests(unittest.TestCase):
    def test_invalid_boundaries_rejected(self):
        for args in ((), ["bwrap"], ("bwrap", "--", "x"), ("bwrap", 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Boundary(args)

    def test_digest_tracks_every_argument(self):
        a = Boundary(("bwrap", "--unshare-all"))
        self.assertEqual(a.digest(), Boundary(("bwrap", "--unshare-all")).digest())
        self.assertNotEqual(a.digest(), Boundary(("bwrap", "--unshare-all", "--share-net")).digest())

    def test_good_fingerprint_passes(self):
        self.assertTrue(all(boundary_probe.assess(good_fingerprint()).values()))

    def test_each_capability_failure_detected(self):
        cases = {
            "no_capabilities": lambda f: f["caps"].update(CapEff="0000000000000001"),
            "no_new_privs": lambda f: f.update(no_new_privs="0"),
            "loopback_only": lambda f: f.update(net_devices=["eth0", "lo"]),
            "nested_userns_denied": lambda f: f.update(nested_userns="allowed"),
            "all_namespaces_private": lambda f: f["namespaces_differ"].update(net=False),
            "mounts_allowed": lambda f: f["mounts"].append(["/home", "rw", "ext4"]),
            "empty_environment": lambda f: f.update(env=["HOME"]),
            "standard_descriptors_only": lambda f: f.update(fds=[0, 1, 2, 3, 7]),
            "no_host_home": lambda f: f["root"].append("home"),
        }
        self.assertEqual(set(cases), set(boundary_probe.assess(good_fingerprint())))
        for name, mutate in cases.items():
            with self.subTest(check=name):
                fingerprint = copy.deepcopy(good_fingerprint())
                mutate(fingerprint)
                self.assertFalse(boundary_probe.assess(fingerprint)[name])

    def test_main_refused_before_launch(self):
        verified = {"digest": Boundary(("bwrap",)).digest(), "fingerprint": good_fingerprint(),
                    "assessment": boundary_probe.assess(good_fingerprint())}
        failed = dict(verified, assessment=dict(verified["assessment"], loopback_only=False))
        for boundary, record in ((Boundary(("bwrap", "--share-net")), verified),
                                 (Boundary(("bwrap",)), failed)):
            with self.subTest(record=record["assessment"]["loopback_only"]), \
                    patch.object(boundary_probe, "execute", side_effect=AssertionError("launched")), \
                    self.assertRaises(ValueError):
                boundary_probe.launch_main(boundary, record, ())

    def test_success_never_authorizes(self):
        checks = dict.fromkeys(("preflight_verified", "main_verified", "same_boundary_digest",
                                "fingerprints_identical", "changed_boundary_refused"), True)
        with patch.object(boundary_probe.startup, "startup_probe", return_value={"startup": "observed_success"}), \
                patch.object(boundary_probe, "run", return_value=(checks, {})):
            report = boundary_probe.probe()
        self.assertEqual(report["preflight_boundary"], "observed_success")
        self.assertFalse(report["execution_allowed"])
        self.assertFalse(report["boundary_verified"])


@unittest.skipUnless(bwrap_ready(), "Bubblewrap startup required")
class RealBoundaryTests(unittest.TestCase):
    def test_probe_observed_success(self):
        report = boundary_probe.probe()
        self.assertEqual(report["preflight_boundary"], "observed_success", report)

    def test_weakened_boundaries_measured_independently(self):
        # Negative controls bypass the digest guard on purpose and measure
        # what a different boundary really exposes inside the sandbox.
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            root = Path(directory) / "atlas"
            boundary_probe.sealed_copy.private_fixture(root, {"fixture.txt": b"x"})
            with boundary_probe.anchor.anchor(str(root)) as (fd, baseline), \
                    boundary_probe.sealed_copy.staged(fd, baseline) as (directories, sealed):
                fds = tuple(sealed.values())
                base = boundary_probe.build_boundary(directories, sealed)
                reference = boundary_probe.execute(base, "preflight", fds)
                shared_net = boundary_probe.execute(Boundary(base.args + ("--share-net",)), "preflight", fds)
                userns = boundary_probe.execute(Boundary(tuple(
                    a for a in base.args if a not in ("--unshare-user", "--disable-userns"))), "preflight", fds)
        self.assertNotEqual(shared_net, reference)
        self.assertFalse(boundary_probe.assess(shared_net)["all_namespaces_private"])
        self.assertNotEqual(userns, reference)
        self.assertFalse(boundary_probe.assess(userns)["nested_userns_denied"])


if __name__ == "__main__":
    unittest.main()
