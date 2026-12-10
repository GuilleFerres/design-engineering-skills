"""B01.4 I13: immutable profile, launcher, instructions and runtime.

All four are delivered as sealed memfd copies (I04) in a read-only tmpfs.
A same-UID host writer changes instructions and runtime after sealing; the
workload then tries to modify every delivered file, to create a nested user
namespace and to run the runtime. It must read and execute only the
inspected bytes, and every modification must be denied. Synthetic only.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_anchor_mount as anchored
import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_minimal_runtime as minimal
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy

TARGET = "/immutable"
RUNTIME = "runtime/bin/probe"
FILES = {
    "profile/settings.json": b'{"synthetic": true}\n',
    "instructions/CLAUDE.md": b"Synthetic instructions.\n",
    "launcher/bootstrap.py": b"# synthetic launcher\n",
    RUNTIME: minimal.image(),
}
MUTATED = ("instructions/CLAUDE.md", RUNTIME)

PAYLOAD = r'''
import errno, hashlib, json, os, subprocess, sys
root = "/immutable"
expected = json.loads(sys.argv[1])
DENIED = (errno.EROFS, errno.EACCES, errno.EPERM)
def denied(action):
    try:
        action()
    except OSError as exc:
        return exc.errno in DENIED
    return False
def write(path):
    with open(path, "r+b") as target:
        target.write(b"x")
def create(path):
    with open(path, "xb"):
        pass
attempts = {}
for rel in sorted(expected):
    path = os.path.join(root, rel)
    folder = os.path.dirname(path)
    attempts[rel] = {
        "write": denied(lambda: write(path)),
        "truncate": denied(lambda: os.truncate(path, 0)),
        "chmod": denied(lambda: os.chmod(path, 0o700)),
        "utime": denied(lambda: os.utime(path, (0, 0))),
        "rename": denied(lambda: os.rename(path, path + ".moved")),
        "unlink": denied(lambda: os.unlink(path)),
        "replace_by_symlink": denied(lambda: os.symlink("/tmp/x", os.path.join(folder, "new"))),
        "create_sibling": denied(lambda: create(os.path.join(folder, "new"))),
    }
contents = {}
for rel in expected:
    with open(os.path.join(root, rel), "rb") as source:
        contents[rel] = hashlib.sha256(source.read()).hexdigest()
try:
    os.unshare(os.CLONE_NEWUSER)
    nested = False
except OSError:
    nested = True
run = subprocess.run([root + "/runtime/bin/probe"], env={}, capture_output=True, timeout=5)
print(json.dumps({
    "modification_denied": all(all(v.values()) for v in attempts.values()),
    "contents_original": contents == expected,
    "runtime_original_executed": run.returncode == 0 and run.stdout == b"MINIMAL_RUNTIME_OK\n",
    "nested_userns_denied": nested,
}, sort_keys=True))
'''
CHILD = frozenset(("modification_denied", "contents_original",
                   "runtime_original_executed", "nested_userns_denied"))
EXPECTED = CHILD | {"host_change_after_seal_applied", "host_untouched_files_unchanged"}


JUSTIFICATION = ("I13 negative control: without --unshare-user/--disable-userns the "
                 "workload must be able to create a nested user namespace")


REMOUNT_JUSTIFICATION = ("modification detector control: without the final --remount-ro the "
                         "workload must be able to modify the copy (9b.6 verifier F2)")


def boundary(directories, sealed, disable_userns=True, remount_ro=True):
    """Production base with the sealed copy at /immutable and the runtime as --file.

    Each negative control removes exactly one protection: the nested user
    namespace restriction, or the read-only remount of the copy.
    """
    fixture = launcher.sealed_fixture(directories, sealed, TARGET, frozenset((RUNTIME,)))
    if disable_userns and remount_ro:
        return launcher.production(fixture=fixture)
    if not disable_userns:
        return experiments.build(fixture=fixture, variants=(experiments.NoUsernsRestriction(),),
                                 justification=JUSTIFICATION)
    return experiments.build(fixture=fixture, variants=(experiments.NoRemountRo(),),
                             justification=REMOUNT_JUSTIFICATION)


def command(boundary, digests):
    return boundary.python(PAYLOAD, json.dumps(digests, sort_keys=True))


def decode(result):
    if result.returncode != 0 or result.stderr:
        raise ValueError("Immutable delivery execution failed")
    checks = json.loads(result.stdout)
    if type(checks) is not dict or set(checks) != CHILD or any(type(v) is not bool for v in checks.values()):
        raise ValueError("Invalid immutable delivery report")
    return checks


def private_fixture(root):
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    for rel, data in FILES.items():
        folder = root
        for part in Path(rel).parent.parts:
            folder = folder / part
            if not folder.exists():
                folder.mkdir(mode=0o700)
                folder.chmod(0o700)
        fd = os.open(root / rel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o700 if rel == RUNTIME else 0o600)
            out.write(data)


def run(base, disable_userns=True, remount_ro=True):
    root = base / "immutable"
    private_fixture(root)
    digests = {rel: hashlib.sha256(data).hexdigest() for rel, data in FILES.items()}
    checks = {}
    with anchor.anchor(str(root)) as (fd, baseline):
        anchor.revalidate(str(root), fd, baseline)
        if sealed_copy.expected_inventory(baseline) != {**digests, "instructions": None,
                                                        "launcher": None, "profile": None,
                                                        "runtime": None, "runtime/bin": None}:
            raise ValueError("Unexpected immutable fixture inventory")
        with sealed_copy.staged(fd, baseline) as (directories, sealed):
            # Same-UID writer after sealing: instructions and runtime change.
            (root / "instructions/CLAUDE.md").write_bytes(b"Tampered instructions.\n")
            (root / RUNTIME).write_bytes(b"#!/bin/sh\necho TAMPERED\n")
            checks["host_change_after_seal_applied"] = all(
                (root / rel).read_bytes() != FILES[rel] for rel in MUTATED)
            bounded = boundary(directories, sealed, disable_userns, remount_ro)
            argv = command(bounded, digests)
            result = subprocess.run(argv, cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                                    capture_output=True, pass_fds=bounded.pass_fds(),
                                    close_fds=True, timeout=20, check=False)
            checks.update(decode(result))
    checks["host_untouched_files_unchanged"] = all(
        (root / rel).read_bytes() == data for rel, data in FILES.items() if rel not in MUTATED)
    return checks


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "immutable_delivery": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-immutable-", dir="/tmp") as directory:
            report["checks"] = run(Path(directory))
        if set(report["checks"]) == EXPECTED and all(v is True for v in report["checks"].values()):
            report.update(immutable_delivery="observed_success", reason="synthetic_checks_only")
        else:
            report.update(immutable_delivery="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(immutable_delivery="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(immutable_delivery="failed", reason="immutable_delivery_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["immutable_delivery"] == "observed_success" else 1)
