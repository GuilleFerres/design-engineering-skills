"""B01.4 I14: preflight and main process share one verified boundary.

One immutable Boundary holds every Bubblewrap argument before "--". The
preflight and the main run are both launched from it and both measure the
boundary from inside (mounts, capabilities, no_new_privs, seccomp, uid map,
network, namespaces versus the host, environment, descriptors, root). Each
measurement must pass the same independent capability assessment, the main
run is refused before launch unless its boundary digest equals the
preflight's, and both measurements must be identical. Synthetic only.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_anchor_mount as anchored
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy

NAMESPACES = ("cgroup", "ipc", "mnt", "net", "pid", "user", "uts")
ALLOWED_MOUNTS = ("/", "/usr", "/lib", "/lib64", "/proc", "/dev", "/tmp", "/atlas")
MAIN_MARKER = "MAIN_WORKLOAD_DONE"

PAYLOAD = r'''
import json, os, sys
mode, host = sys.argv[1], json.loads(sys.argv[2])
def mounts():
    found = []
    for line in open("/proc/self/mountinfo"):
        fields = line.split()
        sep = fields.index("-")
        found.append([fields[4], fields[5], fields[sep+1]])
    return sorted(found)
status = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
try:
    os.unshare(os.CLONE_NEWUSER)
    nested = "allowed"
except OSError as exc:
    nested = "denied:%d" % exc.errno
fds = sorted(int(name) for name in os.listdir("/proc/self/fd"))
fingerprint = {
    "mounts": mounts(),
    "caps": {key: status[key].strip() for key in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")},
    "no_new_privs": status["NoNewPrivs"].strip(),
    "seccomp": status["Seccomp"].strip(),
    "uid_map": open("/proc/self/uid_map").read().split(),
    "nested_userns": nested,
    "net_devices": sorted(line.split(":")[0].strip() for line in open("/proc/net/dev").readlines()[2:]),
    "hostname": os.uname().nodename,
    # The exec-time environment: os.environ includes Python's own PEP 538
    # locale coercion (LC_CTYPE), which is not part of the boundary.
    "env": sorted(item.split(b"=", 1)[0].decode()
                  for item in open("/proc/self/environ", "rb").read().split(b"\0") if item),
    "fds": fds,
    "cwd": os.getcwd(),
    "root": sorted(os.listdir("/")),
    "pid": os.getpid(), "ppid": os.getppid(),
    "namespaces_differ": {name: os.readlink("/proc/self/ns/" + name) != host[name] for name in host},
}
print(json.dumps({"mode": mode, "fingerprint": fingerprint}, sort_keys=True))
if mode == "main":
    print("MAIN_WORKLOAD_DONE")
'''


@dataclass(frozen=True)
class Boundary:
    """Every launcher argument before "--"; the payload is not part of it."""
    args: tuple

    def __post_init__(self):
        if type(self.args) is not tuple or not self.args or "--" in self.args \
                or any(type(arg) is not str for arg in self.args):
            raise ValueError("Invalid boundary")

    def digest(self):
        return hashlib.sha256(json.dumps(self.args).encode()).hexdigest()


def build_boundary(directories, sealed):
    return Boundary(tuple(startup.probe_command()[:-3] + ["--cap-drop", "ALL"]
                          + sealed_copy.mount_args(directories, sealed)))


def host_namespaces():
    return {name: os.readlink(f"/proc/self/ns/{name}") for name in NAMESPACES}


def execute(boundary, mode, pass_fds):
    argv = list(boundary.args) + ["--", "/usr/bin/python3", "-I", "-B", "-c", anchored.BOOTSTRAP,
                                  PAYLOAD, mode, json.dumps(host_namespaces(), sort_keys=True)]
    result = subprocess.run(argv, cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                            capture_output=True, pass_fds=pass_fds, close_fds=True,
                            timeout=20, check=False)
    if result.returncode != 0 or result.stderr:
        raise ValueError("Boundary run failed")
    lines = result.stdout.decode().splitlines()
    report = json.loads(lines[0])
    if type(report) is not dict or report.get("mode") != mode:
        raise ValueError("Invalid boundary report")
    expected_tail = [MAIN_MARKER] if mode == "main" else []
    if lines[1:] != expected_tail:
        raise ValueError("Unexpected workload output")
    return report["fingerprint"]


def assess(fingerprint):
    """Independent capability checks; never derived from the launcher args."""
    zero = "0" * 16
    return {
        "no_capabilities": all(value == zero for value in fingerprint["caps"].values()),
        "no_new_privs": fingerprint["no_new_privs"] == "1",
        "loopback_only": fingerprint["net_devices"] == ["lo"],
        "nested_userns_denied": fingerprint["nested_userns"].startswith("denied:"),
        "all_namespaces_private": all(fingerprint["namespaces_differ"].values())
                                  and set(fingerprint["namespaces_differ"]) == set(NAMESPACES),
        "mounts_allowed": all(any(point == allowed or point.startswith(allowed.rstrip("/") + "/")
                                  for allowed in ALLOWED_MOUNTS if allowed != "/") or point == "/"
                              for point, _, _ in fingerprint["mounts"]),
        "empty_environment": fingerprint["env"] == [],
        "standard_descriptors_only": [fd for fd in fingerprint["fds"] if fd > 2] in ([], [3]),
        "no_host_home": "home" not in fingerprint["root"] and "run" not in fingerprint["root"],
    }


def preflight(boundary, pass_fds):
    fingerprint = execute(boundary, "preflight", pass_fds)
    return {"digest": boundary.digest(), "fingerprint": fingerprint, "assessment": assess(fingerprint)}


def launch_main(boundary, record, pass_fds):
    """Refuse before launching unless the preflight covered this exact boundary."""
    if boundary.digest() != record["digest"]:
        raise ValueError("Boundary changed after preflight")
    if not all(record["assessment"].values()):
        raise ValueError("Preflight did not verify the boundary")
    fingerprint = execute(boundary, "main", pass_fds)
    return {"fingerprint": fingerprint, "assessment": assess(fingerprint),
            "matches_preflight": fingerprint == record["fingerprint"]}


def run(base):
    root = base / "atlas"
    sealed_copy.private_fixture(root, {"fixture.txt": b"boundary synthetic"})
    checks = {}
    with anchor.anchor(str(root)) as (fd, baseline):
        with sealed_copy.staged(fd, baseline) as (directories, sealed):
            fds = tuple(sealed.values())
            boundary = build_boundary(directories, sealed)
            record = preflight(boundary, fds)
            checks["preflight_verified"] = all(record["assessment"].values())
            main = launch_main(boundary, record, fds)
            checks["main_verified"] = all(main["assessment"].values())
            checks["same_boundary_digest"] = build_boundary(directories, sealed).digest() == record["digest"]
            checks["fingerprints_identical"] = main["matches_preflight"]
            changed = Boundary(boundary.args + ("--share-net",))
            try:
                launch_main(changed, record, fds)
            except ValueError:
                checks["changed_boundary_refused"] = True
            else:
                checks["changed_boundary_refused"] = False
    return checks, {"digest": record["digest"], "preflight": record["assessment"],
                    "main": main["assessment"]}


def probe():
    report = {"schema_version": 1, "preflight_boundary": "not_verified",
              "reason": "startup_required", "checks": {}, "observed": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-boundary-", dir="/tmp") as directory:
            report["checks"], report["observed"] = run(Path(directory))
        expected = {"preflight_verified", "main_verified", "same_boundary_digest",
                    "fingerprints_identical", "changed_boundary_refused"}
        if set(report["checks"]) == expected and all(v is True for v in report["checks"].values()):
            report.update(preflight_boundary="observed_success", reason="synthetic_checks_only")
        else:
            report.update(preflight_boundary="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(preflight_boundary="failed", reason="interrupted")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        report.update(preflight_boundary="failed", reason="preflight_boundary_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["preflight_boundary"] == "observed_success" else 1)
