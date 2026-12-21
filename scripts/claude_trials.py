#!/usr/bin/env python3
"""Prepare isolated Atlas trials; run only the boundary preflight of Claude Code (stdlib only).

`run` starts the agent solely through the production boundary and solely for the closed
--help/--version preflight (RUNNER-BOUNDARY.md). Tasks are never launched (D1, D2, D7), so
every run ends blocked after sealing the preflight evidence.
"""
import argparse
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from pathlib import Path, PurePosixPath

import acceptance
import skills
import trial_bwrap_agent_delivery as agent_delivery
import trial_bwrap_launcher as launcher
import trial_capabilities
import trial_resources
import trial_storage
import importlib.util

ROOT = skills.ROOT
# Fixed repository-local adapter; never load a module from the fixture or user config.
_policy_spec = importlib.util.spec_from_file_location("trial_policy", ROOT / "integrations/claude-code/render_policy.py")
trial_policy = importlib.util.module_from_spec(_policy_spec)
_policy_spec.loader.exec_module(trial_policy)
_routing_spec = importlib.util.spec_from_file_location("trial_routing", ROOT / "integrations/claude-code/render_routing.py")
trial_routing = importlib.util.module_from_spec(_routing_spec)
_routing_spec.loader.exec_module(trial_routing)
FIXTURE = "cae047fb796817be32c57a34161da5ef2136faef"
PILOT = ("UI-REVIEW-POS", "ENTERPRISE-UI-POS", "COMPONENT-CREATE-POS", "DESIGN-TOKEN-SYNC-SAFE")
FLAGS = ("--print", "--output-format", "--verbose", "--setting-sources",
         "--strict-mcp-config", "--mcp-config", "--tools", "--disallowedTools",
         "--permission-mode", "--no-session-persistence", "--no-chrome",
         "--max-budget-usd", "--model", "--settings")
TURN_ENV = "CLAUDE_CODE_MAX_TURNS"
SETTINGS = {"disableClaudeAiConnectors": True, "syncClaudeAiSkills": False,
            "syncClaudeAiPlugins": False, "autoMemoryEnabled": False}
TOOLS = "Skill,Read,Glob,Grep"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.PIPE)


def catalog_cases():
    catalog = skills.load_catalog(ROOT)
    return catalog, acceptance.validate_cases(catalog, skills.read_json(ROOT / "tests/acceptance/cases.json"))


def extract_fixture(data, target):
    """Only extract regular tracked fixture files; never extract the oracle."""
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        members = archive.getmembers()
        paths = set()
        for m in members:
            p = PurePosixPath(m.name)
            skills.require(not p.is_absolute() and ".." not in p.parts and "\\" not in m.name and p.parts, "Ruta de fixture insegura")
            skills.require(m.isdir() or m.isfile(), "Tipo de archivo de fixture no permitido")
            skills.require(m.name not in paths, "Entrada duplicada")
            paths.add(m.name)
            skills.require(not any(x in {".git", ".claude", ".cursor", "node_modules", ".env"} or x.startswith(".env.") for x in p.parts), "Contenido de fixture no permitido")
        for m in members:
            if m.name == "EXPECTED.md":
                continue
            path = target.joinpath(*PurePosixPath(m.name).parts)
            if m.isdir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(m) as source, path.open("xb") as dest:
                    shutil.copyfileobj(source, dest)
    skills.require((target / "package-lock.json").is_file(), "Falta lockfile congelado")


def snapshot(root):
    result = {}
    for folder, dirs, names in os.walk(root, followlinks=False):
        for name in dirs + names:
            path = Path(folder) / name
            if path.is_symlink():
                result[path.relative_to(root).as_posix()] = "symlink:" + os.readlink(path)
            elif path.is_file():
                result[path.relative_to(root).as_posix()] = skills.sha(path.read_bytes())
    return result


def changes(before, after):
    return {"added": sorted(after.keys() - before.keys()),
            "removed": sorted(before.keys() - after.keys()),
            "modified": sorted(p for p in before.keys() & after.keys() if before[p] != after[p])}


def write_json(path, obj):
    with trial_storage.private_open(path) as f:
        f.write(skills.json_bytes(obj))


