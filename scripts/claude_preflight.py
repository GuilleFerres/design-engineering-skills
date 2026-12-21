#!/usr/bin/env python3
"""Dedicated real preflight: only `--help` and `--version` of one pinned agent build, run through
the production boundary (RUNNER-BOUNDARY.md 5.5). No case, workspace, prompt, skill, model, MCP
or task. It passes through the capability gate and the user's version-and-hash authorization;
it never weakens a restriction and never resolves the agent through PATH."""
import argparse
import json
import datetime
import os
import signal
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


SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
STARTED_SUFFIX = ".started"


class Interrupted(BaseException):
    """A catchable termination request. SIGKILL cannot be caught: its trace is the start record without a report."""

    def __init__(self, number):
        super().__init__(number)
        self.number = number


def _raise_interrupted(number, frame):
    for other in SIGNALS:  # one request is enough: a second signal must not cut the cleanup short
        try:
            signal.signal(other, signal.SIG_IGN)
        except (OSError, ValueError):   # a signal that arrives while another is being handled: it is ignored anyway
            pass
    raise Interrupted(number)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return "unknown"


def _process_start(pid):
    """Start time of a process in clock ticks since boot (field 22), or None if it is gone."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        return int(stat[stat.rindex(")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _write_new(path, data):
    """Atomic and never overwriting: a private temporary file made durable, then linked into place."""
    temporary = path.with_name(path.name + f".tmp-{uuid.uuid4().hex[:8]}")
    try:
        with trial_storage.private_open(temporary) as f:
            f.write(data)
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _is_live(record):
    return (record.get("boot_id") == _boot_id() and isinstance(record.get("pid"), int)
            and isinstance(record.get("pid_start_ticks"), int)
            and _process_start(record["pid"]) == record["pid_start_ticks"])


def _sha_of(path):
    try:
        return skills.sha(path.read_bytes())
    except OSError:
        return None


def recover(evidence_dir):
    """Seal an `incomplete` report for every start record whose runner is gone without a final report.

    This is how an abrupt death (SIGKILL, power loss) is detected afterwards: the runner could not write
    anything then. It claims nothing about the agent: it records only that the runner never finished."""
    evidence_dir = Path(evidence_dir)
    recovered = []
    for started in sorted(evidence_dir.glob("preflight-real-*" + STARTED_SUFFIX)):
        final = started.with_name(started.name[:-len(STARTED_SUFFIX)] + ".json")
        if final.exists():
            continue
        try:
            record = json.loads(started.read_text())
        except (OSError, ValueError):       # unreadable, not UTF-8, not JSON, or not even a file
            record = {}
        if not isinstance(record, dict):
            record = {}
        if record and _is_live(record):
            continue  # another runner is still working on it
        report = {"schema_version": 1, "stage": "B", "status": "incomplete", "executed": "unknown",
                  "launch_attempted": "unknown",
                  "run_id": record["run_id"] if isinstance(record.get("run_id"), str) else started.name,
                  "agent_version": record.get("agent_version"), "started_at": record.get("started_at"),
                  "recovered_at": _now(), "started_record": started.name,
                  "started_record_sha256": _sha_of(started),
                  "disclaimer": NOT_VALIDATED,
                  "reason": "El runner terminó sin informe final (SIGKILL, corte de energía o fallo del sistema); "
                            "no se sabe si el agente llegó a ejecutarse"}
        try:
            _write_new(final, skills.json_bytes(report))
        except FileExistsError:
            continue
        recovered.append(final.name)
    return recovered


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
    report["recovered_previous"] = recover(evidence_dir)
    # One file per attempt: a blocked attempt must not make a later authorized run lose its report.
    stem = f"preflight-real-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}"
    # The start is recorded before anything else, so a runner killed without a handler leaves a trace.
    report.update(run_id=stem, started_at=_now())
    _write_new(evidence_dir / (stem + STARTED_SUFFIX), skills.json_bytes(
        {"schema_version": 1, "run_id": stem, "pid": os.getpid(), "pid_start_ticks": _process_start(os.getpid()),
         "boot_id": _boot_id(), "started_at": report["started_at"], "agent_version": version}))
    previous = {number: signal.signal(number, _raise_interrupted) for number in SIGNALS}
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
    except Interrupted as exc:  # the scratch directory and the sandbox were already cleaned on the way out
        name = signal.Signals(exc.number).name
        report.update(status="interrupted", signal=name,
                      reason=f"Interrumpido por {name}; no se relajó ninguna restricción y el resultado no es válido")
    except Exception as exc:  # an execution may already have happened: never lose the report
        report.update(status="failed", reason=f"Error inesperado ({type(exc).__name__}); "
                                              "no se relajó ninguna restricción")
    finally:
        for number in SIGNALS:  # a second signal must not cut the final report short
            signal.signal(number, signal.SIG_IGN)
    report["duration_seconds"] = round(time.monotonic() - started, 3)
    name = stem + ".json"
    try:
        _write_new(evidence_dir / name, skills.json_bytes(report))
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
    report["evidence_file"] = name
    return (0 if report["status"] == "passed" else 128 + signal.Signals[report["signal"]].value
            if report["status"] == "interrupted" else 1), report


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
