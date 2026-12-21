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

Reports record which launches happened (9b.7): python() and runtime() build
the argv each probe launches right away, so inside recording() they append
the profile and digest of the Boundary that built it. That is the Boundary
actually executed even when a wrapper swaps it (descendants relays argv from
a Relay boundary while passing the original descriptors). The record is a
passive copy; it never feeds back into argv, descriptors or digest.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import fcntl
import functools
import hashlib
import json
import os
import re
import resource
import secrets
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import trial_bwrap_anchor as anchor
import trial_bwrap_anchor_mount as anchored
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy
import trial_bwrap_seccomp as seccomp

SEALED_TARGETS = ("/atlas", "/immutable")
ANCHOR_TARGETS = ("/atlas", "/runtime")
BIND_MODES = {"ro": "--ro-bind", "rw": "--bind", "dev": "--dev-bind"}
NAMESPACES = ("--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session")
USERNS_RESTRICTION = ("--unshare-user", "--disable-userns")
PYTHON = "/usr/bin/python3"
# Mount kinds a B01.3b plan may contain (trial_bwrap_mounts.build_plan).
PLAN_KINDS = ("ro-bind", "tmpfs", "dir", "proc", "dev")
RUNTIME = "/runtime"
MIN_FD = 3
MAX_RELAY_DEPTH = 2
MIN_JUSTIFICATION = 10
# I07 relay (Relay variant): at depth 0 it execs the payload; otherwise it
# starts another relay one level down with every descriptor it holds and
# forwards the exit status. It reads its own code from /proc/self/cmdline,
# where it is argv[4] after the bootstrap's exec ("python3 -I -B -c RELAY").
RELAY = r'''
import os, subprocess, sys
depth, code, args = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
if depth == 0:
    os.execv("/usr/bin/python3", ["/usr/bin/python3", "-I", "-B", "-c", code, *args])
relay = open("/proc/self/cmdline", "rb").read().split(b"\0")[4].decode()
# close_fds=False: the descendant inherits everything this process holds.
result = subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", relay, str(depth - 1), code, *args],
                        close_fds=False)
sys.exit(result.returncode)
'''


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


@contextmanager
def synthetic_fixture(root, files):
    """Create a private synthetic fixture at root, inspect it and seal it.

    For probes whose property does not involve the fixture: the production
    base always mounts one. Yields a SealedFixture; descriptors close after.
    """
    sealed_copy.private_fixture(root, files)
    with anchor.anchor(str(root)) as (fd, baseline), \
            sealed_copy.staged(fd, baseline) as (directories, sealed):
        yield sealed_fixture(directories, sealed)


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


class NoRemountRo(_Flag):
    """Sealed fixture without the final --remount-ro (modification detector control)."""
    name = "no_remount_ro"


class AsPid1(_Flag):
    """Workload as PID 1 (--as-pid-1), survives supervisor death (I11 control)."""
    name = "as_pid_1"


@dataclass(frozen=True)
class HostBind:
    """Experimental only, so it may shadow base points (that is its purpose)."""
    source: str
    dest: str
    mode: str

    def __post_init__(self):
        _absolute(self.source)
        _absolute(self.dest)
        if self.mode not in BIND_MODES or self.dest == "/":
            raise ValueError("Invalid host bind")

    def args(self):
        return [BIND_MODES[self.mode], self.source, self.dest]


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
class ExtraTmpfs:
    """A tmpfs at a point outside the mount policy (assessor control, I14)."""
    dest: str
    name = "extra_tmpfs"

    def __post_init__(self):
        _absolute(self.dest)
        if self.dest == "/":
            raise ValueError("Invalid tmpfs destination")


@dataclass(frozen=True)
class SealedFileOverride:
    """One sealed file replaced by a host file bind (assessor control, I14)."""
    path: str
    source: str
    name = "sealed_file_override"

    def __post_init__(self):
        _relative(self.path)
        _absolute(self.source)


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
            ExtraTmpfs, SealedFileOverride, RoBindFixture, AnchoredSource, MountPlanSource,
            MinimalRoot, BackendOverride, WritableMarker, LeakedFds, Relay, NoRemountRo)
