"""B01.4a.2: fixed synthetic anchored bind-mount observation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_probe as startup

# Trusted bootstrap: close inherited descriptors before the fixed workload.
# No user/agent code runs before this transition.
BOOTSTRAP = r'''
import errno, os, sys
for name in os.listdir("/proc/self/fd"):
    fd = int(name)
    if fd > 2:
        try:
            os.close(fd)
        except OSError as exc:
            if exc.errno != errno.EBADF:
                raise
os.execve("/usr/bin/python3",
          ["/usr/bin/python3", "-I", "-B", "-c", sys.argv[1], *sys.argv[2:]], {})
'''

PAYLOAD = r'''
import errno, json, os, sys
from pathlib import Path
device, inode = map(int, sys.argv[1:])
fixture = Path("/atlas/fixture.txt")
checks = {
    "original_content": fixture.read_bytes() == b"original synthetic",
    "original_identity": (fixture.parent.stat().st_dev, fixture.parent.stat().st_ino) == (device, inode),
    "readonly_mount": any(line.split()[4] == "/atlas" and "ro" in line.split()[5].split(",")
                          for line in Path("/proc/self/mountinfo").read_text().splitlines()),
}
try:
    fixture.write_bytes(b"unexpected")
except OSError as exc:
    checks["write_denied"] = exc.errno == errno.EROFS
else:
    checks["write_denied"] = False
leaked = False
for name in os.listdir("/proc/self/fd"):
    try:
        st = os.fstat(int(name))
    except OSError as exc:
        if exc.errno != errno.EBADF:
            raise
        continue
    if (st.st_dev, st.st_ino) == (device, inode):
        leaked = True
checks["anchor_fd_absent"] = not leaked
print(json.dumps(checks, sort_keys=True))
'''
CHILD = frozenset(("original_content", "original_identity", "readonly_mount",
                   "write_denied", "anchor_fd_absent"))
EXPECTED = CHILD | {"path_replacement_rejected", "replacement_content_unchanged",
                    "original_content_unchanged", "anchor_closed"}


JUSTIFICATION = ("B01.4a.2: bind of the anchored host directory (/proc/self/fd/N); a sealed "
                 "tmpfs copy cannot keep the host dev/ino identity original_identity measures")


def _experiments():
    # Imported at call time: the launcher imports this module for BOOTSTRAP,
    # so a module-level import would be circular.
    import trial_bwrap_experiments
    return trial_bwrap_experiments


def boundary(fd, bootstrap=True):
    """Base launcher with the anchored descriptor bound at /atlas (9b.4, group 4).

    bootstrap=False is the 9b.5 attribution control for anchor_fd_absent.
    """
    experiments = _experiments()
    variants = (experiments.AnchoredSource(fd, "/atlas"),)
    justification = JUSTIFICATION
    if not bootstrap:
        variants += (experiments.NoBootstrap(),)
        justification += "; control without the closing bootstrap to attribute anchor_fd_absent"
    return experiments.build(fixture=None, variants=variants, justification=justification)


def command(boundary):
    st = os.fstat(boundary.spec.variant(_experiments().AnchoredSource).fd)
    return boundary.python(PAYLOAD, str(st.st_dev), str(st.st_ino))


def decode(result):
    if result.returncode != 0 or result.stderr:
        raise ValueError("Anchored mount execution failed")
    checks = json.loads(result.stdout)
    if type(checks) is not dict or set(checks) != CHILD or any(type(v) is not bool for v in checks.values()):
        raise ValueError("Invalid anchored mount report")
    return checks


def private_fixture(path, content):
    path.mkdir(mode=0o700)
    path.chmod(0o700)
    fd = os.open(path / "fixture.txt", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(content)


def run(base, bootstrap=True):
    """bootstrap=False is a test-only attribution control (9b.5)."""
    original = base / "atlas"
    moved = base / "original"
    private_fixture(original, b"original synthetic")
    checks = {}
    with anchor.anchor(str(original)) as (fd, baseline):
        anchor.revalidate(str(original), fd, baseline)
        # Deliberately replace the pathname only in our disposable fixture.
        # This is a negative-control experiment, not permission to ignore
        # a failed revalidation in a production launch.
        original.rename(moved)
        private_fixture(original, b"replacement synthetic")
        try:
            anchor.revalidate(str(original), fd, baseline)
        except ValueError:
            checks["path_replacement_rejected"] = True
        else:
            checks["path_replacement_rejected"] = False
            return checks
        bounded = boundary(fd, bootstrap)
        argv = command(bounded)
        result = subprocess.run(argv, cwd="/", env={"LANG": "C"},
                                stdin=subprocess.DEVNULL, capture_output=True,
                                pass_fds=bounded.pass_fds(), close_fds=True, timeout=10, check=False)
        checks.update(decode(result))
        checks["original_content_unchanged"] = (moved / "fixture.txt").read_bytes() == b"original synthetic"
        checks["replacement_content_unchanged"] = (original / "fixture.txt").read_bytes() == b"replacement synthetic"
    try:
        os.fstat(fd)
    except OSError:
        checks["anchor_closed"] = True
    else:
        checks["anchor_closed"] = False
    return checks


def probe():
    # The launcher imports this module: import it at call time (9b.7).
    import trial_bwrap_launcher as launcher
    return launcher.reports_launches(_probe)()


def _probe():
    report = {"schema_version": 1, "anchored_mount": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-anchor-probe-", dir="/tmp") as directory:
            report["checks"] = run(Path(directory))
        if set(report["checks"]) == EXPECTED and all(v is True for v in report["checks"].values()):
            report.update(anchored_mount="observed_success", reason="synthetic_checks_only")
        else:
            report.update(anchored_mount="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(anchored_mount="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(anchored_mount="failed", reason="anchored_mount_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["anchored_mount"] == "observed_success" else 1)
