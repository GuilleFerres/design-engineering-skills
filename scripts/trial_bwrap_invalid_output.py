"""B01.4 I12: invalid stream output from a real sandboxed workload.

A fixed payload inside Bubblewrap writes a valid stream-json prefix, then one
invalid item (non-JSON line, invalid UTF-8, unknown event type, duplicated
tool_use id, or a line longer than the stream limit), forks a persistent
descendant and, after a delay, writes a late marker. The supervisor captures
with the shared lifecycle adapter (production Boundary of the single
launcher) and the stream counter enabled, writing
through to a B16 trial in a temporary store. Each case must stop on the
expected reason before the late marker, terminate the sandbox and leave the
partial evidence covered by a "blocked" checkpoint. A valid control run with
the same timing must finish normally and deliver the late marker, so the
window in which a missed stop would show is observable. No agent runs.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import skills
import trial_bwrap_evidence as evidence
import trial_bwrap_lifecycle as life
import trial_bwrap_probe as startup
import trial_resources
import trial_storage as storage
from trial_bwrap_supervisor import ResourcePolicy
import trial_bwrap_launcher as launcher

LATE_DELAY = 3.0
TIMEOUT = 8.0
MAX_CALLS = 10
# Room for a line one byte over the stream limit plus the valid prefix.
OUTPUT_BUDGET = trial_resources.MAX_LINE + 64 * 1024
PREFIX = b'{"type":"system","subtype":"init"}\n'
LATE = b'{"type":"system","subtype":"late"}\n'
DESCENDANT = "47"
CASES = {
    "not_json": "stream_invalid",
    "invalid_utf8": "stream_invalid",
    "unknown_event": "stream_invalid",
    "duplicate_tool_id": "stream_invalid",
    "line_too_large": "stream_line_too_large",
}
CONTROL = "valid"

PAYLOAD = r'''
import os, sys, time
mode, delay = sys.argv[1], float(sys.argv[2])
if os.getpid() == 1 or os.getppid() != 1:
    raise RuntimeError("PID namespace required")
if os.read(0, 1) != b"G":
    raise RuntimeError("supervisor authorization missing")
def tool(key):
    return b'{"type":"tool_use","id":"' + key + b'","name":"Read","input":{}}'
def assistant(*blocks):
    return b'{"type":"assistant","message":{"content":[' + b",".join(blocks) + b']}}\n'
items = {
    "valid": assistant(tool(b"t1")) + b'{"type":"result","subtype":"success"}\n',
    "not_json": b"this is not json\n",
    "invalid_utf8": b'{"type":"system","note":"\xff\xfe"}\n',
    "unknown_event": b'{"type":"bogus_event"}\n',
    "duplicate_tool_id": assistant(tool(b"t1"), tool(b"t1")),
}
os.write(1, b'{"type":"system","subtype":"init"}\n')
if mode == "line_too_large":
    block = b"x" * 65536
    for _ in range(8 * 16):
        os.write(1, block)
    os.write(1, b"x")
else:
    os.write(1, items[mode])
if os.fork() == 0:
    os.execv("/usr/bin/sleep", ["sleep", "47"])
time.sleep(delay)
os.write(1, b'{"type":"system","subtype":"late"}\n')
'''


def command(boundary, mode):
    if mode not in CASES and mode != CONTROL:
        raise ValueError("Unknown synthetic case")
    return boundary.python(PAYLOAD, mode, str(LATE_DELAY))


def survivors():
    out = subprocess.run(["pgrep", "-x", "-f", "sleep " + DESCENDANT],
                         capture_output=True, text=True, check=False)
    return set(out.stdout.split())


def run_case(root, mode):
    """Capture one case into its own B16 trial; return (result, stored, report)."""
    policy = ResourcePolicy(TIMEOUT, OUTPUT_BUDGET, max_calls=MAX_CALLS)
    trial = storage.allocate(root)
    with storage.locked(trial):
        storage.checkpoint(trial, "allocated", "SYNTHETIC-B01-4-I12-" + mode)
        with life.private_fixture("des-invalid-output-fixture-") as fixture, \
                evidence.streams(trial) as sink:
            result = life._capture_fixed(life.production_launch(fixture, lambda b: command(b, mode)),
                                         policy, sink)
        if result["reason"] is not None:
            storage.checkpoint(trial, "blocked")
    stored = {name: (trial / "evidence" / f"synthetic-{name}.bin").read_bytes()
              for name in ("stdout", "stderr")}
    return result, stored, storage.inspect(trial)


def terminated(result):
    return (result["pid1_identified"] and result["pid1_exit_observed"]
            and result["launcher_reaped"] and not result["launcher_killed"]
            and result["both_pipes_eof"])


def assess_case(mode, result, stored, report, before):
    stdout = result["stdout"]
    return {
        "expected_stop": result["reason"] == CASES[mode] and result["pid1_signal_sent"],
        # The control shows the late marker arrives when nothing stops the run;
        # elapsed time is not used here because copying 8 MiB takes seconds.
        "stopped_before_late_output": LATE not in stdout and result["elapsed_seconds"] < TIMEOUT,
        "sandbox_terminated": terminated(result) and survivors() <= before,
        "partial_evidence_preserved": (stdout.startswith(PREFIX) and len(stdout) > len(PREFIX)
                                       and stored["stdout"] == stdout
                                       and stored["stderr"] == result["stderr"]),
        "blocked_checkpoint": (report["checkpoint"] == "blocked"
                               and report["integrity"] == "verified"
                               and report["execution_status"] is None),
    }


def assess_control(result, stored, report, before):
    stdout = result["stdout"]
    return {
        "control_completed": (result["reason"] is None and result["returncode"] == 0
                              and not result["pid1_signal_sent"]),
        "control_late_output": stdout.endswith(LATE) and result["elapsed_seconds"] >= LATE_DELAY,
        "control_counted": result["observed_unique_calls_until_stop"] == 1 and result["count_complete"],
        "control_terminated": terminated(result) and survivors() <= before,
        "control_evidence_stored": stored["stdout"] == stdout and report["checkpoint"] == "allocated",
    }


def expected_checks():
    names = {f"{mode}_{name}" for mode in CASES for name in
             ("expected_stop", "stopped_before_late_output", "sandbox_terminated",
              "partial_evidence_preserved", "blocked_checkpoint")}
    return names | {"control_completed", "control_late_output", "control_counted",
                    "control_terminated", "control_evidence_stored"}


def run(root):
    checks, observed = {}, {}
    before = survivors()
    result, stored, report = run_case(root, CONTROL)
    checks.update(assess_control(result, stored, report, before))
    observed[CONTROL] = {"reason": result["reason"], "returncode": result["returncode"]}
    for mode in CASES:
        result, stored, report = run_case(root, mode)
        checks.update({f"{mode}_{k}": v for k, v in
                       assess_case(mode, result, stored, report, before).items()})
        observed[mode] = {"reason": result["reason"], "retained_bytes": result["retained_bytes"],
                          "elapsed_seconds": round(result["elapsed_seconds"], 3),
                          "checkpoint": report["checkpoint"]}
    return checks, observed


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "invalid_output": "not_verified",
              "reason": "startup_required", "checks": {}, "observed": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-invalid-output-", dir="/tmp") as directory:
            root = Path(directory) / "store"
            root.mkdir(mode=0o700)
            report["checks"], report["observed"] = run(root)
    except KeyboardInterrupt:
        report.update(invalid_output="failed", reason="interrupted")
        return report
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired, skills.Invalid):
        report.update(invalid_output="failed", reason="invalid_output_error")
        return report
    checks = report["checks"]
    if set(checks) == expected_checks() and all(v is True for v in checks.values()):
        report.update(invalid_output="observed_success", reason="synthetic_checks_only")
    else:
        report.update(invalid_output="failed", reason="check_failed")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["invalid_output"] == "observed_success" else 1)
