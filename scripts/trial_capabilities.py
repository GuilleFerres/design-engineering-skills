#!/usr/bin/env python3
"""Capability registry and in-code gate for the agent boundary (RUNNER-BOUNDARY.md, D6/D7).

The registry is a versioned file that this module only READS: it never writes it and never
derives a status from help text, an operator flag or a unit test. A capability is `verified`
only if its entry carries the five D6 conditions and the fingerprint of the code, manifest,
host and agent it was measured against still matches; any change returns it to `not_verified`.
Starts no process (the bwrap binary is fingerprinted by reading it)."""
import hashlib
import json
import os
import platform
import re
from pathlib import Path

import trial_bwrap_probe

HERE = Path(__file__).resolve().parent
REGISTRY = HERE / "agent_capabilities.json"
MANIFEST = HERE / "agent_manifest.json"
# Code that defines the boundary, its profile and its security policies (seccomp).
BOUNDARY_FILES = ("trial_bwrap_launcher.py", "trial_bwrap_agent_delivery.py", "trial_bwrap_anchor.py",
                  "trial_bwrap_anchor_mount.py", "trial_bwrap_probe.py", "trial_bwrap_sealed_copy.py",
                  "trial_bwrap_seccomp.py", "trial_bwrap_mounts.py", "trial_isolation.py")
# What measures the capabilities: a change to a detector must invalidate its measurement (D6).
# Outside this coverage by design: skills.py (only json_bytes is used) and the Python standard library.
DETECTOR_FILES = ("trial_capability_measure.py", "trial_storage.py", "trial_capabilities.py", "trial_evidence.py")
# Host policy the memfd delivery depends on (read, never executed); "absent" if not present.
APPARMOR_PROFILE = "/etc/apparmor.d/bwrap-userns-restrict"
HOST_FACTS = {"apparmor_restrict_userns": "/proc/sys/kernel/apparmor_restrict_unprivileged_userns",
              "memfd_noexec": "/proc/sys/vm/memfd_noexec"}
PREFLIGHT_REQUIRED = ("sealed_delivery", "network_blocked", "env_isolated", "ephemeral_home",
                      "descriptors_closed", "signal_termination", "resource_limits")
# Tasks also need a mediated provider channel and non-personal authentication (D1, D2).
TASK_REQUIRED = PREFLIGHT_REQUIRED + ("provider_channel", "credential_free_auth")
KNOWN = frozenset(TASK_REQUIRED)
EVIDENCE_FIELDS = ("profile", "fingerprint", "profile_digests", "evidence_sha256", "negative_control",
                   "independent_verifier", "approval")
PROFILES = ("help", "version")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
APPROVAL_PREFIX = "Decisión del usuario ("
APPROVAL_RE = re.compile(r"Decisión del usuario \(\d{4}-\d{2}-\d{2}\)( [^\n]+)?")
# The only accepted form of the preflight authorization: one line, anchored, nothing before or after.
AUTHORIZATION_RE = re.compile(r"Decisión del usuario \(\d{4}-\d{2}-\d{2}\) autoriza el preflight real: "
                              r"(\d+\.\d+\.\d+) sha256=([0-9a-f]{64})")


class RegistryError(ValueError):
    pass


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return "absent"


def fingerprint(agent_version, *, scripts=HERE, bwrap=None, host=None):
    """Everything whose change invalidates a measurement, one named component each.
    `bwrap` is the binary the launcher really executes, never one found through PATH."""
    bwrap = bwrap if bwrap is not None else trial_bwrap_probe.BWRAP
    parts = {name: _sha(Path(scripts) / name) for name in (*BOUNDARY_FILES, *DETECTOR_FILES)}
    parts["manifest"] = _sha(Path(scripts) / "agent_manifest.json")
    parts["kernel"] = os.uname().release
    parts["arch"] = os.uname().machine
    parts["python"] = platform.python_version()
    real = os.path.realpath(bwrap)
    parts["bwrap"] = _sha(real) if os.path.isfile(real) else "absent"
    for name, path in (host if host is not None else HOST_FACTS).items():
        parts[name] = _read(path)
    profile = os.path.realpath(APPARMOR_PROFILE)
    parts["apparmor_profile"] = _sha(profile) if os.path.isfile(profile) else "absent"
    parts["agent_version"] = agent_version
    return parts


def _pairs(items):
    keys = [key for key, _ in items]
    if len(keys) != len(set(keys)):
        raise RegistryError("Clave duplicada en el registro")
    return dict(items)


