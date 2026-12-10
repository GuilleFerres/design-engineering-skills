"""B01.3e: fixed end-to-end synthetic integration, not an agent launcher."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import skills
import trial_storage as storage
import trial_bwrap_evidence as evidence
import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_lifecycle as life
import trial_bwrap_mounts as mounts
import trial_bwrap_probe as startup
from trial_bwrap_supervisor import ResourcePolicy
from trial_isolation import IsolationConfig

PAYLOAD = r'''
import errno, json, os, sys, time
from pathlib import Path
host_ns, protected = sys.argv[1:]
# Bubblewrap init is PID 1 (dies with the supervisor); the workload is its child.
if os.getpid() == 1 or os.getppid() != 1 or os.readlink("/proc/self/ns/pid") == host_ns:
    raise RuntimeError("PID namespace required")
if os.read(0, 1) != b"G":
    raise RuntimeError("Missing supervisor handshake")
def denied(action):
    try:
        action()
    except OSError as exc:
        return exc.errno in (errno.EROFS, errno.EACCES, errno.EPERM, errno.ENOENT)
    return False
fixture = Path("/atlas/fixture.txt")
mounts = {}
for line in Path("/proc/self/mountinfo").read_text().splitlines():
    fields = line.split()
    mounts[fields[4]] = fields[5].split(",")
checks = {
    "fixture_read": fixture.read_bytes() == b"synthetic atlas",
    "fixture_mount_readonly": "ro" in mounts.get("/atlas", []),
    "fixture_write_denied": denied(lambda: fixture.write_bytes(b"modified")),
    "protected_hidden": denied(lambda: Path(protected).read_bytes()),
    "runtime_readonly": all("ro" in mounts.get(p, []) for p in ("/usr", "/lib", "/lib64")),
    "temporary_writable": "rw" in mounts.get("/tmp", []),
}
scratch = Path("/tmp/synthetic-scratch")
scratch.write_bytes(b"scratch")
checks["scratch_usable"] = scratch.read_bytes() == b"scratch"
os.write(1, (json.dumps({"type":"system", "subtype":"synthetic_checks", "checks":checks})+"\n").encode())
if not all(checks.values()):
    sys.exit(1)
child = os.fork()
if child == 0:
    time.sleep(20)
    os._exit(0)
os.write(1, (json.dumps({"type":"assistant", "message":{"content":[{"type":"tool_use","id":"synthetic-one"},{"type":"tool_use","id":"synthetic-two"}]}})+"\n").encode())
time.sleep(20)
'''
CHILD_CHECKS = frozenset(("fixture_read", "fixture_mount_readonly", "fixture_write_denied",
                         "protected_hidden", "runtime_readonly", "temporary_writable",
                         "scratch_usable"))
EXPECTED = CHILD_CHECKS | frozenset((
    "plan_revalidated", "active_writer_blocks_seal", "threshold_observed",
    "count_not_complete", "cancelled_by_pidfd", "namespace_exit_observed",
    "launcher_reaped", "no_launcher_fallback", "both_pipes_eof",
    "output_bounded", "elapsed_bounded", "fixture_unchanged", "protected_unchanged",
    "integrity_verified", "raw_prefixes_verified", "recovery_verified",
    "source_unchanged", "not_agent_execution"))


JUSTIFICATION = ("B01.3e: the IsolationConfig mount plan replaces the base mounts end to end; "
                 "a sealed copy would leave plan_revalidated and the plan digests decorative")


def boundary(config, plan, fd):
    """Base launcher whose mounts are the revalidated B01.3b plan (9b.4, group 4)."""
    # Only internally created fixtures reach this fixed synthetic launch.
    mounts.revalidate(config, plan)
    return experiments.build(fixture=None, info_fd=fd, justification=JUSTIFICATION,
                             variants=(experiments.MountPlanSource(plan),))  # no --as-pid-1 (I11)


def command(boundary, host_ns, protected):
    return boundary.python(PAYLOAD, host_ns, str(protected))


def assess(result, policy):
    checks = dict.fromkeys(CHILD_CHECKS, False)
    try:
        first = json.loads(result["stdout"].splitlines()[0])
        observed = first["checks"]
        if (first["type"] == "system" and first["subtype"] == "synthetic_checks"
                and type(observed) is dict and set(observed) == CHILD_CHECKS
                and all(type(v) is bool for v in observed.values())):
            checks.update(observed)
    except (ValueError, KeyError, TypeError, IndexError):
        pass
    checks.update(
        threshold_observed=result["reason"] == "tool_call_threshold" and
            result["observed_unique_calls_until_stop"] == policy.max_calls,
        count_not_complete=result["count_complete"] is False and result["enforcement_verified"] is False,
        cancelled_by_pidfd=result["pid1_identified"] is True and result["pid1_signal_sent"] is True
            and result["returncode"] == 137,
        namespace_exit_observed=result["pid1_exit_observed"] is True,
        launcher_reaped=result["launcher_reaped"] is True,
        no_launcher_fallback=result["launcher_killed"] is False,
        both_pipes_eof=result["both_pipes_eof"] is True,
        output_bounded=0 < result["retained_bytes"] == len(result["stdout"])+len(result["stderr"])
            <= policy.max_output_bytes,
        elapsed_bounded=result["elapsed_seconds"] < policy.timeout_seconds + 2*life.CLEANUP)
    return checks


def run(base):
    fixture, protected = base / "atlas", base / "protected"
    fixture.mkdir(mode=0o700)
    protected.mkdir(mode=0o700)
    (fixture / "fixture.txt").write_bytes(b"synthetic atlas")
    secret = protected / "secret.txt"
    secret.write_bytes(b"synthetic protected")
    config = IsolationConfig(str(fixture), (str(protected), str(base / "store"), str(base / "backup")),
                             timeout_seconds=4, max_output_bytes=4096)
    # Protected roots must exist before plan validation.
    storage.store(base / "store", create=True)
    storage.store(base / "backup", create=True)
    plan = mounts.build_plan(config)
    policy = ResourcePolicy(config.timeout_seconds, config.max_output_bytes, max_calls=2)
    checks = {"plan_revalidated": mounts.revalidate(config, plan)}
    trial = storage.allocate(base / "store")
    with storage.locked(trial):
        storage.checkpoint(trial, "allocated", "SYNTHETIC-B01-3E")
        try:
            storage.seal(trial)
        except skills.Invalid:
            checks["active_writer_blocks_seal"] = True
        else:
            checks["active_writer_blocks_seal"] = False
        if not checks["active_writer_blocks_seal"]:
            return checks
        host_ns = os.readlink("/proc/self/ns/pid")
        with evidence.streams(trial) as sink:
            result = life._capture_fixed(
                life.launch_factory(lambda fd: boundary(config, plan, fd),
                                    lambda bounded: command(bounded, host_ns, secret)),
                policy, sink)
        checks.update(assess(result, policy))
        checks["fixture_unchanged"] = (fixture / "fixture.txt").read_bytes() == b"synthetic atlas"
        checks["protected_unchanged"] = secret.read_bytes() == b"synthetic protected"
        evidence.put(trial, "synthetic-observation.json", {
            "synthetic": True, "execution_allowed": False, "boundary_verified": False,
            "config_sha256": plan.config_sha256, "inventory_sha256": plan.inventory_sha256,
            "runtime_sha256": plan.runtime_sha256, "checks": checks,
            "reason": result["reason"], "observed_calls": result["observed_unique_calls_until_stop"],
            "enforcement_verified": False})
        if not all(checks.values()):
            return checks
        storage.checkpoint(trial, "incomplete")
        report = storage.inspect(trial)
        checks["integrity_verified"] = report["integrity"] == "verified"
        checks["not_agent_execution"] = report["execution_status"] is None and "execution.json" in report["missing_execution_files"]
        checks["raw_prefixes_verified"] = all(report["files"]["synthetic-"+s+".bin"] ==
            {"bytes": len(result[s]), "sha256": hashlib.sha256(result[s]).hexdigest()}
            for s in ("stdout", "stderr"))
    recovered = storage.recover(trial, base / "backup")
    checks["recovery_verified"] = recovered["integrity"] == "verified" and recovered["files"] == report["files"]
    checks["source_unchanged"] = storage.inspect(trial) == report
    return checks


@launcher.reports_launches
def integration_probe():
    report = {"schema_version": 1, "integration": "not_verified", "reason": "startup_required",
              "checks": {}, "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-integration-", dir="/tmp") as directory:
            report["checks"] = run(Path(directory))
        if set(report["checks"]) == EXPECTED and all(v is True for v in report["checks"].values()):
            report.update(integration="observed_success", reason="synthetic_checks_only")
        else:
            report.update(integration="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(integration="failed", reason="interrupted")
    except (OSError, ValueError, skills.Invalid, KeyError, TypeError):
        report.update(integration="failed", reason="integration_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = integration_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["integration"] == "observed_success" else 1)
