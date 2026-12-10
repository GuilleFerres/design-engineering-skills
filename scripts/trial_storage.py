#!/usr/bin/env python3
"""Private persistent trial evidence, append-only checkpoints and offline recovery."""
import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from pathlib import Path

import skills

try:
    import fcntl
except ImportError:
    fcntl = None

ENV = "DES_TRIAL_STORAGE_DIR"
TRIAL = re.compile(r"des-trial-[A-Za-z0-9_-]+\Z")
CHECKPOINT = re.compile(r"[0-9]{6}\.json\Z")
REQUIRED = {"metadata.json", "prompt.txt", "before.json", "stdout.jsonl",
            "stderr.log", "observations.json", "changes.json", "execution.json", "results.json"}
IDENTITY = {"case_id", "fixture_revision", "skill_revision", "source_commit"}
STAGES = {"allocated", "prepared", "executed", "blocked", "incomplete", "analyzed",
          "recovered_partial", "sealed", "recovered"}


def canonical(value):
    path = Path(value).expanduser().absolute()
    skills.require(".." not in path.parts, "Ruta con traversal no permitida")
    for p in (path, *path.parents):
        skills.require(not p.is_symlink(), "Ruta simbólica no permitida: " + str(p))
        if p.exists():
            info = p.lstat()
            skills.require(stat.S_ISDIR(info.st_mode) and
                           (info.st_mode & 0o022 == 0 or info.st_mode & stat.S_ISVTX),
                           "Ancestro de almacenamiento inseguro: " + str(p))
    return path


def overlaps(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def private_dir(path):
    info = path.lstat()
    skills.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                   and info.st_mode & 0o077 == 0, "Directorio privado requerido (0700): " + str(path))
    return path


def configured_root(value=None):
    skills.require(fcntl is not None, "Almacenamiento privado requiere POSIX")
    root = canonical(value or os.environ.get(ENV) or
                     Path.home().resolve() / ".local/share/design-engineering-skills/trials")
    home = Path.home().resolve()
    protected = [skills.ROOT.resolve(), (home / ".claude").resolve(), (home / ".cursor").resolve()]
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        protected.append(Path(os.environ["CLAUDE_CONFIG_DIR"]).expanduser().resolve())
    temporary = [Path(p).resolve() for p in ("/tmp", "/var/tmp", tempfile.gettempdir())]
    skills.require(not home.is_relative_to(root) and not any(overlaps(root, p) for p in protected)
                   and not any(root.is_relative_to(p) for p in temporary),
                   "Almacén coincide con repositorio, configuración, HOME o directorio temporal")
    return root


def store(root, create=False):
    skills.require(fcntl is not None, "Almacenamiento privado requiere POSIX")
    root = canonical(root)
    skills.require(not overlaps(root, skills.ROOT.resolve()) and not Path.home().resolve().is_relative_to(root),
                   "Almacén coincide con repositorio o HOME")
    if create:
        with private_umask():
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return private_dir(root)


@contextmanager
def private_umask():
    old = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(old)


@contextmanager
def private_open(path):
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags | getattr(os, "O_NOFOLLOW", 0), 0o600)) as f:
        try:
            yield f
        finally:
            f.flush()
            os.fsync(f.fileno())


def evidence_dir(trial):
    # Historical paths may have a system-level alias (e.g. /tmp on macOS).
    trial = Path(trial)
    skills.require(not trial.is_symlink(), "Ensayo simbólico no permitido")
    trial = trial.resolve(strict=True)
    skills.require(TRIAL.fullmatch(trial.name) and trial.is_dir()
                   and not overlaps(trial, skills.ROOT.resolve()), "Directorio de ensayo inválido")
    evidence = trial / "evidence"
    skills.require(evidence.is_dir() and not evidence.is_symlink(), "Evidence inválido")
    return evidence