def load(path=REGISTRY):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_pairs)
    except (OSError, ValueError, RecursionError) as exc:
        raise RegistryError(f"Registro ilegible: {exc}") from None
    if not isinstance(data, dict) or set(data) != {"schema_version", "preflight_authorization", "capabilities"} \
            or isinstance(data["schema_version"], bool) or data["schema_version"] != 1:
        raise RegistryError("Estructura de registro no válida")
    auth = data["preflight_authorization"]
    if auth is not None and not (isinstance(auth, str) and AUTHORIZATION_RE.fullmatch(auth)):
        raise RegistryError("La autorización del preflight debe tener la forma exacta "
                            "«Decisión del usuario (AAAA-MM-DD) autoriza el preflight real: <versión> sha256=<hash>»")
    caps = data["capabilities"]
    if not isinstance(caps, dict) or set(caps) != KNOWN:
        raise RegistryError("Capacidades desconocidas o ausentes")
    for name, entry in caps.items():
        if not isinstance(entry, dict) or entry.get("status") not in ("verified", "not_verified"):
            raise RegistryError(f"{name}: estado no válido")
        if entry["status"] == "not_verified":
            if set(entry) != {"status"}:
                raise RegistryError(f"{name}: una capacidad no verificada no lleva evidencias")
            continue
        if set(entry) != {"status", *EVIDENCE_FIELDS}:
            raise RegistryError(f"{name}: faltan o sobran evidencias de D6")
        expected = {"fingerprint": dict, "profile_digests": dict}
        if not all(isinstance(entry[f], expected.get(f, str)) and entry[f] for f in EVIDENCE_FIELDS):
            raise RegistryError(f"{name}: evidencias vacías o con tipo incorrecto")
        digests = entry["profile_digests"]
        if set(digests) != set(PROFILES) or not all(isinstance(v, str) and SHA256_RE.fullmatch(v) for v in digests.values()):
            raise RegistryError(f"{name}: profile_digests debe llevar un SHA-256 por cada perfil cerrado")
        if not SHA256_RE.fullmatch(entry["evidence_sha256"]):
            raise RegistryError(f"{name}: evidence_sha256 no es un SHA-256")
        if not APPROVAL_RE.fullmatch(entry["approval"]):
            raise RegistryError(f"{name}: la aprobación debe ser una «Decisión del usuario (fecha)»")
    return data


def _manifest_sha(agent_version, manifest):
    try:
        entry = json.loads(Path(manifest).read_text(encoding="utf-8"))["agents"][agent_version]
        sha = entry["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) else None


def gate(agent_version, *, task=False, registry=REGISTRY, current=None, manifest=MANIFEST, profiles=None,
         evidence_root=None, evidence_anchor=None):
    """Reasons that block the launch; an empty list means every requirement holds.

    The preflight proves the boundary, not an agent build: its comparison ignores `agent_version`
    (the binary is pinned by the manifest hash, which is fingerprinted) and the user's
    authorization must name the exact version and manifest SHA-256. Tasks compare everything.

    `profiles` are the profile digests of the boundary the runner would launch now (D6 condition 1).
    Each verified entry must carry exactly those; missing or different ones block (fail closed)."""
    try:
        data = load(registry)
        current = current if current is not None else fingerprint(agent_version)
    except (RegistryError, OSError) as exc:
        return [f"Registro de capacidades inutilizable: {exc}"]
    ignored = set() if task else {"agent_version"}
    reasons = []
    for name in (TASK_REQUIRED if task else PREFLIGHT_REQUIRED):
        entry = data["capabilities"][name]
        if entry["status"] != "verified":
            reasons.append(f"Capacidad no verificada: {name}")
            continue
        changed = sorted(k for k in current.keys() | entry["fingerprint"].keys()
                         if k not in ignored and current.get(k) != entry["fingerprint"].get(k))
        if changed:
            reasons.append(f"Capacidad invalidada por cambios en {', '.join(changed)}: {name}")
        elif profiles is None or entry["profile_digests"] != profiles:
            reasons.append(f"Capacidad invalidada: el perfil de la frontera no coincide con el medido: {name}")
        else:
            import trial_evidence  # late: trial_evidence imports this module
            reasons += trial_evidence.check_citation(name, entry, root=evidence_root, anchor=evidence_anchor)
    if not task:
        sha = _manifest_sha(agent_version, manifest)
        authorization = data["preflight_authorization"]
        if authorization is None:
            reasons.append("Falta la autorización expresa del usuario para el preflight real (D8)")
        elif sha is None:
            reasons.append(f"La versión {agent_version} no tiene entrada válida en el manifiesto")
        elif AUTHORIZATION_RE.fullmatch(authorization).groups() != (agent_version, sha):
            reasons.append("La autorización del preflight no nombra esta versión y este hash del manifiesto")
    return reasons