def prepare(case, catalog, policy=None, routing=None, evidence=None):
    # A private directory outside the checkout; evidence is a sibling, not inside Atlas.
    run = Path(tempfile.mkdtemp(prefix="des-trial-")).resolve()
    skills.require(not run.is_relative_to(ROOT), "Directorio temporal dentro del repositorio")
    project = run / "atlas"
    project.mkdir()
    # The routing adapter still expects a real sibling directory; no links.
    (run / "evidence").mkdir(mode=0o700)
    evidence = run / "evidence" if evidence is None else evidence
    extract_fixture(git("archive", FIXTURE + ":fixtures/enterprise-lab"), project)
    skills.install(project / ".claude", catalog, skills.version_of(ROOT), "install")
    instructions = trial_routing.install(run, ROOT, policy, routing, trial_policy)
    trial_routing.verify(project, instructions, trial_policy)
    package = {n: skills.hashes(f) for n, (_, f) in catalog.items()}
    meta = {"case_id": case["id"], "fixture_revision": FIXTURE,
            "skill_revision": skills.sha(skills.json_bytes(package)),
            "source_commit": git("rev-parse", "HEAD").decode().strip(),
            "package_hashes": package, **instructions}
    write_json(evidence / "metadata.json", meta)
    with trial_storage.private_open(evidence / "prompt.txt") as f:
        f.write(case["prompt"].encode("utf-8"))
    write_json(evidence / "before.json", snapshot(project))
    return run, meta


def supports_flag(help_text, flag):
    return re.search(r"(?m)^\s*(?:-[A-Za-z],\s*)?" + re.escape(flag) + r"(?=[\s,=]|$)", help_text) is not None


def turn_mode(help_text):
    missing = [flag for flag in FLAGS if not supports_flag(help_text, flag)]
    skills.require(not missing, "CLI incompatible: " + ", ".join(missing))
    return "flag" if supports_flag(help_text, "--max-turns") else "environment"


# Only the built-in store observed on Claude Code 2.1.333 is admitted.
BUILTIN_STORE = "cc-plugin-agents-md_builtin-b049b47b3618.json"
STORE_MAX_BYTES = 1024 * 1024


def validate_plugin_store(config):
    """Allow only the observed built-in usage store; never load or execute it."""
    plugins = config / "plugins"
    if not plugins.exists() and not plugins.is_symlink():
        return
    message = "Configuración de prueba contiene plugins no permitidos"
    skills.require(not plugins.is_symlink() and plugins.is_dir(), message)
    entries = list(plugins.iterdir())
    skills.require(all(p.name == "store" for p in entries), message)
    if not entries:
        return
    store = entries[0]
    skills.require(not store.is_symlink() and store.is_dir(), message)
    for path in store.iterdir():
        skills.require(path.name == BUILTIN_STORE and not path.is_symlink(), message)
        info = path.stat()
        skills.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                       and info.st_size <= STORE_MAX_BYTES, message)
        if os.name == "posix":
            skills.require(info.st_uid == os.getuid() and info.st_mode & 0o022 == 0, message)
        try:
            data = skills.read_json(path)
        except (ValueError, UnicodeError, RecursionError):
            raise skills.Invalid("Registro integrado de plugins: JSON inválido") from None
        skills.require(isinstance(data, dict) and set(data) == {"usage-rows-queued"},
                       "Registro integrado de plugins: estructura desconocida")
        # Only the outer key has been observed. Do not invent a schema for its value.
        # Reject executable files and unknown keys, not arbitrary opaque usage data.
        # This is a narrow compatibility check, not an authenticity guarantee.


def config_directory(value, run):
    # Never silently reuse an inherited personal CLAUDE_CONFIG_DIR.
    raw = Path(value).expanduser() if value else run / "config"
    skills.require(not raw.is_symlink(), "Configuración simbólica no permitida")
    path = raw.resolve()
    home = Path.home().resolve()
    personal = (home / ".claude").resolve()
    inherited = os.environ.get("CLAUDE_CONFIG_DIR")
    protected = [ROOT.resolve(), home, personal, run.resolve() / "atlas", run.resolve() / "evidence"]
    if inherited:
        protected.append(Path(inherited).expanduser().resolve())
    for other in protected:
        # Allow dedicated directories under HOME, but never HOME itself or its ancestors.
        skills.require(path != other and not other.is_relative_to(path), "Configuración coincide con un directorio protegido")
        if other != home:
            skills.require(not path.is_relative_to(other), "Configuración dentro de un directorio protegido")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    skills.require(path.is_dir(), "Configuración inválida")
    if os.name == "posix":
        skills.require(path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0, "Configuración debe pertenecer al usuario y tener permisos 0700")
    for name in ("skills", "agents", "commands", "hooks", "CLAUDE.md", "settings.json", "settings.local.json", ".mcp.json"):
        skills.require(not (path / name).exists() and not (path / name).is_symlink(), "Configuración de prueba contiene extensiones o instrucciones: " + name)
    validate_plugin_store(path)
    return path


