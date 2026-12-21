#!/usr/bin/env python3
"""Dedicated real preflight: only `--help` and `--version` of one pinned agent build, run through
the production boundary (RUNNER-BOUNDARY.md 5.5). No case, workspace, prompt, skill, model, MCP
or task. It passes through the capability gate and the user's version-and-hash authorization;
it never weakens a restriction and never resolves the agent through PATH."""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import claude_trials
import skills
import trial_bwrap_agent_delivery as agent_delivery
import trial_capabilities
import trial_storage

NOT_VALIDATED = ("Solo comprueba que el binario arranca bajo la frontera con --help y --version; "
                 "no valida la ejecución real del agente (D8).")


def run(executable, evidence_dir):
    """Return (exit_code, report). Fails closed; leaves no partial claim of success."""
    executable = Path(executable)
    skills.require(executable.is_file(), "El ejecutable no existe o no es un fichero")
    evidence_dir = Path(evidence_dir).resolve()
    skills.require(not evidence_dir.is_relative_to(skills.ROOT), "La evidencia no puede escribirse dentro del repositorio")
    version = claude_trials.agent_version(executable)
    report = {"schema_version": 1, "stage": "B", "agent_version": version, "executed": False,
              "launch_attempted": False, "disclaimer": NOT_VALIDATED}
    started = time.monotonic()
    evidence_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = evidence_dir.stat()
    skills.require(info.st_uid == os.getuid() and info.st_mode & 0o077 == 0,
                   "El directorio de evidencias debe ser del usuario y tener permisos 0700")
    try:
        reasons = trial_capabilities.gate(version)
        if reasons:
            report.update(status="blocked", reason="puerta de capacidades (D7): " + "; ".join(reasons))
        else:
            # `executed` is true only once both runs returned; `launch_attempted` says the boundary
            # was entered, so a failure between the two runs is not read as "nothing ran".
            report["launch_attempted"] = True
            _boundary(executable, version, report)
    except agent_delivery.DeliveryError as exc:
        report.update(status="blocked", reason=f"Frontera: {exc}")
    except Exception as exc:  # an execution may already have happened: never lose the report
        report.update(status="failed", reason=f"Error inesperado ({type(exc).__name__}); "
                                              "no se relajó ninguna restricción")
    report["duration_seconds"] = round(time.monotonic() - started, 3)
    # One file per attempt: a blocked attempt must not make a later authorized run lose its report.
    name = f"preflight-real-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}.json"
    with trial_storage.private_open(evidence_dir / name) as f:
        f.write(skills.json_bytes(report))
    report["evidence_file"] = name
    return (0 if report["status"] == "passed" else 1), report


def _boundary(executable, version, report):
    pre = claude_trials.boundary_preflight(executable, version)
    report["executed"] = True
    report["boundary"] = {name: {**{k: r[k] for k in ("returncode", "timed_out", "output_truncated", "profile",
                                                      "digest", "profile_digest", "executable_sha256", "limits_enforced",
                                                      "limits_not_enforced")},
                                 **{f"{s}_{f}": v for s in ("stdout", "stderr")
                                    for f, v in (("sha256", skills.sha(r[s].encode("utf-8"))),
                                                 ("bytes", len(r[s].encode("utf-8"))))}}
                          for name, r in pre.items()}
    good = all(r["returncode"] == 0 and not r["timed_out"] and not r["output_truncated"] for r in pre.values())
    if good:
        try:
            claude_trials.turn_mode(pre["help"]["stdout"])
            good = pre["version"]["stdout"].strip() == version
            report["version_matches"] = good
        except skills.Invalid as exc:
            good = False
            report["help_check"] = str(exc)
    report.update(status="passed" if good else "failed",
                  reason=None if good else "El preflight no cumplió lo esperado; no se relajó ninguna restricción")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True, help="Ruta explícita al binario (versions/N.N.N)")
    parser.add_argument("--evidence-dir", type=Path, required=True, help="Directorio de evidencias fuera del repositorio")
    args = parser.parse_args(argv)
    try:
        skills.require(not os.environ.get("CLAUDECODE"), "Ejecuta desde una terminal independiente, no dentro de Claude Code")
        code, report = run(args.executable, args.evidence_dir)
    except (OSError, ValueError, skills.Invalid) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({k: report[k] for k in ("status", "agent_version", "executed", "reason", "evidence_file") if k in report}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
