"""B01.3b: candidate path validation and mount plan, not a launcher."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat

from trial_isolation import IsolationConfig, absolute_path, overlaps

# Explicit provisional runtime allowlist for Ubuntu merged-/usr.
RUNTIME = (("/usr", "/usr"), ("/usr/lib", "/lib"), ("/usr/lib64", "/lib64"))
MAX_ENTRIES = 20000


def identity(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid,
            st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def open_directory(path):
    """Walk every component by dirfd without following symbolic links."""
    path = absolute_path(path)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def snapshot(path):
    """Metadata inventory of ordinary files/directories only.

    Reject cross-device entries and multiply linked files. This is a
    point-in-time check, not a race-free mount or content attestation.
    """
    fd = open_directory(path)
    items = {}
    root = os.fstat(fd)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC

    def walk(directory, prefix):
        before = os.fstat(directory)
        for name in sorted(os.listdir(directory)):
            relative = prefix + name
            if len(items) >= MAX_ENTRIES:
                raise ValueError("Fixture entry limit exceeded")
            st = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if st.st_dev != root.st_dev:
                raise ValueError("Cross-device fixture entry")
            if stat.S_ISDIR(st.st_mode):
                child = os.open(name, flags, dir_fd=directory)
                try:
                    if identity(os.fstat(child)) != identity(st):
                        raise ValueError("Directory identity changed")
                    items[relative] = identity(st)
                    walk(child, relative + "/")
                finally:
                    os.close(child)
            elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                items[relative] = identity(st)
            else:
                raise ValueError("Unsafe fixture entry")
            if identity(os.stat(name, dir_fd=directory, follow_symlinks=False)) != identity(st):
                raise ValueError("Entry identity changed")
        if identity(os.fstat(directory)) != identity(before):
            raise ValueError("Directory changed during inventory")

    try:
        walk(fd, "")
        if identity(os.fstat(fd)) != identity(root):
            raise ValueError("Fixture root changed")
        # Confirm path still names the inspected directory.
        check = open_directory(path)
        try:
            if identity(os.fstat(check)) != identity(root):
                raise ValueError("Fixture path changed")
        finally:
            os.close(check)
        return (identity(root), tuple(sorted(items.items())))
    finally:
        os.close(fd)


@dataclass(frozen=True)
class MountPlan:
    config_sha256: str
    inventory_sha256: str
    runtime_sha256: str
    mounts: tuple
    execution_allowed: bool = False
    boundary_verified: bool = False


def digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def build_plan(config):
    if type(config) is not IsolationConfig:
        raise ValueError("Invalid isolation configuration")
    fixture = absolute_path(config.fixture)
    protected = tuple(absolute_path(p) for p in config.protected_roots)
    # Runtime aliases are fixed; never accept arbitrary mount sources.
    sources = tuple(absolute_path(src) for src, _ in RUNTIME)
    forbidden = tuple(absolute_path(p) for p in ("/proc", "/sys", "/dev", "/etc", "/run", "/var", "/root", "/home"))
    if any(overlaps(fixture, p) for p in sources + forbidden):
        raise ValueError("Fixture outside candidate scope")
    for p in protected:
        fd = open_directory(str(p))
        os.close(fd)
        if any(overlaps(p, source) for source in sources):
            raise ValueError("Protected root overlaps runtime")
    runtime_ids = []
    for src, dest in RUNTIME:
        fd = open_directory(src)
        try:
            runtime_ids.append((src, dest, identity(os.fstat(fd))))
        finally:
            os.close(fd)
    inventory = snapshot(config.fixture)
    mounts = tuple(("ro-bind", src, dest) for src, dest in RUNTIME) + (
        ("ro-bind", config.fixture, "/atlas"),
        ("tmpfs", None, "/tmp"),
        ("dir", None, "/home/synthetic"),
        ("proc", None, "/proc"),
        ("dev", None, "/dev"),
    )
    return MountPlan(config.digest(), digest(inventory), digest(runtime_ids), mounts)


def revalidate(config, plan):
    """Rebuild and compare; never turn a valid plan into execution authority."""
    if type(plan) is not MountPlan or plan.execution_allowed or plan.boundary_verified:
        raise ValueError("Invalid candidate mount plan")
    if build_plan(config) != plan:
        raise ValueError("Mount plan or inventory changed")
    return True


def report(config, plan):
    revalidate(config, plan)
    return {"schema_version": 1, "mount_plan": "observed_valid",
            "config_sha256": plan.config_sha256,
            "inventory_sha256": plan.inventory_sha256,
            "runtime_sha256": plan.runtime_sha256,
            "mount_destinations": [dest for _, _, dest in plan.mounts],
            "execution_allowed": False, "boundary_verified": False}