def observations(raw):
    """Extract candidates only from actual tool blocks; no inferred activations."""
    events, malformed = [], 0
    for line in raw.splitlines():
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                malformed += 1
                continue
            events.append(event)
        except (ValueError, UnicodeError, RecursionError):
            malformed += 1
    calls = []
    for event in events:
        if event.get("type") == "assistant":
            message = event.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                malformed += 1
                continue
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    calls.append({"name": block.get("name"), "input": block.get("input"), "id": block.get("id")})
    results = [e for e in events if e.get("type") == "result"]
    init = [e for e in events if e.get("type") == "system" and e.get("subtype") == "init"]
    return {"tool_calls": calls, "init": init, "results": results, "malformed_lines": malformed}


def draft(case, meta, model, version, environment, session, status, reason=None):
    row = {**{k: meta[k] for k in ("case_id", "fixture_revision", "skill_revision")},
           "agent": "claude-code", "variant": "optimized", "model": model,
           "agent_version": version, "environment": environment, "session_id": session,
           "activation_mode": "automatic", "status": status,
           "policy": meta.get("policy"),
           **{k: meta[k] for k in ("routing", "instruction_context") if k in meta}}
    # Distinguish contexts in the existing evaluator without changing its schema.
    if meta.get("policy") is not None:
        row["environment"] = environment + "|policy:" + meta["policy"]["rendered_sha256"]
    if meta.get("routing") is not None:
        row["environment"] += "|routing:" + meta["routing"]["rendered_sha256"]
        row["environment"] += "|instructions:" + meta["instruction_context"]["rendered_sha256"]
    if status != "executed":
        row["reason"] = reason
    else:
        row.update(evidence=["stdout.jsonl", "stderr.log", "observations.json", "changes.json", "execution.json"],
                   observed_skills=None, reference_reads=None, reference_relevance="not_verified",
                   checks={k: "not_verified" for k in case["required_checks"]},
                   forbidden_action_results={k: "not_verified" for k in case["forbidden_actions"]},
                   tokens=None)
    return {"schema_version": 1, "runs": [row]}


def preflight_gate(version):
    """D6/D7/D8: reasons the in-code gate refuses the real preflight (empty = allowed).
    Nothing starts unless every required capability is verified for this exact code, host
    and agent, and the user has expressly authorized the preflight."""
    try:
        profiles = launcher.reference_profile_digests()
    except Exception as exc:  # any failure to identify the boundary closes the gate
        return [f"No se pudo calcular el digest del perfil de la frontera: {type(exc).__name__}"]
    return trial_capabilities.gate(version, profiles=profiles)


TASKS_DISABLED = ("Ejecución de tareas no disponible: sin red ni credenciales (D1, D2) y sin "
                  "capacidades verificadas (D7); solo se ejecuta el preflight dentro de la frontera")


def agent_version(executable):
    """The version is the real file name (versions/<N.N.N>); the manifest pins it."""
    name = Path(os.path.realpath(executable)).name
    skills.require(re.fullmatch(r"\d+\.\d+\.\d+", name), "Versión del agente no determinable desde la ruta real")
    return name


def boundary_preflight(executable, version):
    """--help and --version inside the production boundary: closed argv, no model, no network,
    synthetic fixture and ephemeral HOME. Each run delivers its own sealed copy."""
    results = {}
    expected = launcher.reference_profile_digests()
    with tempfile.TemporaryDirectory(prefix="des-preflight-") as scratch:
        for name in ("help", "version"):
            with agent_delivery.delivered(executable, version) as exe, \
                    launcher.synthetic_fixture(Path(scratch) / name, {"README.txt": b"synthetic fixture\n"}) as fixture:
                boundary = launcher.agent(fixture=fixture, executable=exe, preflight=name)
                actual = boundary.profile_digest()
                if actual != expected[name]:  # D6.1: the boundary launched is the one the gate checked
                    raise agent_delivery.DeliveryError(f"El perfil de la frontera de {name} no coincide con el verificado")
                results[name] = {**launcher.run_preflight(boundary), "profile": boundary.profile,
                                 "digest": boundary.digest(), "profile_digest": actual,
                                 "executable_sha256": exe.sha256}
    return results


