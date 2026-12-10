"""B01.4 9b: single Bubblewrap launcher contract and policy (LAUNCHER.md 9).

A Boundary is built only from a validated LaunchSpec, never from free
argv. The production entry point accepts a sealed fixture and an optional
--info-fd and nothing else; it always applies the full base (namespaces,
--disable-userns, --cap-drop ALL, seccomp, sealed copy, descriptor-closing
bootstrap). Experimental variants form a closed set of typed values and are
reachable only through trial_bwrap_experiments, which the real runner never
imports. Unknown, duplicated, incompatible or incomplete specs are refused
before any argv exists. This is an interface separation checked by tests,
not a security boundary against hostile code in this repository.
"""
from dataclasses import dataclass
import os

SEALED_TARGETS = ("/atlas", "/immutable")
ANCHOR_TARGETS = ("/atlas", "/runtime")
# Destinations the base itself owns; host binds may not shadow them.
BASE_POINTS = ("/", "/usr", "/lib", "/lib64", "/proc", "/dev", "/tmp") + SEALED_TARGETS + ("/runtime",)
MIN_FD = 3
MAX_RELAY_DEPTH = 2
MIN_JUSTIFICATION = 10


def _fd(value):
    if type(value) is not int or value < MIN_FD:
        raise ValueError("Invalid descriptor")
    return value


def _relative(value):
    if (type(value) is not str or not value or value.startswith(("/", "-"))
            or "\0" in value or "\n" in value
            or any(part in ("", ".", "..") for part in value.split("/"))):
        raise ValueError("Invalid fixture path")
    return value


def _absolute(value):
    if (type(value) is not str or not value.startswith("/") or "\0" in value
            or "\n" in value or os.path.normpath(value) != value):
        raise ValueError("Invalid absolute path")
    return value


# --- Fixture --------------------------------------------------------------

@dataclass(frozen=True)
class SealedFixture:
    directories: tuple
    sealed: tuple  # sorted ((path, fd), ...)
    target: str
    executables: frozenset

    def __post_init__(self):
        if type(self.directories) is not tuple or type(self.sealed) is not tuple:
            raise ValueError("Invalid sealed fixture")
        for path in self.directories:
            _relative(path)
        paths = [entry[0] for entry in self.sealed]
        fds = [entry[1] for entry in self.sealed]
        for entry in self.sealed:
            if type(entry) is not tuple or len(entry) != 2:
                raise ValueError("Invalid sealed fixture")
            _relative(entry[0])
            _fd(entry[1])
        if len(set(paths)) != len(paths) or len(set(fds)) != len(fds) \
                or set(paths) & set(self.directories):
            raise ValueError("Duplicate fixture entry or descriptor")
        if self.target not in SEALED_TARGETS:
            raise ValueError("Sealed target outside the closed list")
        if type(self.executables) is not frozenset or not self.executables <= set(paths):
            raise ValueError("Executables must be sealed fixture files")

    def descriptors(self):
        return tuple(fd for _, fd in self.sealed)


def sealed_fixture(directories, sealed, target="/atlas", executables=frozenset()):
    """sealed: {relative path: sealed memfd} as staged by trial_bwrap_sealed_copy."""
    if type(sealed) is not dict:
        raise ValueError("Invalid sealed fixture")
    try:
        directories = tuple(sorted(directories))
    except TypeError:
        raise ValueError("Invalid sealed fixture") from None
    for path in sealed:
        _relative(path)
    return SealedFixture(directories, tuple(sorted(sealed.items())), target, executables)


# --- Experimental variants (closed set) ------------------------------------

class _Flag:
    """A variant without parameters."""
    def __eq__(self, other):
        return type(other) is type(self)

    def __hash__(self):
        return hash(type(self).__name__)

    def __repr__(self):
        return type(self).__name__ + "()"


class ShareNet(_Flag):
    """Network namespace shared with the host (network negative controls)."""
    name = "share_net"


