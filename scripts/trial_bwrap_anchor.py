"""B01.4a: anchored fixture inspection, not a production mount authorization."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import stat

from trial_bwrap_mounts import open_directory, identity, MAX_ENTRIES

MAX_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 64


def mount_id(fd):
    """Linux mount identity, including distinct mounts on the same device."""
    lines = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
    values = [line.split(":", 1)[1].strip() for line in lines if line.startswith("mnt_id:")]
    if len(values) != 1 or not values[0].isdigit() or int(values[0]) <= 0:
        raise ValueError("Mount identity unavailable")
    return int(values[0])


def inspect_fd(root):
    root_stat = os.fstat(root)
    root_mount = mount_id(root)
    entries = {}
    total = 0

    def walk(fd, prefix, depth):
        nonlocal total
        if depth > MAX_DEPTH:
            raise ValueError("Fixture depth exceeded")
        before = os.fstat(fd)
        for name in sorted(os.listdir(fd)):
            if len(entries) >= MAX_ENTRIES:
                raise ValueError("Fixture entry limit exceeded")
            path = prefix + name
            initial = os.stat(name, dir_fd=fd, follow_symlinks=False)
            directory = stat.S_ISDIR(initial.st_mode)
            if not directory and not (stat.S_ISREG(initial.st_mode) and initial.st_nlink == 1):
                raise ValueError("Unsafe fixture entry")
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
            if directory:
                flags |= os.O_DIRECTORY
            child = os.open(name, flags, dir_fd=fd)
            try:
                current = os.fstat(child)
                if (identity(current) != identity(initial) or current.st_dev != root_stat.st_dev
                        or mount_id(child) != root_mount):
                    raise ValueError("Fixture identity or mount changed")
                if current.st_uid != os.getuid() or current.st_mode & 0o022:
                    raise ValueError("Unsafe fixture ownership or mode")
                if directory:
                    entries[path] = (identity(current), None)
                    walk(child, path + "/", depth+1)
                else:
                    digest = hashlib.sha256()
                    size = 0
                    while chunk := os.read(child, 65536):
                        size += len(chunk)
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise ValueError("Fixture byte limit exceeded")
                        digest.update(chunk)
                    if size != current.st_size:
                        raise ValueError("File size changed")
                    entries[path] = (identity(current), digest.hexdigest())
                if (identity(os.fstat(child)) != identity(initial)
                        or identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != identity(initial)):
                    raise ValueError("Fixture entry changed")
            finally:
                os.close(child)
        if identity(os.fstat(fd)) != identity(before):
            raise ValueError("Fixture directory changed")

    if (not stat.S_ISDIR(root_stat.st_mode) or root_stat.st_uid != os.getuid()
            or root_stat.st_mode & 0o077):
        raise ValueError("Private fixture root required")
    walk(root, "", 0)
    if identity(os.fstat(root)) != identity(root_stat):
        raise ValueError("Fixture root changed")
    return (root_mount, identity(root_stat), tuple(sorted(entries.items())))


@contextmanager
def anchor(path):
    """Hold the inspected root descriptor until the caller leaves scope."""
    fd = open_directory(path)
    try:
        # Reject a separately mounted fixture root, even on the same device.
        parent = open_directory(str(Path(path).parent))
        try:
            if mount_id(parent) != mount_id(fd):
                raise ValueError("Fixture root is a separate mount")
        finally:
            os.close(parent)
        baseline = inspect_fd(fd)
        yield fd, baseline
    finally:
        os.close(fd)


def revalidate(path, fd, baseline):
    current = open_directory(path)
    try:
        if mount_id(current) != mount_id(fd) or identity(os.fstat(current)) != identity(os.fstat(fd)):
            raise ValueError("Fixture path replaced")
        if inspect_fd(fd) != baseline:
            raise ValueError("Fixture content or identity changed")
    finally:
        os.close(current)
    return True