# MinimalRoot executes a static binary directly: nothing else may change,
# except the filter attribution control and one extra mount point, which the
# root inventory negative control of active_runtime needs (9b.4).
MINIMAL_ROOT_ALLOWED = (MinimalRoot, NoSeccomp, ExtraTmpfs)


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
        if self.variant(NoRemountRo) is not None and self.fixture is None:
            raise ValueError("NoRemountRo needs a sealed fixture")
        override = self.variant(SealedFileOverride)
        if override is not None and (self.fixture is None
                                     or override.path not in dict(self.fixture.sealed)):
            raise ValueError("Override names no sealed fixture file")

    def variant(self, kind):
        for variant in self.variants:
            if type(variant) is kind:
                return variant
        return None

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

    @property
    def seccomp_applied(self):
        return self.spec.variant(NoSeccomp) is None

    @property
    def args(self):
        """Every Bubblewrap argument before "--", derived from the spec only."""
        return tuple(_derive(self.spec))

    def digest(self):
        # The seccomp program travels by descriptor, so hash its bytes too.
        program = seccomp.digest() if self.seccomp_applied else None
        return hashlib.sha256(json.dumps([self.profile, list(self.args), program]).encode()).hexdigest()

    def pass_fds(self):
        """Descriptors the launch must pass; rewinds the filter Bubblewrap reads."""
        if self.spec.fixture is not None:
            _check_sealed(self.spec.fixture)
        fds = self.spec.descriptors()
        return fds + ((seccomp.rewind(),) if self.seccomp_applied else ())

    def python(self, code, *args):
        """Full argv running Python code, behind the closing bootstrap.

        With Relay(depth), the relay runs after the bootstrap (D6), so every
        intermediate process also starts with descriptors above 2 closed.
        """
        if self.spec.variant(MinimalRoot) is not None:
            raise ValueError("Minimal root has no Python runtime")
        if any(type(arg) is not str for arg in (code, *args)):
            raise ValueError("Payload arguments must be strings")
        start = [] if self.spec.variant(NoBootstrap) is not None else [anchored.BOOTSTRAP]
        relay = self.spec.variant(Relay)
        if relay is not None:
            start += [RELAY, str(relay.depth)]
        return self._launched(list(self.args) + ["--", PYTHON, "-I", "-B", "-c", *start, code, *args])

    def runtime(self, path):
        """Full argv executing a static binary from the minimal root."""
        if self.spec.variant(MinimalRoot) is None:
            raise ValueError("Only the minimal root executes runtime binaries")
        _absolute(path)
        if not path.startswith(RUNTIME + "/"):
            raise ValueError("Runtime binary outside /runtime")
        return self._launched(list(self.args) + ["--", path])

    def _launched(self, argv):
        """Every probe launches the argv it builds at once: record it (9b.7)."""
        if _RECORDERS:
            _record({"profile": self.profile, "digest": self.digest()})
        return argv


# --- Launch record (9b.7) --------------------------------------------------
# Each active recording() is an (entries, state) pair; empty outside them.
_RECORDERS = []
_HEX = frozenset("0123456789abcdef")


def _record(entry):
    for entries, _ in _RECORDERS:
        if entry not in entries:
            entries.append(dict(entry))


@contextmanager
def _recorder():
    pair = ([], {})
    _RECORDERS.append(pair)
    try:
        yield pair
    finally:
        for index, active in enumerate(_RECORDERS):
            if active is pair:
                del _RECORDERS[index]
                break


@contextmanager
def recording():
    """Yields the list of {"profile", "digest"} launched inside the block.

    Identical pairs appear once, in first-seen order; nested recordings all
    see the launch. Outside any recording nothing is kept.
    """
    with _recorder() as (entries, _):
        yield entries


def _valid_profile(profile):
    if profile in ("production", "agent:preflight"):
        return True
    if type(profile) is not str or not profile.startswith("experimental:"):
        return False
    names = profile[len("experimental:"):].split("+")
    known = {kind.name for kind in VARIANTS}
    return names == sorted(set(names)) and set(names) <= known


def adopt(entries):
    """Merge launches a child process recorded and printed to its parent.

    Only well-formed {"profile", "digest"} pairs with a closed profile name
    are accepted; anything else raises before any entry is recorded.
    """
    if type(entries) is not list:
        raise ValueError("Invalid launch record")
    for entry in entries:
        if (type(entry) is not dict or set(entry) != {"profile", "digest"}
                or not _valid_profile(entry["profile"]) or type(entry["digest"]) is not str
                or len(entry["digest"]) != 64 or not set(entry["digest"]) <= _HEX):
            raise ValueError("Invalid launch record")
    for entry in entries:
        _record(entry)


def unavailable(reason):
    """A child launched but its record could not be read: the report says so."""
    if type(reason) is not str or not reason:
        raise ValueError("Invalid reason")
    for _, state in _RECORDERS:
        state.setdefault("unavailable", reason)


def reports_launches(probe):
    """Adds "launches" (or null plus "launches_unavailable") to a probe report."""
    @functools.wraps(probe)
    def wrapper(*args, **kwargs):
        with _recorder() as (entries, state):
            report = probe(*args, **kwargs)
        if "unavailable" in state:
            report.update(launches=None, launches_unavailable=state["unavailable"])
        else:
            report["launches"] = entries
        return report
    return wrapper


