"""B01.1: offline isolation contract. No launcher or verified backend."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import PurePosixPath

CAPABILITIES = (
    "fixture_read", "fixture_readonly", "host_filesystem", "safe_mounts",
    "credentials", "evidence_isolation", "descendants", "network",
    "privileges_and_fds", "fail_closed", "termination", "output_limit",
    "immutable_policy", "preflight_boundary", "storage_regression",
)
STATUSES = frozenset(("verified", "failed", "not_verified"))
ENVIRONMENT = (("HOME", "/home/synthetic"), ("LANG", "C"),
               ("PATH", "/usr/bin:/bin"), ("TMPDIR", "/tmp"))


def absolute_path(value):
    if type(value) is not str or not value.startswith("/") or "\x00" in value:
        raise ValueError("Expected absolute canonical POSIX path")
    path = PurePosixPath(value)
    if value == "/" or str(path) != value or ".." in path.parts or value.startswith("//"):
        raise ValueError("Unsafe path")
    return path


def overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


@dataclass(frozen=True)
class IsolationConfig:
    fixture: str
    protected_roots: tuple
    timeout_seconds: int = 30
    max_output_bytes: int = 1024 * 1024
    backend: str = "linux-offline-candidate"

    def __post_init__(self):
        if self.backend != "linux-offline-candidate":
            raise ValueError("Unknown isolation backend")
        if type(self.protected_roots) is not tuple or not self.protected_roots:
            raise ValueError("Protected roots required")
        fixture = absolute_path(self.fixture)
        roots = tuple(absolute_path(x) for x in self.protected_roots)
        if len(set(roots)) != len(roots) or any(overlaps(fixture, x) for x in roots):
            raise ValueError("Protected root conflicts with fixture")
        for value, maximum in ((self.timeout_seconds, 300),
                               (self.max_output_bytes, 16 * 1024 * 1024)):
            if type(value) is not int or not 0 < value <= maximum:
                raise ValueError("Invalid resource limit")

    def digest(self):
        # Paths are bound to the digest but not exposed in a report.
        data = {"schema": 1, "backend": self.backend, "fixture": self.fixture,
                "protected_roots": sorted(self.protected_roots),
                "timeout_seconds": self.timeout_seconds,
                "max_output_bytes": self.max_output_bytes,
                "environment": ENVIRONMENT, "network": "denied",
                "fixture_mode": "readonly"}
        return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def child_environment():
    """Fresh fixed environment: no inherited values, including PATH."""
    return dict(ENVIRONMENT)


def capability_report(config, observations=None):
    """Report untrusted observations without granting execution authority.

    Unit tests and caller-supplied statuses cannot attest a real boundary.
    B01.2 must supply independent active verification.
    """
    if not isinstance(config, IsolationConfig):
        raise ValueError("Invalid isolation configuration")
    if observations is None:
        observations = {}
    if type(observations) is not dict or set(observations) - set(CAPABILITIES):
        raise ValueError("Unknown capability")
    if any(type(x) is not str or x not in STATUSES for x in observations.values()):
        raise ValueError("Invalid capability status")
    return {"schema_version": 1, "config_sha256": config.digest(),
            "backend": config.backend,
            "capabilities": {name: observations.get(name, "not_verified")
                             for name in CAPABILITIES},
            "execution_allowed": False,
            "boundary_verified": False,
            "reason": "B01.1 contract only; active backend verification required"}