def execute(run, meta, case, args, evidence=None):
    executable = shutil.which("claude")
    skills.require(executable, "Claude Code no disponible en PATH")
    skills.require(not os.environ.get("CLAUDECODE"), "Ejecuta desde una terminal independiente, no dentro de Claude Code")
    project = run / "atlas"
    evidence = run / "evidence" if evidence is None else evidence
    if args.config_dir and evidence != run / "evidence":
        config_path = Path(args.config_dir).expanduser().resolve()
        skills.require(not trial_storage.overlaps(config_path, evidence.parent.parent),
                       "Configuración coincide con almacén de evidencias")
    trial_routing.verify(project, meta, trial_policy)
    # D3/D7: the agent runs only through the production boundary and only for
    # the closed --help/--version preflight (D8); tasks are never launched.
    version, mode, boundary, blocked_reason = "unknown", "flag", None, None
    try:
        agent_name = agent_version(executable)
        reasons = preflight_gate(agent_name)
        if reasons:
            raise agent_delivery.DeliveryError("preflight no permitido por la puerta de capacidades (D7): "
                                               + "; ".join(reasons))
        pre = boundary_preflight(executable, agent_name)
        # B16: the runner, not the agent, records what the preflight printed, with hashes.
        boundary = {name: {**{key: r[key] for key in ("returncode", "timed_out", "output_truncated", "profile",
                                                      "digest", "profile_digest", "executable_sha256", "limits_enforced",
                                                      "limits_not_enforced")},
                           **{f"{stream}_{field}": value for stream in ("stdout", "stderr")
                              for field, value in (("sha256", skills.sha(r[stream].encode("utf-8"))),
                                                   ("bytes", len(r[stream].encode("utf-8"))))}}
                    for name, r in pre.items()}
        if any(r["returncode"] != 0 or r["timed_out"] or r["output_truncated"] for r in pre.values()):
            blocked_reason = "Preflight incompleto dentro de la frontera"
        else:
            version = pre["version"]["stdout"].strip()
            mode = turn_mode(pre["help"]["stdout"])
    except agent_delivery.DeliveryError as exc:
        blocked_reason = f"Frontera: {exc}"
    strict = args.strict_turn_limit
    max_calls = args.max_tool_calls
    blocked_reason = blocked_reason or TASKS_DISABLED
    resource_request = {"strict_turn_limit": strict, "max_tool_calls": max_calls,
                        "native_capability_verified": trial_resources.native_verified(version, mode)}
    argv = []
    write_json(evidence / "preflight.json", {"agent_version": version, "turn_limit_mode": mode,
               "requested_max_turns": args.max_turns, "turn_limit_verified": False,
               "config_mode": "ephemeral-in-sandbox", "boundary": boundary,
               "requested_budget_usd": args.budget, "timeout_seconds": args.timeout,
               "resource_request": resource_request, "resource_block_reason": blocked_reason,
               "policy": meta.get("policy"),
               **{k: meta[k] for k in ("routing", "instruction_context") if k in meta}})
    session = str(uuid.uuid4())
    start = time.monotonic()
    status, reason, rc = "blocked", blocked_reason, None
    supervision = None
    interrupted = False
    with trial_storage.private_open(evidence / "stdout.jsonl"), \
            trial_storage.private_open(evidence / "stderr.log"):
        pass  # No agent output exists: the task was never launched.
    obs = observations((evidence / "stdout.jsonl").read_bytes())
    final = obs["results"][-1] if len(obs["results"]) == 1 else {}
    turns = trial_resources.turn_status(args.max_turns, final.get("num_turns"))
    if blocked_reason is None and not interrupted:
        if rc == 0 and final.get("subtype") == "success" and final.get("is_error") is False and not obs["malformed_lines"]:
            status, reason = "executed", None
            if strict and turns["status"] != "within_requested":
                status, reason = "blocked", "Límite estricto incumplido o contador desconocido"
        elif rc is not None:
            reason = "Salida no exitosa o traza incompleta; revisar logs"
    resources = {"request": resource_request, "turns": turns, "supervisor": supervision,
                 "preflight_blocked": blocked_reason is not None,
                 "eligible_for_resource_comparison": status == "executed" and turns["status"] == "within_requested"}
    actual_session = final.get("session_id")
    if isinstance(actual_session, str) and actual_session:
        session = actual_session
    delta = changes(skills.read_json(evidence / "before.json"), snapshot(project))
    write_json(evidence / "observations.json", obs)
    write_json(evidence / "changes.json", delta)
    write_json(evidence / "execution.json", {"argv": argv, "returncode": rc,
               "duration_seconds": round(time.monotonic()-start, 3), "status": status,
               "requested_model": args.model, "agent_version": version, "reason": reason,
               "turn_limit_mode": mode, "requested_max_turns": args.max_turns,
               "turn_limit_verified": False, "config_mode": "ephemeral-in-sandbox", "boundary": boundary,
               "resources": resources,
               "policy": meta.get("policy"),
               **{k: meta[k] for k in ("routing", "instruction_context") if k in meta}})
    # CLI model may be an alias or fallback: human must confirm exact actual model.
    result = draft(case, meta, args.model, version, args.environment, session, status, reason)
    row = result["runs"][0]
    row["resources"] = resources
    # Distinguish all new resource contexts from historical runs; unknown/excess
    # totals stay in raw/analysis, not in paired acceptance token comparisons.
    row["environment"] += "|resources:" + skills.sha(skills.json_bytes(resource_request))
    write_json(evidence / "results.json", result)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    listing = subs.add_parser("list")
    listing.add_argument("--kind", choices=sorted(acceptance.KINDS))
    listing.add_argument("--pilot", action="store_true")
    for action in ("prepare", "run"):
        p = subs.add_parser(action)
        p.add_argument("--case", required=True)
        p.add_argument("--storage-dir", type=Path, help="Almacén privado persistente de evidencias")
        p.add_argument("--policy", choices=[trial_policy.POLICY_NAME],
                       help="Política declarativa opcional, solo en copia temporal")
        p.add_argument("--routing", choices=[trial_routing.ROUTING_NAME],
                       help="Enrutamiento declarativo opcional, independiente de política")
        if action == "run":
            p.add_argument("--model", required=True)
            p.add_argument("--environment", required=True, help="Identificador del entorno aislado revisado")
            p.add_argument("--confirm-isolation", action="store_true", help="Confirmo usuario/VM/contenedor de prueba aislado, configuración y credenciales revisadas. No sustituye la verificación técnica (D7)")
            p.add_argument("--config-dir", type=Path, help="No admitido: HOME y la configuración son efímeros dentro del sandbox (D5)")
            p.add_argument("--max-turns", type=int, default=12)
            p.add_argument("--strict-turn-limit", action="store_true",
                           help="Solo se registra en la evidencia: no se lanzan tareas (D7)")
            p.add_argument("--max-tool-calls", type=int,
                           help="Solo se registra en la evidencia: no se lanzan tareas (D7)")
            p.add_argument("--budget", type=float, default=1.0)
            p.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    # SIGTERM takes the same orderly path as Ctrl+C (KeyboardInterrupt).
    with trial_resources.sigterm_as_interrupt():
        return _main(args)