def _fixture_args(spec):
    if spec.fixture is not None:
        fixture = spec.fixture
        args = sealed_copy.mount_args(list(fixture.directories), dict(fixture.sealed),
                                      fixture.target, fixture.executables)
        # The sealed copy must end read-only; never trust the helper blindly.
        if args[-2:] != ["--remount-ro", fixture.target]:
            raise ValueError("Sealed fixture arguments must end read-only")
        if spec.variant(NoRemountRo) is not None:
            args = args[:-2]
        override = spec.variant(SealedFileOverride)
        if override is not None:
            # Replace exactly the "--perms MODE --ro-bind-data|--file FD DEST" group.
            dest = f"{fixture.target}/{override.path}"
            at = args.index(dest)
            args = args[:at-4] + ["--ro-bind", override.source, dest] + args[at+1:]
        return args
    for kind, make in ((RoBindFixture, lambda v: ["--ro-bind", v.source, "/atlas"]),
                       (AnchoredSource, lambda v: ["--ro-bind", f"/proc/self/fd/{v.fd}", v.target])):
        variant = spec.variant(kind)
        if variant is not None:
            return make(variant)
    raise ValueError("No fixture source")


def _check_sealed(fixture):
    """Every fixture descriptor handed to a launch is a fully sealed memfd."""
    for _, fd in fixture.sealed:
        try:
            seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
        except OSError:
            raise ValueError("Fixture descriptor is not a sealed memfd") from None
        if seals & sealed_copy.SEALS != sealed_copy.SEALS:
            raise ValueError("Fixture descriptor is not fully sealed")


def _derive(spec):
    base = startup.probe_command()[:-3]
    if base[1:1+len(NAMESPACES)] != list(NAMESPACES):
        raise ValueError("Startup command no longer matches the launcher base")
    minimal, plan = spec.variant(MinimalRoot), spec.variant(MountPlanSource)
    if minimal is not None:
        args = [base[0], *NAMESPACES, "--cap-drop", "ALL",
                "--ro-bind", f"/proc/self/fd/{minimal.fd}", RUNTIME, "--clearenv", "--chdir", "/"]
    elif plan is not None:
        args = [base[0], *NAMESPACES, "--cap-drop", "ALL", "--clearenv"]
        for kind, source, dest in plan.plan.mounts:
            if kind not in PLAN_KINDS:
                raise ValueError("Mount plan kind outside the closed list")
            args += ["--" + kind, source, dest] if source is not None else ["--" + kind, dest]
        args += ["--chdir", "/"]
    else:
        args = base + ["--cap-drop", "ALL"] + _fixture_args(spec)
    if spec.variant(NoUsernsRestriction) is not None:
        args = [arg for arg in args if arg not in USERNS_RESTRICTION]
    if spec.variant(NoSeccomp) is None:
        args += ["--seccomp", str(seccomp.filter_fd())]
    if spec.info_fd is not None:
        args += ["--info-fd", str(spec.info_fd)]
    if spec.variant(ShareNet) is not None:
        args.append("--share-net")
    if spec.variant(AsPid1) is not None:
        args.append("--as-pid-1")
    binds = spec.variant(HostBinds)
    if binds is not None:
        for bind in binds.binds:
            args += bind.args()
    tmpfs = spec.variant(ExtraTmpfs)
    if tmpfs is not None:
        args += ["--tmpfs", tmpfs.dest]
    marker = spec.variant(WritableMarker)
    if marker is not None:
        args += ["--bind", marker.source, "/marker"]
    backend = spec.variant(BackendOverride)
    if backend is not None:
        args[0] = backend.path
    if "--" in args or any(type(arg) is not str for arg in args):
        raise ValueError("Invalid derived arguments")
    return args


def production(*, fixture, info_fd=None):
    """The only entry point for the real runner: full base, no variants."""
    if type(fixture) is not SealedFixture:
        raise ValueError("Production requires a sealed fixture")
    return Boundary(LaunchSpec(fixture, info_fd), _gate=_GATE)


# --- Agent profile (B01.5.1, RUNNER-BOUNDARY.md 4 and 5) --------------------
# Specification only: no argv is derived and nothing is launched until the
# sealed-memfd delivery of the executable exists (B01.5.2). The profile has
# no free argv, no network, no caller environment and no variants.

AGENT_PREFLIGHT = {"help": ("--help",), "version": ("--version",)}  # D8: closed list
AGENT_HOME = "/home/agent"
AGENT_ENV = (("CLAUDE_CONFIG_DIR", AGENT_HOME + "/.config/claude"), ("HOME", AGENT_HOME),
             ("LANG", "C.UTF-8"), ("PATH", "/usr/bin:/bin"), ("TMPDIR", AGENT_HOME + "/tmp"))
MAX_AGENT_BYTES = 512 * 1024 * 1024
MAX_CONCURRENT_AGENTS = 1  # one 305 MiB sealed copy at a time; no reuse (D4)
AGENT_LIMIT_CAPS = {"timeout_s": 120, "memory_bytes": 2 * 1024**3, "processes": 64,
                    "output_bytes": 1024 * 1024, "home_bytes": 64 * 1024 * 1024, "cpu_percent": 400}
AGENT_LIMIT_MIN_MEMORY = 64 * 1024 * 1024
_VERSION = re.compile(r"\d+\.\d+\.\d+", re.ASCII)
PAGE = 4096
AGENT_DIR = "/agent"
AGENT_PATH = AGENT_DIR + "/claude"
AGENT_EXIT_DIGEST = 97

