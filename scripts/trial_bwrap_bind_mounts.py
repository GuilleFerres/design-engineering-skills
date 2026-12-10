"""B01.4 I04/I06: real same-device bind mounts against anchored inspection.

Unprivileged user namespaces may be blocked for unshare(1) on the host, so
Bubblewrap creates the mounts. Inside each fixed scenario, the existing
anchor inspection runs on a disposable fixture whose root, subdirectory or
file is covered by a real bind mount. A control scenario without extra
mounts must be accepted. Synthetic fixtures only; no agent execution.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

SCRIPTS = Path(__file__).resolve().parent
CHECKOUT = SCRIPTS.parent

PAYLOAD = r'''
import json, os, sys
sys.path.insert(0, "/scripts")
import trial_bwrap_anchor as anchor
fixture, probe = sys.argv[1:3]
report = {"same_device": os.stat(fixture).st_dev == os.stat(probe).st_dev,
          "distinct_mount": None}
flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
a, b = os.open(fixture, flags), os.open(probe, flags)
try:
    report["distinct_mount"] = anchor.mount_id(a) != anchor.mount_id(b)
finally:
    os.close(a)
    os.close(b)
try:
    with anchor.anchor(fixture):
        report["outcome"] = "accepted"
except ValueError as exc:
    report["outcome"] = "rejected"
    report["reason"] = str(exc)
print(json.dumps(report, sort_keys=True))
'''

# name: (bind source, bind target, path compared with the fixture root,
#        expected outcome, expected reason, same device required)
SCENARIOS = {
    "control": (None, None, "fixture/file.txt", "accepted", None, True),
    "nested_directory": ("other", "fixture/sub", "fixture/sub", "rejected",
                         "Fixture identity or mount changed", True),
    "file_overlay": ("other/secret.txt", "fixture/file.txt", "fixture/file.txt", "rejected",
                     "Fixture identity or mount changed", True),
    "root_overlay": ("other", "fixture", ".", "rejected",
                     "Fixture root is a separate mount", True),
    "checkout_directory": (CHECKOUT, "fixture/sub", "fixture/sub", "rejected",
                           "Fixture identity or mount changed", False),
}


def private_layout(base):
    for directory in ("fixture", "fixture/sub", "other"):
        (base / directory).mkdir(mode=0o700)
        (base / directory).chmod(0o700)
    for path, content in (("fixture/file.txt", b"fixture synthetic"),
                          ("fixture/sub/nested.txt", b"nested synthetic"),
                          ("other/secret.txt", b"secret synthetic")):
        fd = os.open(base / path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(content)


def boundary(base, scenario, fixture):
    """Production base plus the host binds the scenario inspects from inside."""
    source, target = SCENARIOS[scenario][:2]
    binds = [experiments.HostBind(str(base), str(base), "rw"),
             experiments.HostBind(str(SCRIPTS), "/scripts", "ro")]
    if source is not None:
        checkout = isinstance(source, Path)
        source = source if checkout else base / source
        binds.append(experiments.HostBind(str(source), str(base / target), "ro" if checkout else "rw"))
    return experiments.build(fixture=fixture, variants=(experiments.HostBinds(tuple(binds)),),
                             justification="I04/I06: real same-device bind mounts inspected inside")


def command(launch, base, scenario):
    return launch.python(PAYLOAD, str(base / "fixture"), str(base / SCENARIOS[scenario][2]))


def decode(scenario, result):
    if result.returncode != 0 or result.stderr:
        raise ValueError("Bind mount scenario failed to run")
    report = json.loads(result.stdout)
    if type(report) is not dict or report.get("outcome") not in ("accepted", "rejected"):
        raise ValueError("Invalid bind mount report")
    _, _, _, outcome, reason, same_device = SCENARIOS[scenario]
    mounted = SCENARIOS[scenario][0] is not None
    return (report["outcome"] == outcome and report.get("reason") == reason
            and report["distinct_mount"] is mounted
            and (report["same_device"] is True or not same_device))


def hashes(paths):
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def run(base):
    private_layout(base)
    files = sorted(p for p in base.rglob("*") if p.is_file())
    before = hashes(files)
    checks = {}
    # The sealed fixture lives outside base so it is not part of the hashes.
    with tempfile.TemporaryDirectory(prefix="des-bind-fixture-", dir="/tmp") as holder, \
            launcher.synthetic_fixture(Path(holder) / "atlas", {"f": b"bind fixture"}) as fixture:
        for scenario in SCENARIOS:
            launch = boundary(base, scenario, fixture)
            result = subprocess.run(command(launch, base, scenario), cwd="/", env={"LANG": "C"},
                                    stdin=subprocess.DEVNULL, capture_output=True,
                                    pass_fds=launch.pass_fds(), close_fds=True, timeout=20, check=False)
            checks[scenario] = decode(scenario, result)
    checks["host_files_unchanged"] = hashes(files) == before
    return checks


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "bind_mounts": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-bind-mounts-", dir="/tmp") as directory:
            report["checks"] = run(Path(directory))
        expected = set(SCENARIOS) | {"host_files_unchanged"}
        if set(report["checks"]) == expected and all(v is True for v in report["checks"].values()):
            report.update(bind_mounts="observed_success", reason="synthetic_checks_only")
        else:
            report.update(bind_mounts="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(bind_mounts="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(bind_mounts="failed", reason="bind_mount_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["bind_mounts"] == "observed_success" else 1)
