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


POLICY = {"host": {"/usr": ("252:1", "/usr")}, "private": frozenset(("/", "/atlas", "/atlas/f")),
          "sealed": frozenset(("/atlas/f",)), "host_devices": frozenset(("252:1", "0:28"))}


def good_fingerprint():
    return {
        "mounts": [["/", "rw", "tmpfs", "0:131", "/newroot"], ["/usr", "ro", "ext4", "252:1", "/usr"],
                   ["/atlas", "ro", "tmpfs", "0:136", "/"],
                   ["/atlas/f", "ro", "tmpfs", "0:131", "/bindfileAbc//deleted"]],
        "caps": dict.fromkeys(("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"), ZERO),
        "no_new_privs": "1", "seccomp": "2", "uid_map": ["1000", "1000", "1"],
        "nested_userns": "denied:28", "net_devices": ["lo"], "hostname": "x",
        "env": [], "fds": [0, 1, 2, 3], "cwd": "/",
        "root": ["atlas", "dev", "usr"], "pid": 2, "ppid": 1,
        "namespaces_differ": dict.fromkeys(boundary_probe.NAMESPACES, True),
    }


class BoundaryTests(unittest.TestCase):
    # Digest and argv rules now live in tests/test_trial_bwrap_launcher.py.
    def test_boundary_comes_only_from_the_launcher(self):
        self.assertIs(Boundary, boundary_probe.launcher.Boundary)
        with self.assertRaises(TypeError):
            Boundary(("bwrap", "--unshare-all"))

    def test_good_fingerprint_passes(self):
        self.assertTrue(all(boundary_probe.assess(good_fingerprint(), POLICY).values()))

    def test_each_capability_failure_detected(self):
        cases = {
            "no_capabilities": lambda f: f["caps"].update(CapEff="0000000000000001"),
            "no_new_privs": lambda f: f.update(no_new_privs="0"),
            "loopback_only": lambda f: f.update(net_devices=["eth0", "lo"]),
            "nested_userns_denied": lambda f: f.update(nested_userns="allowed"),
            "all_namespaces_private": lambda f: f["namespaces_differ"].update(net=False),
            "mounts_allowed": lambda f: f["mounts"].append(["/tmp/leak", "ro", "ext4", "252:1", "/etc"]),
            "empty_environment": lambda f: f.update(env=["HOME"]),
            "standard_descriptors_only": lambda f: f.update(fds=[0, 1, 2, 3, 7]),
            "no_host_home": lambda f: f["root"].append("home"),
            "seccomp_filtered": lambda f: f.update(seccomp="0"),
        }
        self.assertEqual(set(cases), set(boundary_probe.assess(good_fingerprint(), POLICY)))
        for name, mutate in cases.items():
            with self.subTest(check=name):
                fingerprint = copy.deepcopy(good_fingerprint())
                mutate(fingerprint)
                self.assertFalse(boundary_probe.assess(fingerprint, POLICY)[name])

    def test_mount_origin_rules(self):
        allowed = boundary_probe.mount_allowed
        self.assertTrue(all(allowed(m, POLICY) for m in good_fingerprint()["mounts"]))
        for entry in (["/usr", "ro", "ext4", "252:1", "/usr/share"],    # wrong origin
                      ["/usr", "rw", "ext4", "252:1", "/usr"],          # writable runtime
                      ["/atlas", "ro", "tmpfs", "0:28", "/"],           # host tmpfs device
                      ["/atlas/f", "ro", "ext4", "252:1", "/etc/hostname"],
                      ["/atlas/f", "ro", "tmpfs", "0:131", "/other"],   # not a sealed copy
                      ["/extra", "ro", "tmpfs", "0:140", "/"]):          # unknown point
            with self.subTest(entry=entry):
                self.assertFalse(allowed(entry, POLICY))

    def test_host_origin_resolves_symlinks_and_escapes(self):
        mounts = [("/", "252:1", "/"), ("/run", "0:28", "/"), ("/data dir", "8:1", "/vol")]
        self.assertEqual(boundary_probe.host_origin("/", mounts), ("252:1", "/"))
        with patch.object(boundary_probe.os.path, "realpath", side_effect=lambda p: p):
            self.assertEqual(boundary_probe.host_origin("/run/user/1", mounts), ("0:28", "/user/1"))
            self.assertEqual(boundary_probe.host_origin("/data dir/x", mounts), ("8:1", "/vol/x"))
        self.assertEqual(boundary_probe.unescape("/data\\040dir"), "/data dir")

    @unittest.skipUnless(boundary_probe.launcher.seccomp.supported(), "x86_64 seccomp required")
    def test_main_refused_before_launch(self):
        # Synthetic descriptor numbers: nothing is launched.
        base = boundary_probe.build_boundary(["sub"], {"fixture.txt": 5})
        changed = boundary_probe.variant_of(["sub"], {"fixture.txt": 5}, [
            boundary_probe.experiments.ShareNet()], "unit test of the digest guard")
        verified = {"digest": base.digest(), "fingerprint": good_fingerprint(),
                    "assessment": boundary_probe.assess(good_fingerprint(), POLICY)}
        failed = dict(verified, assessment=dict(verified["assessment"], loopback_only=False))
        experimental = dict(verified, digest=changed.digest())
        for boundary, record, error in ((changed, verified, ValueError), (base, failed, ValueError),
                                        (changed, experimental, PermissionError)):
            with self.subTest(profile=boundary.profile, error=error), \
                    patch.object(boundary_probe, "execute", side_effect=AssertionError("launched")), \
                    self.assertRaises(error):
                boundary_probe.launch_main(boundary, record, POLICY)

    def test_success_never_authorizes(self):
        checks = dict.fromkeys(("preflight_verified", "main_verified", "same_boundary_digest",
                                "fingerprints_identical", "changed_boundary_refused",
                                "host_bind_under_private_point_rejected"), True)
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
                base = boundary_probe.build_boundary(directories, sealed)
                policy = boundary_probe.build_policy(sealed)
                reference = boundary_probe.execute(base, "preflight")
                self.assertTrue(boundary_probe.assess(reference, policy)["mounts_allowed"])
                X = boundary_probe.experiments

                def weakened(*variants):
                    return boundary_probe.execute(boundary_probe.variant_of(
                        directories, sealed, variants, "I14 negative control in a test"), "preflight")

                def binds(*specs):
                    return X.HostBinds(tuple(X.HostBind(*spec) for spec in specs))

                cases = {
                    "host_dir_under_tmp": binds(("/etc", "/tmp/leak", "ro")),
                    "host_tmpfs_under_tmp": binds(("/run", "/tmp/run", "rw")),
                    "wrong_origin_allowed_point": binds(("/dev/zero", "/dev/null", "dev")),
                    "writable_runtime": binds(("/usr", "/usr", "rw")),
                    "unknown_point": X.ExtraTmpfs("/extra"),
                    # The sealed copy itself is swapped for a host file bind.
                    "host_file_instead_of_sealed_copy": X.SealedFileOverride("fixture.txt", "/etc/hostname"),
                }
                for name, variant in cases.items():
                    with self.subTest(case=name):
                        self.assertFalse(boundary_probe.assess(weakened(variant), policy)["mounts_allowed"])
                shared_net = weakened(X.ShareNet())
                unfiltered = weakened(X.NoSeccomp())
                userns = weakened(X.NoUsernsRestriction())
        self.assertNotEqual(shared_net, reference)
        self.assertFalse(boundary_probe.assess(shared_net, policy)["all_namespaces_private"])
        self.assertNotEqual(userns, reference)
        self.assertFalse(boundary_probe.assess(userns, policy)["nested_userns_denied"])
        self.assertEqual(reference["seccomp"], "2")
        self.assertFalse(boundary_probe.assess(unfiltered, policy)["seccomp_filtered"])


if __name__ == "__main__":
    unittest.main()