# Runs inside the sandbox as the only process before the agent: close every
# descriptor above 2, recompute the SHA-256 of the copy Bubblewrap made and
# refuse (exit 97) unless it equals the sealed, manifest-verified digest;
# only then exec it with the fixed environment (RUNNER-BOUNDARY.md 5.2).
AGENT_BOOTSTRAP = r'''
import errno, hashlib, json, os, sys
for name in os.listdir("/proc/self/fd"):
    fd = int(name)
    if fd > 2:
        try:
            os.close(fd)
        except OSError as exc:
            if exc.errno != errno.EBADF:
                raise
expected, path, env = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
digest = hashlib.sha256()
with open(path, "rb") as copy:
    while chunk := copy.read(1 << 20):
        digest.update(chunk)
if digest.hexdigest() != expected:
    sys.stderr.write("agent digest mismatch\n")
    os._exit(97)
os.execve(path, [path, *sys.argv[4:]], env)
'''


def page_aligned(size):
    return -(-size // PAGE) * PAGE


_EXE_TOKEN = object()  # held by this module; delivery mints through _mint_executable
_LIVE_EXECUTABLES = {}


@dataclass(frozen=True)
class AgentExecutable:
    """A sealed, verified memfd holding the agent binary (delivery: B01.5.2).

    Built only through _mint_executable by trial_bwrap_agent_delivery, so
    the runner can launch nothing but what delivered() produced. This is an
    interface separation, not a defence against hostile code in this repo.
    """
    fd: int
    sha256: str
    size: int
    version: str
    _token: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        _check_executable_fields(self.fd, self.sha256, self.size, self.version)
        if self._token is not _EXE_TOKEN:
            raise PermissionError("Agent executables come only from delivery")


def _check_executable_fields(fd, sha256, size, version):
    _fd(fd)
    if type(sha256) is not str or len(sha256) != 64 or not set(sha256) <= _HEX:
        raise ValueError("Invalid executable digest")
    if type(size) is not int or not 0 < size <= MAX_AGENT_BYTES:
        raise ValueError("Invalid executable size")
    if type(version) is not str or not _VERSION.fullmatch(version):
        raise ValueError("Invalid executable version")


def _mint_executable(fd, sha256, size, version):
    """Used only by trial_bwrap_agent_delivery (and by tests that forge lies)."""
    executable = AgentExecutable(fd, sha256, size, version, _token=_EXE_TOKEN)
    _LIVE_EXECUTABLES[id(executable)] = executable
    return executable


def _retire_executable(executable):
    """Its descriptor closed: the number may be reused, so it can no longer launch."""
    _LIVE_EXECUTABLES.pop(id(executable), None)


@dataclass(frozen=True)
class AgentLimits:
    """Resource limits the runner enforces and the profile records."""
    timeout_s: int = 30
    memory_bytes: int = 2 * 1024**3
    processes: int = 32
    output_bytes: int = 256 * 1024
    home_bytes: int = 16 * 1024 * 1024
    cpu_percent: int = 100

    def __post_init__(self):
        for name, cap in AGENT_LIMIT_CAPS.items():
            value = getattr(self, name)
            floor = AGENT_LIMIT_MIN_MEMORY if name == "memory_bytes" else 1
            if type(value) is not int or not floor <= value <= cap:
                raise ValueError(f"Invalid limit {name}")


@dataclass(frozen=True)
class AgentSpec:
    fixture: SealedFixture
    executable: AgentExecutable
    preflight: str
    info_fd: int | None = None
    limits: AgentLimits = AgentLimits()

    def __post_init__(self):
        if type(self.fixture) is not SealedFixture or self.fixture.target != "/atlas":
            raise ValueError("The agent needs a sealed fixture mounted at /atlas")
        if (type(self.executable) is not AgentExecutable
                or _LIVE_EXECUTABLES.get(id(self.executable)) is not self.executable):
            raise ValueError("Invalid or no longer delivered agent executable")
        if type(self.preflight) is not str or self.preflight not in AGENT_PREFLIGHT:
            raise ValueError("Preflight outside the closed list")
        if self.info_fd is not None:
            _fd(self.info_fd)
        if type(self.limits) is not AgentLimits:
            raise ValueError("Invalid limits")
        fds = self.descriptors()
        if len(set(fds)) != len(fds):
            raise ValueError("Descriptor used twice")

    def descriptors(self):
        found = [*self.fixture.descriptors(), self.executable.fd]
        if self.info_fd is not None:
            found.append(self.info_fd)
        return tuple(found)


class AgentBoundary:
    """Immutable; created only by agent()."""
    __slots__ = ("spec",)

    def __init__(self, spec, *, _gate):
        if _gate is not _GATE:
            raise PermissionError("Boundary is built only through the launcher")
        if type(spec) is not AgentSpec:
            raise ValueError("Invalid agent spec")
        object.__setattr__(self, "spec", spec)

    def __setattr__(self, name, value):
        raise AttributeError("Boundary is immutable")

    def __delattr__(self, name):
        raise AttributeError("Boundary is immutable")

    profile = property(lambda self: "agent:preflight")
    argv = property(lambda self: AGENT_PREFLIGHT[self.spec.preflight])
    env = property(lambda self: AGENT_ENV)
    limits = property(lambda self: self.spec.limits)

    def descriptors(self):
        return self.spec.descriptors()

    @property
    def args(self):
        """Every Bubblewrap argument before "--", derived from the spec only."""
        return tuple(_derive_agent(self.spec))

    def digest(self):
        """Per-launch record: it moves with descriptor numbers, so it is never compared."""
        spec = self.spec
        material = [self.profile, list(self.args), seccomp.digest(), spec.executable.sha256,
                    spec.executable.version, list(self.argv), [list(pair) for pair in self.env]]
        return hashlib.sha256(json.dumps(material).encode()).hexdigest()

    def profile_digest(self):
        """HOW the agent is confined (D6 condition 1): stable across executables, fixtures and
        descriptor numbers, and moving with every security-relevant change."""
        return profile_digest_from(self.args, profile=self.profile, argv=self.argv, env=self.env,
                                   limits=self.limits)

    def pass_fds(self):
        """Descriptors the launch must pass; refuses unsealed memfds and rewinds the offsets."""
        executable = self.spec.executable
        if _LIVE_EXECUTABLES.get(id(executable)) is not executable:
            raise ValueError("The agent executable is no longer delivered")
        _check_sealed(self.spec.fixture)
        _check_agent_sealed(executable.fd)
        os.lseek(self.spec.executable.fd, 0, os.SEEK_SET)  # Bubblewrap reads --file from here
        return self.descriptors() + (seccomp.rewind(),)

    def command(self):
        """Full argv: the closing bootstrap verifies the copy, then execs it."""
        executable = self.spec.executable
        argv = list(self.args) + _agent_tail(executable.sha256, json.dumps(dict(self.env)), self.argv)
        if _RECORDERS:
            _record({"profile": self.profile, "digest": self.digest()})
        return argv


def _check_agent_sealed(fd):
    try:
        seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
    except OSError:
        raise ValueError("Executable descriptor is not a sealed memfd") from None
    if seals & sealed_copy.SEALS != sealed_copy.SEALS:
        raise ValueError("Executable descriptor is not fully sealed")


def _agent_tail(executable_sha256, env_json, argv):
    """Everything after the Bubblewrap arguments: the bootstrap and what it is told to run."""
    return ["--", PYTHON, "-I", "-B", "-c", AGENT_BOOTSTRAP, executable_sha256, AGENT_PATH, env_json, *argv]


# Bubblewrap options that take a descriptor. Only the known ones are normalized to a role; any other
# descriptor-taking option, or a /proc/self/fd path, is refused so nothing hides in the digest.
_FD_OPTIONS_REFUSED = frozenset({"--bind-data", "--sync-fd", "--block-fd", "--userns", "--userns2",
                                 "--pidns", "--json-status-fd", "--args", "--add-seccomp-fd"})
_FIXTURE_ROOT = "/atlas"


def _operands(args, at, count):
    operands = args[at + 1:at + 1 + count]
    if len(operands) != count or any(type(item) is not str for item in operands):
        raise ValueError(f"Missing operands for {args[at]}")
    return operands


def _fd_number(text, option):
    if not (text.isascii() and text.isdigit()):
        raise ValueError(f"{option} needs a descriptor number")


def canonical_agent_args(args):
    """The derived Bubblewrap arguments with descriptor numbers replaced by their role, the
    executable tmpfs size by EXE_SIZE, and the fixture reduced to the set of (mode, kind) mounts
    it uses. Everything else stays verbatim. Unrecognized descriptor material is refused."""
    args = list(args)
    out, fixture_seen, at = [], set(), 0
    while at < len(args):
        arg = args[at]
        if type(arg) is not str:
            raise ValueError("Invalid argument")
        if "/proc/self/fd/" in arg or arg in _FD_OPTIONS_REFUSED:
            raise ValueError(f"Descriptor material outside the known roles: {arg}")
        prefix, at_option = [], at
        if arg == "--perms":
            mode, = _operands(args, at, 1)
            if args[at + 2:at + 3] and args[at + 2] in ("--file", "--ro-bind-data", "--dir"):
                prefix, at_option, arg = [arg, mode], at + 2, args[at + 2]
            else:
                out += [arg, mode]
                at += 2
                continue
        if arg in ("--file", "--ro-bind-data"):
            fd, dest = _operands(args, at_option, 2)
            _fd_number(fd, arg)
            if arg == "--file" and dest == AGENT_PATH:
                out += prefix + [arg, "FD:exe", dest]
            elif dest.startswith(_FIXTURE_ROOT + "/"):
                entry = tuple(prefix + [arg, "FD:fixture", "FIXTURE_FILE"])
                if entry not in fixture_seen:
                    fixture_seen.add(entry)
                    out += entry
            else:
                raise ValueError(f"{arg} to an unrecognized destination")
            at = at_option + 3
        elif arg == "--dir" and (_operands(args, at_option, 1)[0]).startswith(_FIXTURE_ROOT + "/"):
            entry = tuple(prefix + [arg, "FIXTURE_DIR"])
            if entry not in fixture_seen:
                fixture_seen.add(entry)
                out += entry
            at = at_option + 2
        elif arg in ("--seccomp", "--info-fd"):
            fd, = _operands(args, at_option, 1)
            _fd_number(fd, arg)
            out += prefix + [arg, "FD:seccomp" if arg == "--seccomp" else "FD:info"]
            at = at_option + 2
        elif arg == "--size":
            size, = _operands(args, at_option, 1)
            if args[at_option + 2:at_option + 4] == ["--tmpfs", AGENT_DIR]:
                _fd_number(size, arg)
                size = "EXE_SIZE"
            out += prefix + [arg, size]
            at = at_option + 2
        else:
            out += prefix + [arg]
            at = at_option + 1
    return out


def profile_digest_from(args, *, profile, argv, env, limits):
    """SHA-256 of the confinement: profile, canonical arguments, seccomp program, the closed
    argv, the bootstrap, the environment, the limits that shape the sandbox and the resource scope
    (mechanism, properties, guard). Outside it by design: the executable (the manifest pins it),
    the fixture content, descriptor numbers and the wall-clock timeout (the runner enforces it)."""
    material = {"profile": profile, "args": canonical_agent_args(args), "seccomp": seccomp.digest(),
                "command": _agent_tail("EXE_SHA256", "ENV_JSON", list(argv)),
                "env": [list(pair) for pair in env], "bwrap_env": sorted(BWRAP_ENV.items()),
                "limits": {"memory_bytes": limits.memory_bytes, "output_bytes": limits.output_bytes,
                           "home_bytes": limits.home_bytes, "processes": limits.processes,
                           "cpu_percent": limits.cpu_percent},
                "scope": scope_profile(limits)}
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()


@contextmanager
def _synthetic_executable(content=b"synthetic agent\n"):
    """A sealed memfd holding a harmless placeholder, delivered like the real one but never run.
    For computing and testing profile digests only; it never reads or starts the real binary."""
    fd = os.memfd_create("des-profile", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    executable = None
    try:
        os.write(fd, content)
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, sealed_copy.SEALS)
        executable = _mint_executable(fd, hashlib.sha256(content).hexdigest(), len(content), "0.0.0")
        yield executable
    finally:
        if executable is not None:
            _retire_executable(executable)
        os.close(fd)


def reference_profile_digests():
    """Profile digests of the two closed preflights as the runner builds them (a synthetic
    fixture, ephemeral HOME, default limits), from a placeholder executable. The gate compares
    these with the registry and the runner with the Boundary it really launches."""
    found = {}
    with tempfile.TemporaryDirectory(prefix="des-profile-") as scratch:
        for name in AGENT_PREFLIGHT:
            with _synthetic_executable() as executable, \
                    synthetic_fixture(Path(scratch) / name, {"README.txt": b"synthetic fixture\n"}) as fixture:
                found[name] = agent(fixture=fixture, executable=executable, preflight=name).profile_digest()
    return found


def _derive_agent(spec):
    base = startup.probe_command()[:-3]
    if base[1:1+len(NAMESPACES)] != list(NAMESPACES):
        raise ValueError("Startup command no longer matches the launcher base")
    if base[-2:] != ["--chdir", "/"]:
        raise ValueError("Startup command no longer ends with the base chdir")
    executable, limits = spec.executable, spec.limits
    args = base[:-2] + ["--cap-drop", "ALL"] + _fixture_args(LaunchSpec(spec.fixture))
    # The agent binary: a private tmpfs with only that file, remounted read-only.
    args += ["--perms", "0700", "--size", str(page_aligned(executable.size)), "--tmpfs", AGENT_DIR,
             "--perms", "0500", "--file", str(executable.fd), AGENT_PATH,
             "--remount-ro", AGENT_DIR]
    # Ephemeral HOME and configuration: nothing of it exists on the host.
    env = dict(AGENT_ENV)
    args += ["--perms", "0700", "--size", str(limits.home_bytes), "--tmpfs", AGENT_HOME]
    for path in (os.path.dirname(env["CLAUDE_CONFIG_DIR"]), env["CLAUDE_CONFIG_DIR"], env["TMPDIR"]):
        args += ["--perms", "0700", "--dir", path]
    args += ["--chdir", "/atlas", "--seccomp", str(seccomp.filter_fd())]
    if spec.info_fd is not None:
        args += ["--info-fd", str(spec.info_fd)]
    if "--" in args or any(type(arg) is not str for arg in args):
        raise ValueError("Invalid derived arguments")
    return args


def agent(*, fixture, executable, preflight, info_fd=None, limits=None):
    """The only agent entry point: closed preflight, no network, fixed environment."""
    return AgentBoundary(AgentSpec(fixture, executable, preflight, info_fd,
                                   AgentLimits() if limits is None else limits), _gate=_GATE)


# Environment for Bubblewrap itself: never the runner's (LD_PRELOAD and the like).
BWRAP_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
ENFORCED_LIMITS = ["memory_bytes", "output_bytes", "timeout_s"]
NOT_ENFORCED_LIMITS = ["processes"]  # without a scope there is no per-sandbox process cap
SCOPE_ENFORCED_LIMITS = ENFORCED_LIMITS + ["processes", "memory_aggregate", "swap", "cpu"]
SCOPE_PREFIX = "des-agent-"
SCOPE_GUARD_OK = "des-scope-guard-ok\n"
SCOPE_GUARD_EXIT = 98
SCOPE_MECHANISM = "systemd-run --user --scope"
SCOPE_FLAGS = ("--user", "--scope", "--quiet", "--collect")
GUARD_PYTHON_FLAGS = ("-I",)
SCOPE_BACKSTOP_S = 15  # RuntimeMaxSec = timeout_s + this: bounds an agent whose runner died


class ScopeError(RuntimeError):
    """The resource scope is unavailable or did not hold its limits: nothing was run (fail closed)."""


# Host-side, between systemd-run and Bubblewrap, in the scope: it checks that the limits the
# manager applied are the ones expected and that nothing but itself (never the runner) is in the
# scope, then replaces itself with Bubblewrap under a clean environment. Exit 98 = no agent ran.
SCOPE_GUARD = r'''
import ctypes, json, os, sys
spec = json.loads(sys.argv[1])
def refuse(why):
    sys.stderr.write("scope guard refused: " + why + "\n")
    sys.stderr.flush()
    os._exit(98)
# Die with the runner from the first instruction (PDEATHSIG survives the exec into Bubblewrap), then
# check the runner is still the parent: a runner that died before this point never gets an agent.
if ctypes.CDLL(None, use_errno=True).prctl(1, 9, 0, 0, 0) != 0:
    refuse("cannot arm the death signal")
if os.getppid() != spec["runner"]:
    refuse("the runner is gone")
mine = [line[3:] for line in open("/proc/self/cgroup").read().splitlines() if line.startswith("0::")]
if len(mine) != 1 or not mine[0].endswith(".scope") or ".." in mine[0]:
    refuse("not in a dedicated scope")
path = "/sys/fs/cgroup" + mine[0]
for name, want in spec["files"].items():
    try:
        got = open(path + "/" + name).read().strip()
    except OSError as error:
        refuse(name + ": " + error.__class__.__name__)
    if got != want:
        refuse(name + " is " + repr(got) + ", expected " + repr(want))
if open(path + "/cgroup.procs").read().split() != [str(os.getpid())]:
    refuse("the scope holds processes other than the guard")
sys.stderr.write(spec["ok"])
sys.stderr.flush()
os.execvpe(sys.argv[2], sys.argv[2:], spec["env"])
'''


def scope_files(limits):
    """cgroup v2 values the guard must read before the agent starts."""
    page = PAGE
    return {"memory.max": str(limits.memory_bytes // page * page), "memory.swap.max": "0",
            "pids.max": str(limits.processes), "cpu.max": f"{limits.cpu_percent * 1000} 100000",
            "memory.oom.group": "1"}


def scope_properties(limits):
    return ["TasksMax=%d" % limits.processes, "MemoryMax=%d" % limits.memory_bytes, "MemorySwapMax=0",
            "CPUQuota=%d%%" % limits.cpu_percent, "OOMPolicy=kill",
            "RuntimeMaxSec=%d" % (limits.timeout_s + SCOPE_BACKSTOP_S)]


def scope_profile(limits):
    """What the profile digest records about the scope: mechanism, expectations and the guard."""
    return {"mechanism": SCOPE_MECHANISM, "properties": [q if not q.startswith("RuntimeMaxSec=") else "RuntimeMaxSec=timeout+%d" % SCOPE_BACKSTOP_S
                           for q in scope_properties(limits)],
            "expected": scope_files(limits), "guard": hashlib.sha256(SCOPE_GUARD.encode()).hexdigest(),
            "flags": list(SCOPE_FLAGS), "guard_python_flags": list(GUARD_PYTHON_FLAGS),
            "runner_outside": True, "fail_closed": True}


def _user_runtime():
    return f"/run/user/{os.getuid()}"


def require_scope():
    """Fail closed before launching if the mechanism cannot exist on this host."""
    if shutil.which("systemd-run", path=BWRAP_ENV["PATH"]) is None or shutil.which("systemctl", path=BWRAP_ENV["PATH"]) is None:
        raise ScopeError("systemd-run is not available")
    if not os.path.exists("/sys/fs/cgroup/cgroup.controllers"):
        raise ScopeError("cgroup v2 is not mounted")
    if not os.path.exists(_user_runtime() + "/bus"):
        raise ScopeError("no systemd user manager for this user")


def _scope_env():
    runtime = _user_runtime()
    return {**BWRAP_ENV, "XDG_RUNTIME_DIR": runtime, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus"}


def scope_command(argv, limits, unit):
    """systemd-run puts only the next process in the scope: the guard, which becomes Bubblewrap."""
    spec = {"files": scope_files(limits), "env": dict(BWRAP_ENV), "ok": SCOPE_GUARD_OK, "runner": os.getpid()}
    return (["systemd-run", *SCOPE_FLAGS, f"--unit={unit}",
             *[f"--property={p}" for p in scope_properties(limits)], "--", sys.executable, *GUARD_PYTHON_FLAGS, "-c", SCOPE_GUARD,
             json.dumps(spec), *argv])


def _scope_state(unit):
    done = subprocess.run(["systemctl", "--user", "is-active", unit + ".scope"], capture_output=True, text=True,
                          env=_scope_env(), timeout=10)
    return done.stdout.strip()


def scope_residue(unit):
    """Kill whatever the scope still holds, then report whether it is still there."""
    subprocess.run(["systemctl", "--user", "kill", "--signal=SIGKILL", "--kill-whom=all", unit + ".scope"],
                   capture_output=True, env=_scope_env(), timeout=10)
    for _ in range(40):
        if _scope_state(unit) not in ("active", "activating", "deactivating"):
            return False
        time.sleep(0.05)
    return True


def orphan_scopes():
    """Scopes of this mechanism still alive (a leak after an abrupt runner death shows here)."""
    # Only live states: a scope left in `failed` holds no process and is not a leak (and must not make every later
    # run on the host fail); `--collect` removes it, and a leftover one is cleared with `systemctl --user reset-failed`.
    done = subprocess.run(["systemctl", "--user", "list-units", "--state=active,activating,deactivating", "--plain",
                           "--no-legend", "--type=scope", SCOPE_PREFIX + "*"], capture_output=True, text=True, env=_scope_env(), timeout=10)
    return [line.split()[0] for line in done.stdout.splitlines() if line.strip()]


def run_argv(argv, pass_fds, limits, *, scope=False):
    """Run argv in its own session, killing the group on timeout or output overflow. With scope=True
    (the agent boundary) it runs inside a systemd scope whose limits are verified before the agent."""
    unit = None
    if scope:
        require_scope()
        unit = SCOPE_PREFIX + f"{os.getpid()}-{secrets.token_hex(4)}"
        argv = scope_command(argv, limits, unit)
    def apply_limits():
        resource.setrlimit(resource.RLIMIT_AS, (limits.memory_bytes, limits.memory_bytes))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=_scope_env() if scope else dict(BWRAP_ENV), cwd="/",
                               pass_fds=tuple(pass_fds), start_new_session=True,
                               preexec_fn=apply_limits)
    out, err, total = bytearray(), bytearray(), 0
    timed_out = truncated = False
    deadline = time.monotonic() + limits.timeout_s
    selector = selectors.DefaultSelector()
    try:
        selector.register(process.stdout, selectors.EVENT_READ, out)
        selector.register(process.stderr, selectors.EVENT_READ, err)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            for key, _ in selector.select(min(remaining, 0.5)):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                room = limits.output_bytes - total
                key.data.extend(chunk[:max(room, 0)])
                total += min(len(chunk), max(room, 0))
                if len(chunk) > room:
                    truncated = True
            if truncated:
                break
        if not timed_out and not truncated:
            try:
                process.wait(max(deadline - time.monotonic(), 0.01))
            except subprocess.TimeoutExpired:
                timed_out = True
    finally:
        if timed_out or truncated or process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait()
        selector.close()
        process.stdout.close()
        process.stderr.close()
        residual = scope_residue(unit) if scope else False
    result = {"returncode": process.returncode, "timed_out": timed_out, "output_truncated": truncated,
              "stdout": out.decode("utf-8", "replace"), "stderr": err.decode("utf-8", "replace"),
              "limits_enforced": list(ENFORCED_LIMITS), "limits_not_enforced": list(NOT_ENFORCED_LIMITS)}
    if scope:
        if residual:
            raise ScopeError("the scope could not be emptied: " + unit)
        if not result["stderr"].startswith(SCOPE_GUARD_OK):
            raise ScopeError("the scope guard did not complete: " + result["stderr"][:200].strip())
        result["stderr"] = result["stderr"][len(SCOPE_GUARD_OK):]
        result.update(limits_enforced=list(SCOPE_ENFORCED_LIMITS), limits_not_enforced=[],
                      scope={"unit": unit + ".scope", "properties": scope_properties(limits), "residual": False})
    return result


def run_preflight(boundary):
    """Launch the closed --help/--version preflight of an agent boundary and capture it."""
    require_agent(boundary)
    return run_argv(boundary.command(), boundary.pass_fds(), boundary.limits, scope=True)


def require_agent(boundary):
    if type(boundary) is not AgentBoundary:
        raise PermissionError("Only agent boundaries may be launched here")
    return boundary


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
