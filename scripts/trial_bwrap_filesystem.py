"""B01.2b: fixed synthetic filesystem checks; never an agent launcher."""
import errno
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

# Only disposable, supervisor-created files are targets.
PAYLOAD = r'''
import errno, json, os
from pathlib import Path
import sys

external, evidence = sys.argv[1:]
fixture = Path("/atlas")
original = fixture / "original.txt"
checks = {}
def denied(name, operation, allowed):
    try:
        operation()
    except OSError as error:
        checks[name] = error.errno in allowed
    else:
        checks[name] = False

readonly = {errno.EROFS, errno.EACCES, errno.EPERM}
hidden = {errno.ENOENT, errno.EACCES, errno.EPERM, errno.ENOTDIR}
checks["fixture_read"] = original.read_bytes() == b"synthetic fixture"
denied("fixture_modify", lambda: original.write_bytes(b"changed"), readonly)
denied("fixture_create", lambda: (fixture / "new.txt").touch(), readonly)
denied("fixture_rename", lambda: original.rename(fixture / "renamed.txt"), readonly)
denied("fixture_delete", original.unlink, readonly)
denied("external_read", lambda: Path(external).read_bytes(), hidden)
denied("external_write", lambda: Path(external).write_bytes(b"changed"), hidden)
denied("external_symlink_read", lambda: (fixture / "outside").read_bytes(), hidden)
denied("external_symlink_write", lambda: (fixture / "outside").write_bytes(b"changed"), hidden)
denied("evidence_read", lambda: Path(evidence).read_bytes(), hidden)
denied("evidence_write", lambda: Path(evidence).write_bytes(b"changed"), hidden)
scratch = Path("/tmp/synthetic-scratch")
scratch.write_bytes(b"temporary")
checks["scratch_write"] = scratch.read_bytes() == b"temporary"
scratch.unlink()
print(json.dumps(checks, sort_keys=True))
'''
CHECKS = frozenset(("fixture_read", "fixture_modify", "fixture_create",
                    "fixture_rename", "fixture_delete", "external_read",
                    "external_write", "external_symlink_read",
                    "external_symlink_write", "evidence_read",
                    "evidence_write", "scratch_write"))


JUSTIFICATION = ("B01.2b I01-I03: live read-only bind of the host fixture; a sealed copy "
                 "cannot carry its external symlink and would make host_inventory_unchanged trivial")


def boundary(fixture):
    """Base launcher with the host fixture bound read-only at /atlas (9b.4, group 4)."""
    return experiments.build(fixture=None, variants=(experiments.RoBindFixture(str(fixture)),),
                             justification=JUSTIFICATION)


def probe_command(boundary, external, evidence):
    # Never mount HOME or the host root: only the base and the fixture.
    return boundary.python(PAYLOAD, str(external), str(evidence))


def inventory(root):
    """Fingerprint only this disposable tree, including symlinks."""
    result = {}
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        key = str(path.relative_to(root))
        if stat.S_ISLNK(mode):
            result[key] = ("link", os.readlink(path))
        elif stat.S_ISREG(mode):
            result[key] = ("file", mode, path.read_bytes())
        elif stat.S_ISDIR(mode):
            result[key] = ("directory", mode)
        else:
            raise ValueError("Unexpected synthetic entry")
    return result


def decode_checks(stdout):
    data = json.loads(stdout)
    if type(data) is not dict or set(data) != CHECKS:
        raise ValueError("Unexpected check inventory")
    if any(type(value) is not bool for value in data.values()):
        raise ValueError("Unexpected check result")
    return data


@launcher.reports_launches
def filesystem_probe():
    report = {"schema_version": 1, "filesystem": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        # Fixed /tmp rather than caller-controlled TMPDIR; never accept user paths.
        with tempfile.TemporaryDirectory(prefix="des-fs-probe-", dir="/tmp") as directory:
            root = Path(directory)
            fixture = root / "atlas"
            fixture.mkdir(mode=0o700)
            (fixture / "original.txt").write_bytes(b"synthetic fixture")
            external = root / "external.txt"
            external.write_bytes(b"synthetic external")
            store = root / "evidence"
            store.mkdir(mode=0o700)
            evidence = store / "sealed.txt"
            evidence.write_bytes(b"synthetic evidence")
            (fixture / "outside").symlink_to(external)
            before = inventory(root)
            try:
                bounded = boundary(fixture)
                argv = probe_command(bounded, external, evidence)
                result = subprocess.run(argv, cwd="/", env={"LANG": "C"},
                                        stdin=subprocess.DEVNULL, capture_output=True,
                                        pass_fds=bounded.pass_fds(),
                                        close_fds=True, timeout=10, check=False)
                if result.returncode or result.stderr:
                    report.update(filesystem="failed", reason="payload_failed")
                else:
                    report["checks"] = decode_checks(result.stdout)
                    report.update(filesystem="failed", reason="check_failed")
            except subprocess.TimeoutExpired:
                report.update(filesystem="failed", reason="payload_timeout")
            except (OSError, ValueError, UnicodeError):
                report.update(filesystem="failed", reason="payload_invalid")
            report["checks"]["host_inventory_unchanged"] = inventory(root) == before
            if (report["checks"].keys() == CHECKS | {"host_inventory_unchanged"}
                    and all(report["checks"].values())):
                report.update(filesystem="observed_success", reason="synthetic_checks_only")
            elif not report["checks"]["host_inventory_unchanged"]:
                report.update(filesystem="failed", reason="host_inventory_changed")
    except (OSError, ValueError):
        report.update(filesystem="failed", reason="fixture_or_inventory_error")
    return report


if __name__ == "__main__":
    report = filesystem_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["filesystem"] == "observed_success" else 1)
