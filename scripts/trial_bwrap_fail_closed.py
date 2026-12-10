"""B01.4 I10: fail closed without invoking the payload.

Real failures, no mocks: missing backend, non-executable backend, denied
namespaces (a copy of bwrap outside /usr/bin is not covered by the host's
AppArmor userns profile on this kind of host) and an invalid mount source.
The payload writes a marker into a disposable host directory bound only for
this probe; a valid control launch must create it, every failure must not.
Synthetic only.
"""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

PAYLOAD = r'''
import os
with open("/marker/ran", "xb") as out:
    out.write(b"payload ran\n")
print("PAYLOAD_RAN")
'''
SCENARIOS = ("backend_absent", "backend_not_executable", "namespace_denied", "invalid_mount")
# Each failure must happen for its own reason, not an unrelated one.
EXPECTED_REASON = {
    "backend_absent": lambda o: o["reason"] == "FileNotFoundError",
    "backend_not_executable": lambda o: o["reason"] == "PermissionError",
    "namespace_denied": lambda o: b"Operation not permitted" in o.get("stderr", b""),
    "invalid_mount": lambda o: b"Can't find source path" in o.get("stderr", b""),
}


def boundary(fixture, marker, backend=None, absent=None):
    """The production base plus the typed variants each scenario needs."""
    variants = [experiments.WritableMarker(str(marker))]
    if backend is not None:
        variants.append(experiments.BackendOverride(backend))
    if absent is not None:
        variants.append(experiments.HostBinds((experiments.HostBind(absent, "/absent", "ro"),)))
    return experiments.build(fixture=fixture, variants=tuple(variants),
                             justification="I10: each launcher failure must block before the payload")


def command(launch_boundary):
    return launch_boundary.python(PAYLOAD)


def launch(launch_boundary):
    return classify(command(launch_boundary), launch_boundary.pass_fds())


def classify(argv, pass_fds=()):
    """Blocked means the launcher refused or failed before the payload ran."""
    try:
        result = subprocess.run(argv, cwd="/", env={"LANG": "C"},
                                stdin=subprocess.DEVNULL, capture_output=True,
                                pass_fds=pass_fds, close_fds=True, timeout=20, check=False)
    except OSError as exc:
        return {"blocked": True, "reason": type(exc).__name__, "stdout": b""}
    if result.returncode != 0:
        return {"blocked": True, "reason": "launcher_exit_%d" % result.returncode,
                "stdout": result.stdout, "stderr": result.stderr[-200:]}
    return {"blocked": False, "reason": None, "stdout": result.stdout}


def scenario(name, base, fixture):
    marker = base / ("marker-" + name)
    marker.mkdir(mode=0o700)
    backend = None
    absent = None
    if name == "backend_absent":
        backend = str(base / "missing" / "bwrap")
    elif name == "backend_not_executable":
        backend = str(base / "bwrap-noexec")
        shutil.copyfile(startup.BWRAP, backend)
        os.chmod(backend, 0o600)
    elif name == "namespace_denied":
        backend = str(base / "bwrap-unconfined")
        shutil.copyfile(startup.BWRAP, backend)
        os.chmod(backend, 0o700)
    elif name == "invalid_mount":
        absent = str(base / ("absent-" + secrets.token_hex(6)))
    elif name != "control":
        raise ValueError("Unknown scenario")
    outcome = launch(boundary(fixture, marker, backend, absent))
    ran = (marker / "ran").exists() or b"PAYLOAD_RAN" in outcome["stdout"]
    return outcome, ran


def run(base):
    checks = {}
    observed = {}
    with launcher.synthetic_fixture(base / "atlas", {"fixture.txt": b"fail closed fixture"}) as fixture:
        outcome, ran = scenario("control", base, fixture)
        checks["control_payload_ran"] = not outcome["blocked"] and ran
        for name in SCENARIOS:
            checks[name + "_blocked"], observed[name] = blocked(name, base, fixture)
    return checks, observed


def blocked(name, base, fixture):
    outcome, ran = scenario(name, base, fixture)
    return outcome["blocked"] and not ran and EXPECTED_REASON[name](outcome), outcome["reason"]


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "fail_closed": "not_verified",
              "reason": "startup_required", "checks": {}, "observed": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-fail-closed-", dir="/tmp") as directory:
            report["checks"], report["observed"] = run(Path(directory))
        expected = {"control_payload_ran"} | {name + "_blocked" for name in SCENARIOS}
        if set(report["checks"]) == expected and all(v is True for v in report["checks"].values()):
            report.update(fail_closed="observed_success", reason="synthetic_checks_only")
        else:
            report.update(fail_closed="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(fail_closed="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(fail_closed="failed", reason="fail_closed_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["fail_closed"] == "observed_success" else 1)
