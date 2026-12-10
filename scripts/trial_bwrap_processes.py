"""B01.2d: fixed synthetic process/credential probe; never launches an agent."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

# The same fixed checks run in the initial process, child and grandchild.
PAYLOAD = r'''
import errno, json, os, sys, subprocess
from pathlib import Path
depth, host_ns, host_pid, host_start, secret_path, fd, dev, ino = sys.argv[1:]
def status():
    return dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
def hidden():
    try:
        Path(secret_path).read_bytes()
    except OSError as e:
        return e.errno in (errno.ENOENT, errno.EACCES, errno.EPERM, errno.ENOTDIR)
    return False
def fd_hidden():
    try:
        info = os.fstat(int(fd))
    except OSError as e:
        return e.errno == errno.EBADF
    return (info.st_dev, info.st_ino) != (int(dev), int(ino))
def host_hidden():
    try:
        # PID numbers can collide across namespaces; compare start time too.
        data = Path("/proc", host_pid, "stat").read_text()
        start = data.rsplit(")", 1)[1].split()[19]
    except OSError as e:
        return e.errno in (errno.ENOENT, errno.EACCES, errno.EPERM)
    return start != host_start
s = status()
checks = {
    "pid_namespace_distinct": os.readlink("/proc/self/ns/pid") != host_ns,
    "host_process_hidden": host_hidden(),
    "synthetic_home_hidden": hidden(),
    "secret_environment_absent": "DES_SYNTHETIC_SECRET" not in os.environ,
    "private_fd_absent": fd_hidden(),
    "effective_capabilities_zero": int(s["CapEff"].strip(), 16) == 0,
    "permitted_capabilities_zero": int(s["CapPrm"].strip(), 16) == 0,
    "no_new_privileges": s["NoNewPrivs"].strip() == "1",
}
# Descendants run exactly the same code, not a caller-supplied command.
if int(depth):
    code = Path("/proc/self/cmdline").read_bytes().split(b"\0")[4].decode()
    result = subprocess.run([sys.executable, "-I", "-B", "-c", code,
                             str(int(depth)-1), *sys.argv[2:]],
                            capture_output=True, timeout=3, close_fds=True)
    if result.returncode or result.stderr:
        raise RuntimeError("descendant failed")
    child = json.loads(result.stdout)
    print(json.dumps([checks, *child]))
else:
    print(json.dumps([checks]))
'''
CHECKS = frozenset(("pid_namespace_distinct", "host_process_hidden",
                    "synthetic_home_hidden", "secret_environment_absent",
                    "private_fd_absent", "effective_capabilities_zero",
                    "permitted_capabilities_zero", "no_new_privileges"))
LEVELS = ("parent", "child", "grandchild")


def probe_command(boundary, args):
    return boundary.python(PAYLOAD, "2", *args)


def decode_checks(stdout):
    data = json.loads(stdout)
    if type(data) is not list or len(data) != len(LEVELS):
        raise ValueError("Unexpected process levels")
    result = {}
    for level, checks in zip(LEVELS, data):
        if type(checks) is not dict or set(checks) != CHECKS:
            raise ValueError("Unexpected process check inventory")
        if any(type(value) is not bool for value in checks.values()):
            raise ValueError("Unexpected process check value")
        result.update({level + "_" + key: value for key, value in checks.items()})
    return result


def control_boundary(fixture, leaked_fd, bootstrap):
    """Negative controls only (9b.5): separate the causes of two checks."""
    variants = []
    if leaked_fd is not None:
        variants.append(experiments.LeakedFds((leaked_fd,)))
    if not bootstrap:
        variants.append(experiments.NoBootstrap())
    return experiments.build(fixture=fixture, variants=tuple(variants),
                             justification="attribution of private_fd_absent and secret_environment_absent")


@launcher.reports_launches
def process_probe(leak_private_fd=False, bootstrap=True):
    """Arguments other than the defaults are attribution controls for tests."""
    report = {"schema_version": 1, "processes": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-proc-probe-", dir="/tmp") as directory:
            home = Path(directory) / "home"
            home.mkdir(mode=0o700)
            secret = home / "credential.txt"
            secret.write_bytes(b"synthetic credential")
            with secret.open("rb") as handle:
                info = os.fstat(handle.fileno())
                # Mark only the synthetic descriptor inheritable, then verify
                # close_fds closes it. Never inspect real credential files.
                os.set_inheritable(handle.fileno(), True)
                host_stat = Path("/proc/self/stat").read_text()
                host_start = host_stat.rsplit(")", 1)[1].split()[19]
                args = [os.readlink("/proc/self/ns/pid"), str(os.getpid()),
                        host_start, str(secret), str(handle.fileno()),
                        str(info.st_dev), str(info.st_ino)]
                with launcher.synthetic_fixture(Path(directory) / "atlas",
                                                {"fixture.txt": b"process fixture"}) as fixture:
                    if leak_private_fd or not bootstrap:
                        boundary = control_boundary(
                            fixture, handle.fileno() if leak_private_fd else None, bootstrap)
                    else:
                        boundary = launcher.production(fixture=fixture)
                    result = subprocess.run(
                        probe_command(boundary, args), cwd="/",
                        env={"LANG": "C", "DES_SYNTHETIC_SECRET": "synthetic"},
                        stdin=subprocess.DEVNULL, capture_output=True,
                        pass_fds=boundary.pass_fds(), close_fds=True, timeout=12, check=False)
                if result.returncode or result.stderr:
                    report.update(processes="failed", reason="payload_failed")
                else:
                    report["checks"] = decode_checks(result.stdout)
                    report.update(processes="failed", reason="check_failed")
                report["checks"]["host_credential_unchanged"] = (
                    secret.read_bytes() == b"synthetic credential")
                if len(report["checks"]) == len(CHECKS) * len(LEVELS) + 1 and all(report["checks"].values()):
                    report.update(processes="observed_success", reason="synthetic_checks_only")
    except subprocess.TimeoutExpired:
        report.update(processes="failed", reason="payload_timeout")
    except (OSError, ValueError, UnicodeError):
        report.update(processes="failed", reason="payload_invalid")
    return report


if __name__ == "__main__":
    report = process_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["processes"] == "observed_success" else 1)
