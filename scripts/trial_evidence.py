#!/usr/bin/env python3
"""Persistent evidence store (B01.5.5 T19, RUNNER-BOUNDARY.md 5.18): a report and its binding, written
atomically outside the repository, with an append-only hash-chained index and fail-closed verification.

What it guarantees: an entry is either fully there (directory renamed into place, then indexed) or reported
as incomplete; every file is private (0700/0600); the binding names the commit, tree state, profile digests,
fingerprint, detector hashes and environment from a closed list of fields; nothing that looks like a secret
or the user's home is ever written; experimental evidence is kept apart from promotable evidence.

What it does NOT guarantee: the chain is not signed. Whoever writes as the same user can rewrite files and
the index together; the anchor that detects that is the `evidence_sha256` committed in the registry through a
reviewed commit. There is deliberately no function here that deletes evidence: cleanup is manual."""
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import time
from pathlib import Path

import skills
import trial_capabilities
import trial_storage

SCHEMA_VERSION = 1
KINDS = ("research", "experimental", "promotable")
INDEX = "INDEX.jsonl"
GENESIS = "0" * 64
FILES = ("report.json", "binding.json")
RETENTION_DAYS = 90
BINDING_FIELDS = ("schema_version", "id", "kind", "created_at", "commit", "tree_clean", "diff_sha256", "fingerprint",
                  "profile_digests", "reference_profile_digests", "detector_sha256", "environment", "agent",
                  "report_sha256", "promotable")
ENVIRONMENT_FIELDS = ("kernel", "arch", "python", "bwrap", "systemd", "apparmor_restrict_userns", "memfd_noexec")
SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY|Bearer\s+[A-Za-z0-9._-]{12,}"
                    r"|(?i:api[_-]?key|passw(or)?d|secret|token)\s*[:=]\s*\S{6,})")
ID = re.compile(r"[0-9a-f]{8}")


class EvidenceError(RuntimeError):
    """The store is inconsistent or a write would break one of its rules: nothing was written."""


def default_root():
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "design-engineering-skills" / "evidence"


def _private_dir(path):
    if path.is_symlink():
        raise EvidenceError(f"{path.name}: un enlace simbólico no puede ser un directorio de evidencias")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise EvidenceError(f"{path.name}: el directorio debe ser del usuario con permisos 0700")


def _check_root(root):
    root = Path(root).resolve()
    if root.is_relative_to(skills.ROOT):
        raise EvidenceError("La evidencia no puede almacenarse dentro del repositorio")
    return root


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(str(k))
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def refuse_secrets(*documents):
    """Fail closed on anything that looks like a credential or carries the user's home path."""
    home = str(Path.home())
    for text in (s for d in documents for s in _strings(d)):
        if SECRET.search(text):
            raise EvidenceError("El contenido parece contener un secreto o una credencial")
        if len(home) > 1 and home in text:
            raise EvidenceError("El contenido contiene la ruta del usuario")


def _line_hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _entries(root):
    """The index lines as (raw bytes, parsed entry); a malformed line is an error, never skipped."""
    path = root / INDEX
    if not path.exists():
        return []
    out = []
    for raw in path.read_bytes().splitlines(keepends=True):
        if not raw.endswith(b"\n"):
            raise EvidenceError("INDEX.jsonl termina en una línea incompleta")
        try:
            out.append((raw, json.loads(raw)))
        except ValueError:
            raise EvidenceError("INDEX.jsonl contiene una línea ilegible") from None
    return out


def _git(*args):
    import subprocess
    done = subprocess.run(["git", *args], cwd=skills.ROOT, capture_output=True, timeout=60)
    return done.stdout if done.returncode == 0 else None


def code_binding():
    head, status = _git("rev-parse", "HEAD"), _git("status", "--porcelain")
    if head is None or status is None:
        raise EvidenceError("No se puede determinar el commit y el estado del árbol")
    clean = status.strip() == b""
    diff = None if clean else hashlib.sha256((_git("diff", "HEAD") or b"") + status).hexdigest()
    return head.decode().strip(), clean, diff