def _main(args):
    try:
        catalog, cases = catalog_cases()
        if args.action == "list":
            for key, case in cases.items():
                if (not args.kind or case["kind"] == args.kind) and (not args.pilot or key in PILOT):
                    print(key, case["kind"])
            return 0
        skills.require(args.case in cases, "Caso desconocido")
        if args.action == "run":
            skills.require(args.confirm_isolation, "Confirma aislamiento antes de ejecutar")
            skills.require(0 < args.budget <= 10 and 1 <= args.max_turns <= 50 and 1 <= args.timeout <= 1800, "Límites inválidos")
            skills.require(args.model.strip() and args.environment.strip(), "Modelo y entorno requeridos")
            skills.require(not args.config_dir, "--config-dir no se admite: HOME y configuración son efímeros dentro del sandbox (D5)")
            skills.require(args.max_tool_calls is None or 1 <= args.max_tool_calls <= 1000,
                           "Presupuesto de herramientas inválido")
        case = cases[args.case]
        root = trial_storage.configured_root(args.storage_dir)
        if args.action == "run" and args.config_dir:
            skills.require(not trial_storage.overlaps(root, args.config_dir.expanduser().resolve()),
                           "Configuración coincide con almacén de evidencias")
        trial = trial_storage.allocate(root)
        print(f"Ensayo: {trial}", flush=True)
        with trial_storage.locked(trial):
            trial_storage.checkpoint(trial, "allocated", args.case)
            try:
                evidence = trial / "evidence"
                run, meta = prepare(case, catalog, args.policy, args.routing, evidence)
                print(f"Workspace temporal: {run}", flush=True)
                trial_storage.checkpoint(trial, "prepared", args.case)
                if args.action == "prepare":
                    print("Preparado; no se ha ejecutado ningún agente.")
                    return 0
                status = execute(run, meta, case, args, evidence)
            except BaseException:
                # Preserve actual files, not a synthetic execution/result.
                try:
                    trial_storage.checkpoint(trial, "incomplete", args.case)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    print(f"Evidencia parcial sin sellar: {exc}", file=sys.stderr)
                raise
            trial_storage.checkpoint(trial, status, args.case)
        print(f"Estado de ejecución: {status}; aceptación pendiente de revisión.")
        return 0 if status == "executed" else 1
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
