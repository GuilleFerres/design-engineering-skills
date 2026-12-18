"""B01.5.2: sealed delivery of the agent executable (RUNNER-BOUNDARY.md 5.2).

delivered() copies the executable into a memfd, seals it (write, grow,
shrink, seal), reads the seals back, hashes the sealed copy, and compares
that hash, the size and the dynamic dependencies with a manifest pinned per
agent version. Any failure raises DeliveryError and nothing is launched:
there is no fallback to an unsealed descriptor, and no copy is reused
between launches (one agent at a time, the memfd closes on exit).

Bubblewrap cannot execute the memfd itself on this host (AppArmor, see
RUNNER-BOUNDARY.md 9), so the launcher has Bubblewrap copy it with --file
and the sandbox recomputes the SHA-256 of that copy right before exec.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import threading

import trial_bwrap_launcher as launcher

MANIFEST = Path(__file__).with_name("agent_manifest.json")
SEALS = {"write": fcntl.F_SEAL_WRITE, "grow": fcntl.F_SEAL_GROW,
         "shrink": fcntl.F_SEAL_SHRINK, "seal": fcntl.F_SEAL_SEAL}
CHUNK = 1 << 20
F_SEAL_FUTURE_WRITE = 0x0010  # not exported by Python's fcntl
PAGE = launcher.PAGE
_HEX = frozenset("0123456789abcdef")
_LOCK = threading.Lock()  # MAX_CONCURRENT_AGENTS = 1


class DeliveryError(Exception):
    """The executable could not be sealed, verified or delivered: block the launch."""


page_aligned = launcher.page_aligned


def _digest(read):
    h, offset = hashlib.sha256(), 0
    while chunk := read(offset):
        h.update(chunk)
        offset += len(chunk)
    return h.hexdigest(), offset


def _sha256_file(path):
    try:
        with open(path, "rb") as f:
            return _digest(lambda off: f.read(CHUNK))[0]
    except OSError:
        raise DeliveryError(f"Cannot read dependency {path}") from None


def verify_seals(fd):
    """All four seals must be present on the descriptor, or the launch is blocked."""
    try:
        have = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
    except OSError:
        raise DeliveryError("Executable descriptor is not a sealed memfd") from None
    missing = [name for name, seal in SEALS.items() if not have & seal]
    if missing:
        raise DeliveryError("Executable memfd lacks seals: " + ", ".join(missing))


def active_seal_checks(fd):
    """Try to write, grow, shrink and re-seal; True means the attempt was refused.

    Harmless on a sealed copy; on an unsealed control it changes that control.
    """
    size = os.fstat(fd).st_size

    def refused(action):
        try:
            action()
        except PermissionError:
            return True
        return False
    return {"write": refused(lambda: os.pwrite(fd, b"x", 0)),
            "grow": refused(lambda: os.ftruncate(fd, size + PAGE)),
            "shrink": refused(lambda: os.ftruncate(fd, max(size - 1, 0))),
            "seal": refused(lambda: fcntl.fcntl(fd, fcntl.F_ADD_SEALS, F_SEAL_FUTURE_WRITE))}


def _no_duplicates(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate key in the agent manifest")
    return dict(pairs)


def load_manifest(path=MANIFEST):
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    except (OSError, ValueError):
        raise DeliveryError("Agent manifest is missing or unreadable") from None
    return manifest


def _entry(manifest, version):
    if (type(manifest) is not dict or type(manifest.get("schema_version")) is not int
            or manifest["schema_version"] != 1 or type(manifest.get("agents")) is not dict):
        raise DeliveryError("Invalid agent manifest")
    for known, entry in manifest["agents"].items():
        try:
            launcher._check_executable_fields(3, entry["sha256"], entry["size"], known)
            deps = entry["dependencies"]
            ok = type(deps) is dict and all(
                type(k) is str and k.startswith("/") and type(v) is str and len(v) == 64
                and set(v) <= _HEX for k, v in deps.items())
        except (ValueError, KeyError, TypeError):
            ok = False
        if not ok:
            raise DeliveryError("Invalid agent manifest entry")
    if version not in manifest["agents"]:
        raise DeliveryError(f"Agent version {version!r} is not in the manifest")
    return manifest["agents"][version]


def _lock_path():
    """One fixed per-user location, never derived from TMPDIR (which a caller controls)."""
    runtime = Path(f"/run/user/{os.getuid()}")
    try:
        info = runtime.stat()
        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0:
            return runtime / "des-agent-delivery.lock"
    except OSError:
        pass
    return Path("/tmp") / f"des-agent-delivery-{os.getuid()}.lock"


def _process_lock():
    """An advisory flock shared by every runner process of this user (one agent at a time)."""
    path = _lock_path()
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    except OSError:
        raise DeliveryError("Cannot open the delivery lock") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise DeliveryError("The delivery lock is not a private regular file")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DeliveryError("Another agent delivery is active in another process") from None
        return fd
    except BaseException:
        os.close(fd)
        raise


def _open_regular(path):
    try:
        fd = os.open(os.path.realpath(path), os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)  # a FIFO must not block
    except OSError:
        raise DeliveryError("Cannot open the agent executable") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise DeliveryError("The agent executable is not a regular file")
        if not 0 < info.st_size <= launcher.MAX_AGENT_BYTES:
            raise DeliveryError("The agent executable size is outside the allowed range")
        return fd, info.st_size
    except BaseException:
        os.close(fd)
        raise


def _copy_sealed(source, size):
    memfd = os.memfd_create("des-agent", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        copied = 0
        while chunk := os.read(source, CHUNK):
            view = memoryview(chunk)
            while view:
                view = view[os.write(memfd, view):]
            copied += len(chunk)
            if copied > launcher.MAX_AGENT_BYTES:
                raise DeliveryError("The agent executable grew beyond the allowed size")
        fcntl.fcntl(memfd, fcntl.F_ADD_SEALS, sum(SEALS.values()))
        verify_seals(memfd)
        os.lseek(memfd, 0, os.SEEK_SET)
        return memfd, copied
    except BaseException:
        os.close(memfd)
        raise


@contextmanager
def delivered(path, version, *, manifest=None):
    """Yield an AgentExecutable backed by a sealed, verified memfd; close it on exit."""
    if not _LOCK.acquire(blocking=False):
        raise DeliveryError("Another agent delivery is active")
    memfd = lock_fd = None
    try:
        lock_fd = _process_lock()
        entry = _entry(load_manifest() if manifest is None else manifest, version)
        source, size = _open_regular(path)
        try:
            memfd, copied = _copy_sealed(source, size)
        finally:
            os.close(source)
        digest, hashed = _digest(lambda off: os.pread(memfd, CHUNK, off))
        if hashed != copied or hashed != entry["size"] or digest != entry["sha256"]:
            raise DeliveryError("The sealed copy does not match the manifest")
        for dependency, expected in sorted(entry["dependencies"].items()):
            if _sha256_file(dependency) != expected:
                raise DeliveryError(f"Dependency {dependency} does not match the manifest")
        executable = launcher._mint_executable(memfd, digest, hashed, version)
        try:
            yield executable
        finally:
            launcher._retire_executable(executable)
    finally:
        if memfd is not None:
            os.close(memfd)
        if lock_fd is not None:
            os.close(lock_fd)
        _LOCK.release()