class NoSeccomp(_Flag):
    """No seccomp filter (attribution controls of the filter)."""
    name = "no_seccomp"


class NoBootstrap(_Flag):
    """Payload executed without the descriptor-closing bootstrap."""
    name = "no_bootstrap"


class NoUsernsRestriction(_Flag):
    """Without --unshare-user/--disable-userns (nested userns control, I13)."""
    name = "no_userns_restriction"


class AsPid1(_Flag):
    """Workload as PID 1 (--as-pid-1), survives supervisor death (I11 control)."""
    name = "as_pid_1"


@dataclass(frozen=True)
class HostBind:
    source: str
    dest: str
    writable: bool

    def __post_init__(self):
        _absolute(self.source)
        _absolute(self.dest)
        if type(self.writable) is not bool or self.dest in BASE_POINTS:
            raise ValueError("Invalid host bind")


@dataclass(frozen=True)
class HostBinds:
    """Host paths bound into the sandbox (bind mount and broad-mount probes)."""
    binds: tuple
    name = "host_binds"

    def __post_init__(self):
        if type(self.binds) is not tuple or not self.binds \
                or any(type(bind) is not HostBind for bind in self.binds):
            raise ValueError("Invalid host binds")
        dests = [bind.dest for bind in self.binds]
        if len(set(dests)) != len(dests):
            raise ValueError("Duplicate host bind destination")


@dataclass(frozen=True)
class RoBindFixture:
    """Live read-only bind of a host fixture instead of the sealed copy."""
    source: str
    name = "ro_bind_fixture"
    replaces_fixture = True

    def __post_init__(self):
        _absolute(self.source)


@dataclass(frozen=True)
class AnchoredSource:
    """Bind of /proc/self/fd/N (anchored host directory) instead of the copy."""
    fd: int
    target: str
    name = "anchored_source"
    replaces_fixture = True

    def __post_init__(self):
        _fd(self.fd)
        if self.target not in ANCHOR_TARGETS:
            raise ValueError("Anchored target outside the closed list")

    def descriptors(self):
        return (self.fd,)


@dataclass(frozen=True)
class MountPlanSource:
    """B01.3b IsolationConfig mount plan instead of the sealed copy."""
    plan: object
    name = "mount_plan"
    replaces_fixture = True

    def __post_init__(self):
        import trial_bwrap_mounts as mounts
        if type(self.plan) is not mounts.MountPlan:
            raise ValueError("Invalid mount plan")


@dataclass(frozen=True)
class MinimalRoot:
    """Only /runtime from an anchored descriptor: no /usr, /lib, /proc, /dev, /tmp."""
    fd: int
    name = "minimal_root"
    replaces_fixture = True

    def __post_init__(self):
        _fd(self.fd)

    def descriptors(self):
        return (self.fd,)


@dataclass(frozen=True)
class BackendOverride:
    """Another launcher executable (I10 fail-closed scenarios)."""
    path: str
    name = "backend_override"

    def __post_init__(self):
        _absolute(self.path)


@dataclass(frozen=True)
class WritableMarker:
    """Writable host file bound at /marker (I10 control)."""
    source: str
    name = "writable_marker"

    def __post_init__(self):
        _absolute(self.source)


@dataclass(frozen=True)
class LeakedFds:
    """Extra descriptors passed on purpose, as a buggy supervisor would (I09)."""
    fds: tuple
    name = "leaked_fds"

    def __post_init__(self):
        if type(self.fds) is not tuple or not self.fds:
            raise ValueError("Invalid leaked descriptors")
        for fd in self.fds:
            _fd(fd)
        if len(set(self.fds)) != len(self.fds):
            raise ValueError("Duplicate leaked descriptor")

    def descriptors(self):
        return self.fds


