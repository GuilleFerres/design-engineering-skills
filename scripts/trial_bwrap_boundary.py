"""B01.4 I14: preflight and main process share one verified boundary.

One immutable Boundary holds every Bubblewrap argument before "--". The
preflight and the main run are both launched from it and both measure the
boundary from inside (mounts, capabilities, no_new_privs, seccomp, uid map,
network, namespaces versus the host, environment, descriptors, root). Each
measurement must pass the same independent capability assessment, the main
run is refused before launch unless its boundary digest equals the
preflight's, and both measurements must be identical. Synthetic only.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy

# Kept as names: the Boundary class now lives in the single launcher.
Boundary = launcher.Boundary

NAMESPACES = ("cgroup", "ipc", "mnt", "net", "pid", "user", "uts")
# Closed mount policy (I14 review): fixed host binds checked by origin, and
# sandbox-private mounts whose device belongs to no host mount. Never
# derived from the launcher arguments under test.
HOST_BINDS = ("/usr", "/lib", "/lib64", "/dev/null", "/dev/zero", "/dev/full",
              "/dev/random", "/dev/urandom", "/dev/tty")
READ_ONLY_BINDS = ("/usr", "/lib", "/lib64")
PRIVATE_POINTS = ("/", "/proc", "/dev", "/dev/pts", "/tmp", "/atlas")
PRIVATE_TYPES = ("tmpfs", "proc", "devpts")
MAIN_MARKER = "MAIN_WORKLOAD_DONE"

PAYLOAD = r'''
import json, os, sys
mode, host = sys.argv[1], json.loads(sys.argv[2])
def mounts():
    found = []
    for line in open("/proc/self/mountinfo"):
        fields = line.split()
        sep = fields.index("-")
        found.append([fields[4], fields[5], fields[sep+1], fields[2], fields[3]])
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


def build_boundary(directories, sealed):
    return launcher.production(fixture=launcher.sealed_fixture(directories, sealed))


def variant_of(directories, sealed, variants, justification):
    """Negative controls only: the production boundary plus typed variants."""
    return experiments.build(fixture=launcher.sealed_fixture(directories, sealed),
                             variants=tuple(variants), justification=justification)


def unescape(field):
    """mountinfo escapes space, tab, newline and backslash as octal."""
    return field.encode().decode("unicode_escape") if "\\" in field else field


def host_mounts():
    mounts = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        fields = line.split()
        mounts.append((unescape(fields[4]), fields[2], unescape(fields[3])))
    return mounts


def host_origin(path, mounts):
    """(device, root within that filesystem) of a host path, symlinks resolved."""
    real = os.path.realpath(path)
    point, device, root = max((m for m in mounts if real == m[0] or real.startswith(m[0].rstrip("/") + "/")),
                              key=lambda m: len(m[0]))
    rel = os.path.relpath(real, point)
    return device, root if rel == "." else os.path.normpath(os.path.join(root, rel))


def build_policy(sealed_paths, target="/atlas"):
    mounts = host_mounts()
    return {"host": {point: host_origin(point, mounts) for point in HOST_BINDS},
            "private": frozenset(PRIVATE_POINTS) | {f"{target}/{path}" for path in sealed_paths},
            "sealed": frozenset(f"{target}/{path}" for path in sealed_paths),
            "host_devices": frozenset(device for _, device, _ in mounts)}


def mount_allowed(entry, policy):
    point, options, fstype, device, root = entry
    if point in policy["host"]:
        return ((device, root) == policy["host"][point]
                and (point not in READ_ONLY_BINDS or "ro" in options.split(",")))
    if point in policy["private"]:
        if device in policy["host_devices"] or fstype not in PRIVATE_TYPES:
            return False
        if point in policy["sealed"]:
            return fstype == "tmpfs" and root.startswith("/bindfile") and "ro" in options.split(",")
        return True
    return False


def comparable(fingerprint, policy):
    """Drop only per-run identities: anonymous devices of private mounts and
    Bubblewrap's temporary bind file names. Host bind origins stay exact."""
    mounts = []
    for point, options, fstype, device, root in fingerprint["mounts"]:
        if point not in policy["host"]:
            device = "private"
            root = "/bindfile" if root.startswith("/bindfile") else root
        mounts.append([point, options, fstype, device, root])
    return {**fingerprint, "mounts": sorted(mounts)}