def managed(trial):
    return os.path.lexists(trial / "storage")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def initialize(trial):
    private_dir(trial)
    folder = trial / "storage"
    folder.mkdir(mode=0o700, exist_ok=True)
    private_dir(folder)
    # Exclusive creation; a crash before this step can be recovered explicitly.
    try:
        fd = os.open(folder / "lock", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    sync_dir(folder)
    sync_dir(trial)


@contextmanager
def locked(trial, exclusive=True):
    skills.require(fcntl is not None, "Bloqueo de evidencias requiere POSIX")
    private_dir(trial)
    folder = private_dir(trial / "storage")
    fd = os.open(folder / "lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        skills.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                       and info.st_nlink == 1 and info.st_mode & 0o077 == 0, "Lock inválido")
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise skills.Invalid("Ensayo ocupado; no inspeccionar ni recuperar mientras se escribe") from None
        yield
    finally:
        os.close(fd)


def allocate(root, name=None):
    root = store(root, create=True)
    if name is None:
        trial = Path(tempfile.mkdtemp(prefix="des-trial-", dir=root))
    else:
        skills.require(TRIAL.fullmatch(name), "Identificador inválido")
        trial = root / name
        trial.mkdir(mode=0o700)  # Collision is always an error, even for identical bytes.
    (trial / "evidence").mkdir(mode=0o700)
    initialize(trial)
    sync_dir(root)
    return trial


def fingerprint(path, destination=None, durable=False):
    """Stream regular single-link files; reject special files and concurrent changes."""
    initial = path.lstat()
    skills.require(stat.S_ISREG(initial.st_mode), "Archivo de evidencia no regular: " + path.name)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        before = os.fstat(source.fileno())
        skills.require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                       and before.st_uid == os.getuid() and before.st_mode & 0o022 == 0,
                       "Archivo de evidencia inseguro: " + path.name)
        digest, size = hashlib.sha256(), 0
        with (destination.open("xb") if destination is not None else nullcontext(None)) as out:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
                if out is not None:
                    out.write(chunk)
            if out is not None:
                out.flush()
                os.fsync(out.fileno())
        if durable:
            os.fsync(source.fileno())
        after = os.fstat(source.fileno())
        current = path.lstat()
        keys = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        skills.require(keys(initial) == keys(before) == keys(after) == keys(current) and size == before.st_size,
                       "Evidencia modificada durante lectura: " + path.name)
    return {"sha256": digest.hexdigest(), "bytes": size}


def file_map(trial, durable=False):
    evidence = evidence_dir(trial)
    private_dir(evidence.parent)
    info = evidence.lstat()
    skills.require(info.st_uid == os.getuid() and info.st_mode & 0o022 == 0,
                   "Directorio de evidencia inseguro")
    result = {}
    for path in sorted(evidence.iterdir()):
        skills.require(len(skills.relative(path.name)) == 1, "Nombre de evidencia inválido")
        result[path.name] = fingerprint(path, durable=durable)
    skills.validate_paths(result)
    return result


def read_object(path):
    obj = skills.read_json(path)
    skills.require(isinstance(obj, dict), "Objeto JSON requerido: " + path.name)
    return obj


def trace_check(trial, files):
    if "analysis.json" in files:
        report = read_object(trial / "evidence/analysis.json")
        skills.require("stdout.jsonl" in files and report.get("trace_sha256") == files["stdout.jsonl"]["sha256"],
                       "SHA-256 de traza no coincide con análisis")


def identity(trial, files):
    if "metadata.json" not in files:
        return {}
    meta = read_object(trial / "evidence/metadata.json")
    return {k: meta[k] for k in sorted(IDENTITY) if k in meta}


def merge_identity(prior, new):
    skills.require(isinstance(new, dict) and new.keys() <= IDENTITY
                   and all(isinstance(v, str) and v for v in new.values())
                   and all(new[k] == prior[k] for k in new.keys() & prior.keys()),
                   "Identidad de ensayo incoherente")
    return {**prior, **new}


def history(trial):
    folder = private_dir(trial / "storage")
    previous, recorded, docs, known = None, {}, [], {}
    for path in sorted(folder.iterdir()):
        if path.name == "lock" or path.name.startswith(".pending-"):
            continue  # Interrupted atomic publications stay private; never treated as checkpoints.
        skills.require(CHECKPOINT.fullmatch(path.name), "Archivo desconocido en almacenamiento")
        fingerprint(path)
        raw = skills.regular(path)
        doc = read_object(path)
        skills.require(type(doc.get("schema_version")) is int and doc["schema_version"] == 1
                       and doc.get("trial_id") == trial.name and doc.get("stage") in STAGES
                       and type(doc.get("sequence")) is int and doc["sequence"] == len(docs) + 1
                       and path.name == f"{len(docs)+1:06d}.json"
                       and doc.get("previous_sha256") == previous, "Cadena de inventario inválida")
        files = doc["files"]
        skills.require(isinstance(files, dict) and all(files.get(k) == v for k, v in recorded.items()),
                       "Inventario anterior alterado")
        for name, item in files.items():
            skills.require(len(skills.relative(name)) == 1 and isinstance(item, dict)
                           and set(item) == {"sha256", "bytes"}
                           and isinstance(item["sha256"], str) and re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
                           and type(item["bytes"]) is int and item["bytes"] >= 0, "Huella de evidencia inválida")
        known = merge_identity(known, doc["identity"])
        skills.require(known == doc["identity"], "Identidad anterior ausente")
        recorded = files
        previous = skills.sha(raw)
        docs.append(doc)
    return docs, previous, recorded


def inspect(trial):
    files = file_map(trial)
    trace_check(trial, files)
    docs, head, recorded = history(trial) if managed(trial) else ([], None, {})
    skills.require(all(files.get(k) == v for k, v in recorded.items()), "Evidencia sellada ausente o alterada")
    execution = read_object(trial / "evidence/execution.json") if "execution.json" in files else {}
    info = merge_identity(docs[-1]["identity"] if docs else {}, identity(trial, files))
    return {"trial_id": trial.name, **info, "files": files,
            "execution_status": execution.get("status"),
            "checkpoint_sha256": head,
            "checkpoint": docs[-1]["stage"] if docs else None,
            "integrity": "verified" if docs and files == recorded else "unsealed" if managed(trial) else "legacy",
            "missing_execution_files": sorted(REQUIRED - files.keys())}


def publish(path, doc):
    # Exclusive atomic publication on the same filesystem; no replacement.
    fd, name = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(skills.json_bytes(doc))
            out.flush()
            os.fsync(out.fileno())
        os.link(name, path, follow_symlinks=False)
        os.unlink(name)
        sync_dir(path.parent)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def checkpoint(trial, stage, case_id=None, source=None):
    # Caller holds the exclusive lock; seal only quiescent files, never active streams.
    files = file_map(trial, durable=True)
    trace_check(trial, files)
    docs, prev, recorded = history(trial)
    skills.require(all(files.get(k) == v for k, v in recorded.items()), "No sobrescribir evidencias selladas")
    skills.require(stage in STAGES, "Etapa de almacenamiento inválida")
    info = merge_identity(docs[-1]["identity"] if docs else {}, identity(trial, files))
    if case_id is not None:
        skills.require(info.get("case_id", case_id) == case_id, "Identidad de ensayo incoherente")
        info.setdefault("case_id", case_id)
    doc = {"schema_version": 1, "trial_id": trial.name, "sequence": len(docs)+1,
           "previous_sha256": prev, "stage": stage, "identity": info, "files": files}
    if source is not None:
        doc["source"] = source
    sync_dir(trial / "evidence")
    publish(trial / "storage" / f"{doc['sequence']:06d}.json", doc)
    return doc


def finish_publication(trial):
    """Repair the narrow crash window after link() and before unlink()."""
    folder = trial / "storage"
    published = [p for p in folder.iterdir() if CHECKPOINT.fullmatch(p.name)]
    for path in folder.glob(".pending-*"):
        info = path.lstat()
        if not (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_nlink == 2 and info.st_mode & 0o077 == 0):
            continue
        matches = [p for p in published if not p.is_symlink() and p.is_file()
                   and (p.lstat().st_dev, p.lstat().st_ino) == (info.st_dev, info.st_ino)]
        if len(matches) == 1:
            # Only the private staging alias, never a published checkpoint or evidence.
            path.unlink()
            sync_dir(folder)


def seal(trial):
    evidence = evidence_dir(trial)
    trial = evidence.parent
    private_dir(trial)
    legacy = not managed(trial)
    if legacy:
        inspect(trial)  # Reject corrupt historical input before adding any checkpoint.
    initialize(trial)
    with locked(trial):
        finish_publication(trial)
        report = inspect(trial)
        if report["integrity"] == "verified":
            return report
        stage = "recovered_partial" if report["missing_execution_files"] else "sealed"
        checkpoint(trial, stage, source={"integrity": "legacy"} if legacy else None)
        return inspect(trial)


def recover(source, root):
    source = evidence_dir(source).parent
    root = canonical(root)
    skills.require(not overlaps(source, root) or source.parent == root, "Destino de recuperación dentro del origen")
    root = store(root, create=True)
    # Source is never changed. For unmanaged historical trials the operator must ensure quiescence.
    with (locked(source, exclusive=False) if managed(source) else nullcontext()):
        original = inspect(source)
        skills.require(original["integrity"] != "unsealed", "Sellar evidencias nuevas antes de copiar")
        dest = allocate(root, source.name)
        with locked(dest), private_umask():
            for name, expected in original["files"].items():
                actual = fingerprint(source / "evidence" / name, dest / "evidence" / name)
                skills.require(actual == expected, "Origen cambiado durante recuperación")
            skills.require(inspect(source) == original, "Origen cambiado durante recuperación")
            if managed(source):
                docs, _, _ = history(source)
                for doc in docs:
                    name = f"{doc['sequence']:06d}.json"
                    fingerprint(source / "storage" / name, dest / "storage" / name)
                skills.require(history(dest)[1] == original["checkpoint_sha256"], "Cadena copiada diferente")
            checkpoint(dest, "recovered_partial" if original["missing_execution_files"] else "recovered",
                       case_id=original.get("case_id"),
                       source={"trial_id": source.name, "integrity": original["integrity"],
                               "checkpoint_sha256": original["checkpoint_sha256"]})
            return inspect(dest)


def inventory(root):
    root = store(root)
    reports = []
    for trial in sorted(root.iterdir()):
        if not TRIAL.fullmatch(trial.name):
            continue
        try:
            evidence_dir(trial)
            with (locked(trial, exclusive=False) if managed(trial) else nullcontext()):
                reports.append(inspect(trial))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            reports.append({"trial_id": trial.name, "integrity": "unavailable", "error": str(exc)})
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-dir", type=Path)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("inventory")
    for action in ("verify", "seal", "recover"):
        sub = subs.add_parser(action)
        sub.add_argument("trial", type=Path)
    args = parser.parse_args()
    try:
        with private_umask():
            if args.action == "inventory":
                report = inventory(configured_root(args.storage_dir))
                code = int(any(r["integrity"] == "unavailable" for r in report))
            elif args.action == "recover":
                report = recover(args.trial, configured_root(args.storage_dir))
                code = 0
            elif args.action == "seal":
                report = seal(args.trial)
                code = 0
            else:
                trial = evidence_dir(args.trial).parent
                with (locked(trial, exclusive=False) if managed(trial) else nullcontext()):
                    report = inspect(trial)
                code = int(report["integrity"] != "verified")
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return code
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