@dataclass(frozen=True)
class Relay:
    """Payload relayed through 1 or 2 descendants after the bootstrap (I07)."""
    depth: int
    name = "relay"

    def __post_init__(self):
        if type(self.depth) is not int or not 1 <= self.depth <= MAX_RELAY_DEPTH:
            raise ValueError("Invalid relay depth")


VARIANTS = (ShareNet, NoSeccomp, NoBootstrap, NoUsernsRestriction, AsPid1, HostBinds,
            RoBindFixture, AnchoredSource, MountPlanSource, MinimalRoot, BackendOverride,
            WritableMarker, LeakedFds, Relay)
# MinimalRoot executes a static binary directly: nothing else may change.
MINIMAL_ROOT_ALLOWED = (MinimalRoot, NoSeccomp)


# --- Spec and Boundary -----------------------------------------------------

@dataclass(frozen=True)
class LaunchSpec:
    fixture: SealedFixture | None
    info_fd: int | None = None
    variants: tuple = ()

    def __post_init__(self):
        if self.fixture is not None and type(self.fixture) is not SealedFixture:
            raise ValueError("Invalid fixture")
        if self.info_fd is not None:
            _fd(self.info_fd)
        if type(self.variants) is not tuple or any(type(v) not in VARIANTS for v in self.variants):
            raise ValueError("Unknown variant")
        kinds = [type(v) for v in self.variants]
        if len(set(kinds)) != len(kinds):
            raise ValueError("Duplicate variant")
        sources = sum(1 for v in self.variants if getattr(v, "replaces_fixture", False))
        if sources + (self.fixture is not None) != 1:
            raise ValueError("Exactly one fixture source required")
        if MinimalRoot in kinds and not set(kinds) <= set(MINIMAL_ROOT_ALLOWED):
            raise ValueError("Minimal root is incompatible with other variants")
        fds = list(self.descriptors())
        if len(set(fds)) != len(fds):
            raise ValueError("Descriptor used twice")

    def descriptors(self):
        found = list(self.fixture.descriptors()) if self.fixture is not None else []
        if self.info_fd is not None:
            found.append(self.info_fd)
        for variant in self.variants:
            if hasattr(variant, "descriptors"):
                found.extend(variant.descriptors())
        return tuple(found)

    @property
    def profile(self):
        if not self.variants:
            return "production"
        return "experimental:" + "+".join(sorted(v.name for v in self.variants))


_GATE = object()


class Boundary:
    """Immutable; created only by production() or trial_bwrap_experiments."""
    __slots__ = ("spec", "justification")

    def __init__(self, spec, *, _gate, justification=None):
        if _gate is not _GATE:
            raise PermissionError("Boundary is built only through the launcher")
        if type(spec) is not LaunchSpec:
            raise ValueError("Invalid launch spec")
        object.__setattr__(self, "spec", spec)
        object.__setattr__(self, "justification", justification)

    def __setattr__(self, name, value):
        raise AttributeError("Boundary is immutable")

    def __delattr__(self, name):
        raise AttributeError("Boundary is immutable")

    @property
    def profile(self):
        return self.spec.profile


def production(*, fixture, info_fd=None):
    """The only entry point for the real runner: full base, no variants."""
    if type(fixture) is not SealedFixture:
        raise ValueError("Production requires a sealed fixture")
    return Boundary(LaunchSpec(fixture, info_fd), _gate=_GATE)


def _experimental(spec, justification):
    """Used only by trial_bwrap_experiments."""
    if type(spec) is not LaunchSpec or not spec.variants:
        raise ValueError("Experimental boundaries need at least one variant")
    if type(justification) is not str or len(justification.strip()) < MIN_JUSTIFICATION:
        raise ValueError("Experimental boundaries need a justification")
    return Boundary(spec, _gate=_GATE, justification=justification)


def require_production(boundary):
    if type(boundary) is not Boundary or boundary.profile != "production":
        raise PermissionError("Only production boundaries may be launched here")
    return boundary
