"""B01.2a: fixed offline Bubblewrap startup probe, not an agent launcher."""
import os
import subprocess
import sys
from pathlib import Path

BWRAP = "/usr/bin/bwrap"
EXPECTED = b"SANDBOX_OK\n"


def probe_command():
    return [BWRAP, "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/lib64", "/lib64",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--clearenv", "--chdir", "/", "--", "/usr/bin/echo", "SANDBOX_OK"]


def startup_probe():
    """Only launch a fixed echo, never an arbitrary payload or Claude.

    This smoke test is not a capability attestation. The runtime mounts
    are provisional; full host-path validation and bounded capture belong
    to the next implementation step.
    """
    report = {"schema_version": 1, "startup": "not_verified",
              "reason": "unsupported_host", "boundary_verified": False,
              "execution_allowed": False}
    if sys.platform != "linux" or os.geteuid() == 0:
        return report
    if not Path(BWRAP).is_file() or not os.access(BWRAP, os.X_OK):
        report["reason"] = "backend_unavailable"
        return report
    try:
        result = subprocess.run(probe_command(), cwd="/", env={"LANG": "C"},
                                stdin=subprocess.DEVNULL, capture_output=True,
                                close_fds=True, timeout=10, check=False)
    except subprocess.TimeoutExpired:
        report.update(startup="failed", reason="startup_timeout")
    except OSError:
        report.update(startup="failed", reason="startup_os_error")
    else:
        if result.returncode == 0 and result.stdout == EXPECTED and not result.stderr:
            report.update(startup="observed_success", reason="fixed_echo_only")
        else:
            report.update(startup="failed", reason="startup_failed")
            if b"RTM_NEWADDR" in result.stderr and b"Operation not permitted" in result.stderr:
                report["reason"] = "loopback_permission_denied"
    return report


if __name__ == "__main__":
    import json
    report = startup_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["startup"] == "observed_success" else 1)
