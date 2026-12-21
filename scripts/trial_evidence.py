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
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import sys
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
                    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abeprs]-[A-Za-z0-9-]{10,}"
                    r"|AIza[0-9A-Za-z_-]{20,}|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"
                    r"|(?i:authorization)\s*[:=]\s*(Basic|Digest|Token|Negotiate)\s+\S{6,}|(?i:cookie)\s*[:=]\s*\S+=\S+"
                    r"|sk_(live|test)_[A-Za-z0-9]{8,}|npm_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{10,}|ya29\.[A-Za-z0-9_-]{10,}"
                    r"|hooks\.slack\.com/services/\S+|[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@|(?i:bearer)\s+[A-Za-z0-9._-]{12,}"
                    r"|(?i:api[_-]?key|passw(or)?d|pwd|passphrase|secret|token|aws_secret_access_key|credential|private[_-]?key)"
                    r"\s*[:=]\s*\S{3,})")
HOME_FORMS = re.compile(r"(^|[\s\"'=:(,\[])~(/|$)")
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
            if isinstance(v, (str, int, float)):
                yield f"{k}: {v}"                    # a key and its value are read together: {"password": "x"} is a secret
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def refuse_secrets(*documents):
    """Fail closed on anything that looks like a credential or carries the user's home path."""
    home = str(Path.home())
    for text in (s for d in documents for s in _strings(d)):
        if SECRET.search(text):
            raise EvidenceError("El contenido parece contener un secreto o una credencial")
        normalized = re.sub(r"/{2,}", "/", text)
        user = re.escape(Path.home().name)
        if len(home) > 1 and (home in text or home in normalized or re.search(rf"(?:/home|/Users)/{user}(?:/|$|\W)", normalized)
                              or HOME_FORMS.search(text)):
            raise EvidenceError("El contenido contiene la ruta del usuario")


ANCHOR_ENV = "DES_EVIDENCE_ANCHOR"
QUARANTINE = "quarantine"


def _anchor_location(anchor, root):
    """The external reference file, or None when none is configured. It must live outside the store and the repository."""
    location = anchor if anchor is not None else os.environ.get(ANCHOR_ENV)
    if not location:
        return None
    path = Path(location)
    if not path.is_absolute():
        raise EvidenceError("La referencia externa debe ser una ruta absoluta")
    resolved = path.parent.resolve() / path.name
    if resolved.is_relative_to(root) or resolved.is_relative_to(skills.ROOT):
        raise EvidenceError("La referencia externa no puede estar dentro del almacén ni del repositorio")
    return resolved


def read_anchor(path):
    """The last record of an external reference file. Strict: anything unreadable is an error, never a pass."""
    try:
        lines = Path(path).read_bytes().splitlines()
        records = [json.loads(line) for line in lines]
        if not records:
            raise IndexError
    except (OSError, ValueError, IndexError):
        raise EvidenceError("La referencia externa no se puede leer") from None
    for record in records:
        if (not isinstance(record, dict) or set(record) != {"schema_version", "seq", "head", "at"}
                or record["schema_version"] != SCHEMA_VERSION or type(record["seq"]) is not int or record["seq"] < 0
                or not re.fullmatch(r"[0-9a-f]{64}", str(record["head"])) or not isinstance(record["at"], str)):
            raise EvidenceError("La referencia externa no tiene el formato esperado")
    return max(records, key=lambda record: record["seq"])      # a stale line appended last cannot hide a truncation