def host_namespaces():
    return {name: os.readlink(f"/proc/self/ns/{name}") for name in NAMESPACES}


def execute(boundary, mode):
    argv = boundary.python(PAYLOAD, mode, json.dumps(host_namespaces(), sort_keys=True))
    result = subprocess.run(argv, cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                            capture_output=True, pass_fds=boundary.pass_fds(), close_fds=True,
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


def assess(fingerprint, policy):
    """Independent capability checks; never derived from the launcher args."""
    zero = "0" * 16
    return {
        "no_capabilities": all(value == zero for value in fingerprint["caps"].values()),
        "no_new_privs": fingerprint["no_new_privs"] == "1",
        "loopback_only": fingerprint["net_devices"] == ["lo"],
        "nested_userns_denied": fingerprint["nested_userns"].startswith("denied:"),
        "all_namespaces_private": all(fingerprint["namespaces_differ"].values())
                                  and set(fingerprint["namespaces_differ"]) == set(NAMESPACES),
        "mounts_allowed": all(mount_allowed(entry, policy) for entry in fingerprint["mounts"]),
        "empty_environment": fingerprint["env"] == [],
        "standard_descriptors_only": [fd for fd in fingerprint["fds"] if fd > 2] in ([], [3]),
        "no_host_home": "home" not in fingerprint["root"] and "run" not in fingerprint["root"],
        "seccomp_filtered": fingerprint["seccomp"] == "2",
    }


def preflight(boundary, policy):
    fingerprint = execute(boundary, "preflight")
    return {"digest": boundary.digest(), "fingerprint": fingerprint,
            "assessment": assess(fingerprint, policy)}


def launch_main(boundary, record, policy):
    """Refuse before launching unless the preflight covered this exact boundary."""
    # Digest first: the I14 check is that a changed boundary is refused
    # because it differs from the preflight, whatever its profile.
    if boundary.digest() != record["digest"]:
        raise ValueError("Boundary changed after preflight")
    if not all(record["assessment"].values()):
        raise ValueError("Preflight did not verify the boundary")
    launcher.require_production(boundary)
    fingerprint = execute(boundary, "main")
    return {"fingerprint": fingerprint, "assessment": assess(fingerprint, policy),
            "matches_preflight": comparable(fingerprint, policy) == comparable(record["fingerprint"], policy)}


def run(base):
    root = base / "atlas"
    sealed_copy.private_fixture(root, {"fixture.txt": b"boundary synthetic"})
    checks = {}
    with anchor.anchor(str(root)) as (fd, baseline):
        with sealed_copy.staged(fd, baseline) as (directories, sealed):
            boundary = build_boundary(directories, sealed)
            policy = build_policy(sealed)
            record = preflight(boundary, policy)
            checks["preflight_verified"] = all(record["assessment"].values())
            main = launch_main(boundary, record, policy)
            checks["main_verified"] = all(main["assessment"].values())
            checks["same_boundary_digest"] = build_boundary(directories, sealed).digest() == record["digest"]
            checks["fingerprints_identical"] = main["matches_preflight"]
            changed = variant_of(directories, sealed, [experiments.ShareNet()],
                                 "I14 control: a changed boundary must be refused before launch")
            # Review finding: a host bind below an allowed private point
            # used to pass. Measured directly, bypassing the digest guard.
            leak = execute(variant_of(
                directories, sealed,
                [experiments.HostBinds((experiments.HostBind("/etc", "/tmp/leak", "ro"),))],
                "I14 control: host bind under a private point must fail the mount policy"), "preflight")
            checks["host_bind_under_private_point_rejected"] = not assess(leak, policy)["mounts_allowed"]
            try:
                launch_main(changed, record, policy)
            except ValueError:
                checks["changed_boundary_refused"] = True
            else:
                checks["changed_boundary_refused"] = False
    return checks, {"digest": record["digest"], "preflight": record["assessment"],
                    "main": main["assessment"]}


@launcher.reports_launches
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
                    "fingerprints_identical", "changed_boundary_refused",
                    "host_bind_under_private_point_rejected"}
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
