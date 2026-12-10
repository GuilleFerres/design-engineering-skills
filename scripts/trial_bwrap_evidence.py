"""B01.3d: disposable synthetic evidence integration; no real trial storage."""
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import skills
import trial_storage as storage
import trial_bwrap_lifecycle as life
import trial_bwrap_probe as startup
import trial_bwrap_launcher as launcher


def put(trial, name, data):
    with storage.private_open(trial / "evidence" / name) as out:
        out.write(data if type(data) is bytes else skills.json_bytes(data))


@contextmanager
def streams(trial):
    """Evidence files for write-through capture; fsync on close."""
    with ExitStack() as stack:
        yield {stream: stack.enter_context(storage.private_open(
            trial / "evidence" / f"synthetic-{stream}.bin")) for stream in ("stdout", "stderr")}


def run_case(root, backup, mode, host_ns):
    """Hold the B16 writer lock from allocation checkpoint through capture.

    Never label these records as actual agent execution or acceptance evidence.
    Only a successful lifecycle assessment permits a completion checkpoint.
    """
    if mode not in life.SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    trial = storage.allocate(root)
    checks = {}
    with storage.locked(trial):
        storage.checkpoint(trial, "allocated", "SYNTHETIC-B01-3D-" + mode)
        try:
            storage.seal(trial)
        except skills.Invalid:
            checks["active_writer_blocks_seal"] = True
        else:
            checks["active_writer_blocks_seal"] = False
        if not checks["active_writer_blocks_seal"]:
            return checks
        with streams(trial) as sink:
            result = life.capture(mode, host_ns, sink=sink)
        assessment = life.assess(mode, result)
        checks["lifecycle_passed"] = all(assessment.values())
        # Raw bounded prefixes were streamed during capture; not a provider JSONL trace.
        put(trial, "synthetic-observation.json", {
            "schema_version": 1, "scenario": mode, "synthetic": True,
            "execution_allowed": False, "boundary_verified": False,
            "checks": assessment,
            "reason": result["reason"], "returncode": result["returncode"],
            "retained_bytes": result["retained_bytes"]})
        if not checks["lifecycle_passed"]:
            # Preserve unsealed bytes for inspection, no completion checkpoint.
            return checks
        storage.checkpoint(trial, "incomplete")
        report = storage.inspect(trial)
        checks["integrity_verified"] = report["integrity"] == "verified"
        checks["not_agent_execution"] = (report["execution_status"] is None
            and "execution.json" in report["missing_execution_files"])
        checks["raw_prefixes_verified"] = all(
            report["files"]["synthetic-" + stream + ".bin"] ==
            {"bytes": len(result[stream]), "sha256": hashlib.sha256(result[stream]).hexdigest()}
            for stream in ("stdout", "stderr"))
        checks["cancellation_recorded"] = (
            storage.read_object(trial / "evidence/synthetic-observation.json")["reason"]
            == result["reason"])
    recovered = storage.recover(trial, backup)
    checks["recovery_verified"] = (recovered["integrity"] == "verified"
                                    and recovered["files"] == report["files"])
    checks["source_unchanged"] = storage.inspect(trial) == report
    # Tamper only with the disposable recovered copy, never the source.
    copy = backup / trial.name
    with storage.locked(copy):
        with (copy / "evidence/synthetic-stdout.bin").open("ab") as out:
            out.write(b"synthetic tamper")
        try:
            storage.inspect(copy)
        except skills.Invalid:
            checks["tampering_detected"] = True
        else:
            checks["tampering_detected"] = False
    return checks


@launcher.reports_launches
def evidence_probe():
    report = {"schema_version": 1, "evidence": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        # Never resolve configured_root or accept a real evidence destination.
        with tempfile.TemporaryDirectory(prefix="des-evidence-probe-", dir="/tmp") as directory:
            base = Path(directory)
            host_ns = os.readlink("/proc/self/ns/pid")
            for mode in life.SCENARIOS:
                checks = run_case(base / "store", base / "backup", mode, host_ns)
                report["checks"].update({mode + "_" + key: value for key, value in checks.items()})
                if len(checks) != 9 or not all(checks.values()):
                    report.update(evidence="failed", reason="scenario_failed")
                    return report
        report.update(evidence="observed_success", reason="synthetic_checks_only")
    except KeyboardInterrupt:
        report.update(evidence="failed", reason="interrupted")
    except (OSError, ValueError, skills.Invalid, KeyError, TypeError):
        report.update(evidence="failed", reason="storage_or_capture_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = evidence_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["evidence"] == "observed_success" else 1)
