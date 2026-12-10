"""B01.4b.1: minimal synthetic runtime inventory, not agent authorization."""
import hashlib
import os
from pathlib import Path
import stat
from contextlib import contextmanager

import trial_bwrap_anchor as anchor

# Fixed synthetic runtime; dependencies must be enumerated explicitly later.
ALLOWLIST = ("bin/probe",)
PROBE_BYTES = b"synthetic runtime probe\n"


def manifest(fd):
    _, _, entries = anchor.inspect_fd(fd)
    files = {}
    directories = set()
    for path, (identity, digest) in entries:
        mode = identity[2]
        if stat.S_ISDIR(mode):
            directories.add(path)
        else:
            if mode & 0o7000:
                raise ValueError("Special runtime mode")
            files[path] = (digest, mode & 0o777)
    if set(files) != set(ALLOWLIST) or directories != {"bin"}:
        raise ValueError("Unexpected runtime inventory")
    return tuple(sorted(files.items()))


def expected_manifest():
    return (("bin/probe", (hashlib.sha256(PROBE_BYTES).hexdigest(), 0o500)),)


def prepare(root):
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    directory = root / "bin"
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    fd = os.open(directory / "probe", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(PROBE_BYTES)
        stream.flush()
        os.fchmod(stream.fileno(), 0o500)


@contextmanager
def validated(root):
    with anchor.anchor(str(root)) as (fd, baseline):
        if manifest(fd) != expected_manifest():
            raise ValueError("Runtime integrity mismatch")
        anchor.revalidate(str(root), fd, baseline)
        yield fd, baseline


def verify(root, fd, baseline):
    anchor.revalidate(str(root), fd, baseline)
    if manifest(fd) != expected_manifest():
        raise ValueError("Runtime integrity mismatch")
    return {"runtime": "observed_valid", "files": len(ALLOWLIST),
            "execution_allowed": False, "boundary_verified": False}