def _fact(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def environment(host):
    import subprocess
    done = subprocess.run(["systemctl", "--version"], capture_output=True, text=True, timeout=10)
    return {"kernel": host["kernel"], "arch": host["arch"], "python": host["python"], "bwrap": host["bwrap"],
            "systemd": (done.stdout.splitlines() or [None])[0] if done.returncode == 0 else None,
            "apparmor_restrict_userns": _fact(trial_capabilities.HOST_FACTS["apparmor_restrict_userns"]),
            "memfd_noexec": _fact(trial_capabilities.HOST_FACTS["memfd_noexec"])}


def build_binding(body, report_sha256, kind, entry_id, created_at, *, scripts=None):
    """The binding of a measurement report to what produced it. Closed list of fields; nothing else is accepted."""
    scripts = Path(scripts) if scripts else trial_capabilities.HERE
    commit, clean, diff = code_binding()
    files = (*trial_capabilities.BOUNDARY_FILES, *trial_capabilities.DETECTOR_FILES)
    binding = {"schema_version": SCHEMA_VERSION, "id": entry_id, "kind": kind, "created_at": created_at,
               "commit": commit, "tree_clean": clean, "diff_sha256": diff, "fingerprint": body["fingerprint"],
               "profile_digests": body["profile_digests"], "reference_profile_digests": body["reference_profile_digests"],
               "detector_sha256": {name: hashlib.sha256((scripts / name).read_bytes()).hexdigest() for name in files},
               "environment": environment(body["host"]),
               "agent": {"version": body["host"]["agent_version"], "synthetic": body["host"]["synthetic"]},
               "report_sha256": report_sha256,
               "promotable": bool(clean and body.get("promotable") and body.get("all_passed"))}
    return binding


def _validate_binding(binding):
    if set(binding) != set(BINDING_FIELDS):
        raise EvidenceError("El binding no tiene exactamente los campos permitidos")
    if set(binding["environment"]) != set(ENVIRONMENT_FIELDS):
        raise EvidenceError("El entorno del binding no tiene exactamente los campos permitidos")
    for name in ("report_sha256",):
        if not re.fullmatch(r"[0-9a-f]{64}", str(binding[name])):
            raise EvidenceError(f"{name} no es un SHA-256")
    if binding["kind"] not in KINDS or not ID.fullmatch(binding["id"]):
        raise EvidenceError("Tipo o identificador de evidencia no válido")


def write(kind, body, *, root=None, scripts=None):
    """Store a measurement report. Returns {"id", "dir", "report_sha256", "binding_sha256", "promotable"}."""
    if kind not in KINDS:
        raise EvidenceError(f"Tipo de evidencia desconocido: {kind}")
    root = _check_root(root or default_root())
    report = skills.json_bytes(body)
    report_sha = hashlib.sha256(report).hexdigest()
    entry_id = secrets.token_hex(4)
    created = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    binding = build_binding(body, report_sha, kind, entry_id, created, scripts=scripts)
    _validate_binding(binding)
    if kind == "promotable" and not binding["promotable"]:
        raise EvidenceError("Solo una medición con árbol limpio, perfil igual al de referencia y todo superado "
                            "puede guardarse como promovible")
    refuse_secrets(body, binding)
    binding_bytes = skills.json_bytes(binding)
    binding_sha = hashlib.sha256(binding_bytes).hexdigest()
    _private_dir(root)
    _private_dir(root / kind)
    name = f"{created}-{binding['commit'][:7]}-{entry_id}"
    pending, final = root / kind / f".tmp-{name}", root / kind / name
    pending.mkdir(mode=0o700)
    try:
        for filename, data in zip(FILES, (report, binding_bytes)):
            with trial_storage.private_open(pending / filename) as f:
                f.write(data)
        fd = os.open(pending, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.rename(pending, final)
    except BaseException:
        for leftover in pending.glob("*"):
            leftover.unlink()
        if pending.exists():
            pending.rmdir()
        raise
    _fsync_dir(root / kind)
    _append_index(root, {"id": entry_id, "kind": kind, "dir": f"{kind}/{name}", "created_at": created,
                         "commit": binding["commit"], "report_sha256": report_sha, "binding_sha256": binding_sha})
    return {"id": entry_id, "dir": str(final), "report_sha256": report_sha, "binding_sha256": binding_sha,
            "promotable": binding["promotable"]}


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _append_index(root, entry):
    """Append-only, chained to the previous line, under an exclusive lock."""
    lock = os.open(root / (INDEX + ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = _entries(root)
        entry = {"seq": len(entries) + 1, "prev": _line_hash(entries[-1][0]) if entries else GENESIS, **entry}
        line = (json.dumps(entry, sort_keys=True) + "\n").encode()
        fd = os.open(root / INDEX, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
        _fsync_dir(root)
    finally:
        os.close(lock)


def verify(root=None):
    """Every inconsistency found, as a list of messages (empty means consistent). Never repairs anything."""
    root = _check_root(root or default_root())
    problems = []
    if not root.exists():
        return problems
    info = root.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        problems.append("la raíz de evidencias no es del usuario con permisos 0700")
    try:
        entries = _entries(root)
    except EvidenceError as exc:
        return problems + [str(exc)]
    previous, seen = GENESIS, set()
    for position, (raw, entry) in enumerate(entries, 1):
        label = f"entrada {position}"
        if entry.get("seq") != position:
            problems.append(f"{label}: secuencia {entry.get('seq')}")
        if entry.get("prev") != previous:
            problems.append(f"{label}: la cadena de hashes no coincide (índice alterado o con líneas retiradas)")
        previous = _line_hash(raw)
        problems += _verify_entry(root, entry, label)
        seen.add(entry.get("dir"))
    for child in sorted(root.iterdir()):
        if child.name not in KINDS and child.name not in (INDEX, INDEX + ".lock"):
            problems.append(f"{child.name}: elemento ajeno en la raíz de evidencias")
    for kind in KINDS:
        base = root / kind
        if base.is_symlink():
            problems.append(f"{kind}: es un enlace simbólico, las evidencias podrían estar fuera de la raíz")
            continue
        if not base.exists():
            continue
        if stat.S_IMODE(base.stat().st_mode) != 0o700 or base.stat().st_uid != os.getuid():
            problems.append(f"{kind}: permisos o propietario del directorio de tipo")
        for child in sorted(base.iterdir()):
            if child.name.startswith(".tmp-"):
                problems.append(f"{kind}/{child.name}: escritura incompleta (no se usó)")
            elif f"{kind}/{child.name}" not in seen:
                problems.append(f"{kind}/{child.name}: evidencia sin entrada en el índice")
    return problems


def _verify_entry(root, entry, label):
    problems = []
    directory = root / str(entry.get("dir", "?"))
    if not directory.is_dir() or directory.is_symlink() or Path(entry.get("dir", "")).parts[:1] != (entry.get("kind"),):
        return [f"{label}: falta el directorio {entry.get('dir')} o no corresponde a su tipo"]
    if stat.S_IMODE(directory.stat().st_mode) != 0o700 or directory.stat().st_uid != os.getuid():
        problems.append(f"{label}: permisos o propietario del directorio")
    names = sorted(p.name for p in directory.iterdir())
    if names != sorted(FILES):
        problems.append(f"{label}: ficheros {names}, se esperaban {sorted(FILES)}")
    contents = {}
    for filename, field in zip(FILES, ("report_sha256", "binding_sha256")):
        path = directory / filename
        if not path.is_file() or path.is_symlink():
            problems.append(f"{label}: falta {filename}")
            continue
        if stat.S_IMODE(path.stat().st_mode) != 0o600:
            problems.append(f"{label}: permisos de {filename}")
        data = path.read_bytes()
        contents[filename] = data
        if hashlib.sha256(data).hexdigest() != entry.get(field):
            problems.append(f"{label}: {filename} no coincide con el índice (alterado o incompleto)")
    if "binding.json" in contents:
        try:
            binding = json.loads(contents["binding.json"])
            _validate_binding(binding)
        except (ValueError, EvidenceError) as exc:
            problems.append(f"{label}: binding no válido ({exc})")
        else:
            if binding["report_sha256"] != entry.get("report_sha256"):
                problems.append(f"{label}: el binding cita otro informe")
            if entry.get("kind") == "promotable" and not binding["promotable"]:
                problems.append(f"{label}: evidencia promovible cuyo binding no lo es")
    return problems


def require_consistent(root=None):
    problems = verify(root)
    if problems:
        raise EvidenceError("; ".join(problems))


def locate(report_sha256, root=None):
    """The verified entry whose report has that hash (what a registry entry cites as `evidence_sha256`).
    Raises when the store is inconsistent or the hash is unknown: a citation is never taken on trust."""
    root = _check_root(root or default_root())
    require_consistent(root)
    for _, entry in _entries(root):
        if entry["report_sha256"] == report_sha256:
            return {**entry, "path": str(root / entry["dir"])}
    raise EvidenceError("Ninguna evidencia almacenada tiene ese SHA-256")


def retention(root=None, now=None, registry=None):
    """Classify what the store holds. It deletes nothing, ever: the verdict is for a human to act on."""
    root = _check_root(root or default_root())
    now = time.time() if now is None else now
    registry = trial_capabilities.load() if registry is None else registry
    cited = {e.get("evidence_sha256") for e in registry["capabilities"].values() if isinstance(e, dict)}
    out = []
    for _, entry in _entries(root):
        age = (now - time.mktime(time.strptime(entry["created_at"], "%Y%m%dT%H%M%SZ")) + time.timezone) / 86400
        status = ("referenced: keep" if entry["report_sha256"] in cited
                  else "unreferenced, under 90 days: keep" if age < RETENTION_DAYS
                  else "unreferenced, 90 days or more: eligible for manual removal")
        out.append({"id": entry["id"], "kind": entry["kind"], "age_days": round(age, 1), "retention": status})
    return out
