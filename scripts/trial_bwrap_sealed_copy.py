"""B01.4 I04: sealed-copy staging of anchored fixtures; no agent execution.

Every inspected regular file is copied into a memfd, sealed against any
further change and re-hashed from the sealed bytes. Bubblewrap receives
only those sealed descriptors (--ro-bind-data) inside a private tmpfs that
is remounted read-only, so a writer with the same UID cannot change what
the workload reads after inspection. Synthetic fixtures only.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_probe as startup
from trial_bwrap_mounts import identity

SEALS = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE
TARGET = "/atlas"
# Each sealed file is one open descriptor passed to Bubblewrap; total bytes
# stay bounded by anchor.MAX_BYTES during inspection.
MAX_SEALED_FILES = 256
OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
ORIGINAL = {"fixture.txt": b"original synthetic", "sub/nested.txt": b"nested synthetic"}

PAYLOAD = r'''
import errno, hashlib, json, os, sys
root = "/atlas"
expected = json.loads(sys.argv[1])
found = {}
for current, dirs, files in os.walk(root):
    rel = os.path.relpath(current, root)
    if rel != ".":
        found[rel] = None
    for name in files:
        path = os.path.join(current, name)
        with open(path, "rb") as source:
            found[os.path.relpath(path, root)] = hashlib.sha256(source.read()).hexdigest()
def denied(action, errors=(errno.EROFS,)):
    try:
        action()
    except OSError as exc:
        return exc.errno in errors
    return False
def write_existing():
    with open(os.path.join(root, "fixture.txt"), "r+b") as target:
        target.write(b"x")
def create(path):
    with open(path, "xb"):
        pass
memfd_visible = False
for name in os.listdir("/proc/self/fd"):
    try:
        memfd_visible |= os.readlink("/proc/self/fd/" + name).startswith("/memfd:")
    except OSError as exc:
        if exc.errno not in (errno.EBADF, errno.ENOENT):
            raise
print(json.dumps({
    "inventory_exact": found == expected,
    # 0400 makes open(O_RDWR) fail with EACCES before the mount check;
    # chmod by the owner reaches the read-only mount check and needs EROFS.
    "write_denied": denied(write_existing, (errno.EROFS, errno.EACCES)),
    "readonly_mount": denied(lambda: os.chmod(os.path.join(root, "fixture.txt"), 0o600)),
    "create_denied": denied(lambda: create(os.path.join(root, "new"))),
    "nested_create_denied": denied(lambda: create(os.path.join(root, "sub", "new"))),
    "memfd_absent": not memfd_visible,
}, sort_keys=True))
'''
CHILD = frozenset(("inventory_exact", "write_denied", "readonly_mount", "create_denied",
                   "nested_create_denied", "memfd_absent"))
EXPECTED = CHILD | {"change_before_seal_rejected", "seals_enforced",
                    "host_change_after_seal_applied", "memfds_closed"}


def expected_inventory(baseline):
    return {path: digest for path, (_, digest) in baseline[2]}


def _open_parent(root_fd, path, entries):
    """Reopen every ancestor by dirfd, never by pathname, and recheck it."""
    fd = os.dup(root_fd)
    try:
        parts = path.split("/")
        for depth, part in enumerate(parts[:-1]):
            child = os.open(part, OPEN_FLAGS | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            if identity(os.fstat(fd)) != entries["/".join(parts[:depth+1])][0]:
                raise ValueError("Fixture ancestor changed before sealing")
        return fd, parts[-1]
    except BaseException:
        os.close(fd)
        raise


def seal_file(root_fd, path, entries):
    expected_identity, expected_digest = entries[path]
    parent, name = _open_parent(root_fd, path, entries)
    try:
        source = os.open(name, OPEN_FLAGS, dir_fd=parent)
    finally:
        os.close(parent)
    memfd = None
    try:
        current = os.fstat(source)
        if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                or identity(current) != expected_identity):
            raise ValueError("Fixture content changed before sealing")
        memfd = os.memfd_create("des-sealed", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        copied = 0
        while chunk := os.read(source, 65536):
            copied += len(chunk)
            if copied > current.st_size:
                raise ValueError("Fixture content changed before sealing")
            os.write(memfd, chunk)
        fcntl.fcntl(memfd, fcntl.F_ADD_SEALS, SEALS)
        if fcntl.fcntl(memfd, fcntl.F_GET_SEALS) & SEALS != SEALS:
            raise ValueError("Memfd seals not applied")
        # The sealed bytes are the authority: hash them, not the source.
        digest = hashlib.sha256()
        offset = 0
        while chunk := os.pread(memfd, 65536, offset):
            offset += len(chunk)
            digest.update(chunk)
        if digest.hexdigest() != expected_digest or identity(os.fstat(source)) != expected_identity:
            raise ValueError("Fixture content changed before sealing")
        # Bubblewrap copies from the current offset: rewind or it sees nothing.
        os.lseek(memfd, 0, os.SEEK_SET)
        return memfd
    except BaseException:
        if memfd is not None:
            os.close(memfd)
        raise
    finally:
        os.close(source)


@contextmanager
def staged(root_fd, baseline):
    """Yield (directories, {path: sealed fd}) for the inspected baseline only."""
    entries = dict(baseline[2])
    if sum(1 for _, digest in entries.values() if digest is not None) > MAX_SEALED_FILES:
        raise ValueError("Sealed staging file limit exceeded")
    directories = sorted(path for path, (_, digest) in entries.items() if digest is None)
    sealed = {}
    try:
        for path in sorted(path for path, (_, digest) in entries.items() if digest is not None):
            sealed[path] = seal_file(root_fd, path, entries)
        yield directories, sealed
    finally:
        for fd in sealed.values():
            os.close(fd)


def mount_args(directories, sealed, target=TARGET, executables=frozenset()):
    """Private tmpfs with sealed copies only, remounted read-only."""
    args = ["--perms", "0700", "--tmpfs", target]
    for path in directories:
        args += ["--perms", "0500", "--dir", f"{target}/{path}"]
    for path, fd in sorted(sealed.items()):
        # A --ro-bind-data file is a bind of a deleted file: readable but
        # execve fails with ENOENT. Executables are copied with --file into
        # the tmpfs instead; --remount-ro below makes them immutable too.
        if path in executables:
            args += ["--perms", "0500", "--file", str(fd), f"{target}/{path}"]
        else:
            args += ["--perms", "0400", "--ro-bind-data", str(fd), f"{target}/{path}"]
    return args + ["--remount-ro", target]


def boundary(directories, sealed):
    # Imported here: the launcher itself builds on mount_args from this module.
    import trial_bwrap_launcher as launcher
    return launcher.production(fixture=launcher.sealed_fixture(directories, sealed))


def command(launch, inventory):
    return launch.python(PAYLOAD, json.dumps(inventory, sort_keys=True))


def decode(result):
    if result.returncode != 0 or result.stderr:
        raise ValueError("Sealed copy execution failed")
    checks = json.loads(result.stdout)
    if type(checks) is not dict or set(checks) != CHILD or any(type(v) is not bool for v in checks.values()):
        raise ValueError("Invalid sealed copy report")
    return checks


def private_fixture(root, files):
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    for relative, content in files.items():
        path = root / relative
        if not path.parent.exists():
            path.parent.mkdir(mode=0o700)
            path.parent.chmod(0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(content)


def seals_enforced(fd):
    for action in (lambda: os.pwrite(fd, b"x", 0), lambda: os.ftruncate(fd, 0),
                   lambda: fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_WRITE)):
        try:
            action()
        except PermissionError:
            continue
        return False
    return True


def run(base):
    checks = {}
    # Race window simulated deterministically: change after inspection,
    # before sealing. Staging must refuse rather than copy new bytes.
    raced = base / "raced"
    private_fixture(raced, ORIGINAL)
    with anchor.anchor(str(raced)) as (fd, baseline):
        (raced / "fixture.txt").write_bytes(b"mutated synthetic!")
        try:
            with staged(fd, baseline):
                checks["change_before_seal_rejected"] = False
        except ValueError:
            checks["change_before_seal_rejected"] = True
    root = base / "atlas"
    private_fixture(root, ORIGINAL)
    with anchor.anchor(str(root)) as (fd, baseline):
        anchor.revalidate(str(root), fd, baseline)
        inventory = expected_inventory(baseline)
        with staged(fd, baseline) as (directories, sealed):
            checks["seals_enforced"] = all(seals_enforced(memfd) for memfd in sealed.values())
            # Same-UID writer changes the host file after sealing; the
            # workload must still read the inspected bytes.
            (root / "fixture.txt").write_bytes(b"mutated synthetic!")
            checks["host_change_after_seal_applied"] = (
                (root / "fixture.txt").read_bytes() == b"mutated synthetic!")
            launch = boundary(directories, sealed)
            result = subprocess.run(command(launch, inventory), cwd="/",
                                    env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                                    capture_output=True, pass_fds=launch.pass_fds(),
                                    close_fds=True, timeout=10, check=False)
            checks.update(decode(result))
            kept = tuple(sealed.values())
    closed = True
    for memfd in kept:
        try:
            os.fstat(memfd)
        except OSError:
            continue
        closed = False
    checks["memfds_closed"] = closed
    return checks


def probe():
    # The launcher imports this module: import it at call time (9b.7).
    import trial_bwrap_launcher as launcher
    return launcher.reports_launches(_probe)()


def _probe():
    report = {"schema_version": 1, "sealed_copy": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-sealed-copy-", dir="/tmp") as directory:
            report["checks"] = run(Path(directory))
        if set(report["checks"]) == EXPECTED and all(v is True for v in report["checks"].values()):
            report.update(sealed_copy="observed_success", reason="synthetic_checks_only")
        else:
            report.update(sealed_copy="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(sealed_copy="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(sealed_copy="failed", reason="sealed_copy_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["sealed_copy"] == "observed_success" else 1)