def anchor_record(root=None):
    """What to keep outside the machine (or at least outside this user's reach): the length and head hash of the chain."""
    root = _check_root(root or default_root())
    entries = _entries(root)
    return {"schema_version": SCHEMA_VERSION, "seq": len(entries),
            "head": _line_hash(entries[-1][0]) if entries else GENESIS, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def _append_anchor(location, record):
    fd = os.open(location, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (json.dumps(record, sort_keys=True) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def _check_anchor(entries, location):
    try:
        record = read_anchor(location)
    except EvidenceError as exc:
        return [f"referencia externa: {exc}"]
    if len(entries) < record["seq"]:
        return [f"el índice tiene {len(entries)} entradas y la referencia externa recuerda {record['seq']}: "
                "se han quitado entradas del final o evidencias"]
    if record["seq"] and _line_hash(entries[record["seq"] - 1][0]) != record["head"]:
        return [f"la entrada {record['seq']} ya no es la que la referencia externa recuerda (historia reescrita)"]
    return []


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
    if not re.fullmatch(r"[0-9a-f]{40}", str(binding["commit"])):
        raise EvidenceError("El commit del binding no es un identificador de 40 hexadecimales")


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
    with _exclusive(root):      # from the first directory to the index line: a quarantine never sees a write in flight
        return _write_locked(root, kind, pending, final, name, entry_id, created, report, binding_bytes, binding,
                             report_sha, binding_sha)


@contextlib.contextmanager
def _exclusive(root):
    lock = os.open(root / (INDEX + ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def _write_locked(root, kind, pending, final, name, entry_id, created, report, binding_bytes, binding, report_sha, binding_sha):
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
    location = _anchor_location(None, root)
    _append_index(root, {"id": entry_id, "kind": kind, "dir": f"{kind}/{name}", "created_at": created,
                         "commit": binding["commit"], "report_sha256": report_sha, "binding_sha256": binding_sha})
    if location is not None:
        try:
            _append_anchor(location, anchor_record(root))
        except OSError as exc:
            raise EvidenceError(f"La evidencia {entry_id} se guardó pero la referencia externa no se pudo actualizar: {exc}") from None
    return {"id": entry_id, "dir": str(final), "report_sha256": report_sha, "binding_sha256": binding_sha,
            "promotable": binding["promotable"]}


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _append_index(root, entry):
    """Append-only, chained to the previous line. The caller holds the exclusive lock (`_exclusive`)."""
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


def verify(root=None, anchor=None):
    """Every inconsistency found, as a list of messages (empty means consistent). Never repairs anything.
    With an external reference (argument or $DES_EVIDENCE_ANCHOR) it also detects a truncated or rewritten tail."""
    root = _check_root(root or default_root())
    problems = []
    try:
        location = _anchor_location(anchor, root)
    except EvidenceError as exc:
        return [str(exc)]
    if not root.exists():
        if location is not None and location.exists():
            problems += _check_anchor([], location)
        return problems
    info = root.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        problems.append("la raíz de evidencias no es del usuario con permisos 0700")
    try:
        entries = _entries(root)
    except EvidenceError as exc:
        return problems + [str(exc)]
    if location is not None:
        problems += _check_anchor(entries, location)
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
        if child.name not in KINDS and child.name not in (INDEX, INDEX + ".lock", QUARANTINE):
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


def require_consistent(root=None, anchor=None):
    problems = verify(root, anchor)
    if problems:
        raise EvidenceError("; ".join(problems))


def quarantine_incomplete(root=None):
    """Recovery of an interrupted write that is neither a reconstruction nor a promotion: leftovers (`.tmp-*`
    and directories without an index line) are MOVED to `quarantine/`, never indexed, never given a binding
    and never promoted. After that `verify` can pass again, and `locate` still cannot find what was moved."""
    root = _check_root(root or default_root())
    _private_dir(root)
    with _exclusive(root):      # a write in progress (directory renamed, not yet indexed) is never taken for a leftover
        return _quarantine_locked(root)


def _quarantine_locked(root):
    indexed = {entry.get("dir") for _, entry in _entries(root)}
    moved = []
    for kind in KINDS:
        base = root / kind
        if base.is_symlink() or not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if f"{kind}/{child.name}" in indexed or child.is_symlink():
                continue
            _private_dir(root / QUARANTINE)
            target = root / QUARANTINE / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{kind}-{child.name.lstrip('.')}"
            os.rename(child, target)
            moved.append(target.name)
    return moved


def locate(report_sha256, root=None, anchor=None):
    """The verified entry whose report has that hash (what a registry entry cites as `evidence_sha256`).
    Raises when the store is inconsistent or the hash is unknown: a citation is never taken on trust."""
    root = _check_root(root or default_root())
    require_consistent(root, anchor)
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


def check_citation(name, entry, *, root=None, anchor=None, current_detectors=None):
    """Reasons why a verified registry entry is not backed by stored evidence (empty list: it is). Used by the gate.

    The store must be consistent (and, when an external reference exists, agree with it); the cited report must be
    in it as `promotable`; and its binding must say the same as the registry about profile, fingerprint, clean tree,
    detectors and commit. Nothing here repairs, reconstructs or promotes anything."""
    if not (anchor or os.environ.get(ANCHOR_ENV)):
        return [f"No hay referencia externa del hash de cabeza configurada ({ANCHOR_ENV}): sin ella no se detecta una cola "
                f"quitada del almacén: {name}"]
    try:
        found = locate(entry["evidence_sha256"], root, anchor)
        binding = json.loads((Path(found["path"]) / "binding.json").read_bytes())
        _validate_binding(binding)
    except (EvidenceError, OSError, ValueError, KeyError) as exc:
        return [f"Evidencia no verificable ({exc}): {name}"]
    reasons = []
    if found["kind"] != "promotable" or not binding["promotable"] or not binding["tree_clean"]:
        reasons.append(f"La evidencia citada no es promovible con el árbol limpio: {name}")
    if binding["fingerprint"] != entry["fingerprint"]:
        reasons.append(f"La huella de la evidencia no es la del registro: {name}")
    if binding["profile_digests"] != entry["profile_digests"]:
        reasons.append(f"Los perfiles de la evidencia no son los del registro: {name}")
    if binding["reference_profile_digests"] != entry["profile_digests"]:
        reasons.append(f"El perfil medido no era el de referencia: {name}")
    detectors = current_detectors if current_detectors is not None else {
        n: hashlib.sha256((trial_capabilities.HERE / n).read_bytes()).hexdigest() for n in binding["detector_sha256"]}
    if binding["detector_sha256"] != detectors:
        reasons.append(f"Los detectores han cambiado desde la medición: {name}")
    ancestor = _git("merge-base", "--is-ancestor", "--", binding["commit"], "HEAD")
    if ancestor is None:
        reasons.append(f"El commit de la evidencia no está en la historia actual: {name}")
    return reasons


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Almacén de evidencias: comprobar, exportar la referencia externa, poner en cuarentena")
    parser.add_argument("command", choices=("verify", "anchor", "quarantine"))
    parser.add_argument("--anchor", help="fichero de referencia externa (absoluto, fuera del almacén y del repositorio)")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            problems = verify(None, args.anchor)
            print("\n".join(problems) or "Almacén consistente")
            return 1 if problems else 0
        if args.command == "anchor":
            print(json.dumps(anchor_record(), sort_keys=True))
            return 0
        print("\n".join(quarantine_incomplete()) or "Nada que poner en cuarentena")
        return 0
    except EvidenceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
