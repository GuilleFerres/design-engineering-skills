"""B01.4 I11: real SIGINT and SIGTERM delivered to a supervising process.

A disposable supervisor process allocates a B16 trial in a temporary store,
takes the writer lock and starts the fixed lifecycle capture of a payload
that writes a marker, forks a persistent descendant and waits. The harness
pins every process with pidfds and sends a real signal: SIGINT to the
supervisor's process group, as a terminal Ctrl+C does, or SIGTERM to the
supervisor alone, as a service manager does. The supervisor must stop the
capture through its own cleanup path (reason "interrupted"), terminate the
sandbox, record an "incomplete" checkpoint over the partial evidence and
exit with a non-zero status. No agent runs.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup
import trial_bwrap_supervisor_crash as crash

SCRIPTS = Path(__file__).resolve().parent
MARKER = crash.MARKER
TERMINATION = 5.0
SIGNALS = {"sigint_group": signal.SIGINT, "sigterm": signal.SIGTERM}
INTERRUPTED_EXIT = 3

SUPERVISOR = r'''
import json, signal, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import trial_bwrap_evidence as evidence
import trial_bwrap_launcher as launcher
import trial_bwrap_lifecycle as life
import trial_bwrap_supervisor_crash as crash
import trial_storage as storage
from trial_bwrap_supervisor import ResourcePolicy
payload, root, fixture_root = sys.argv[2:5]
handle_term = sys.argv[5] == "1"
if handle_term:
    # SIGTERM takes the same cleanup path as Ctrl+C.
    def on_term(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)
trial = storage.allocate(root)
with storage.locked(trial):
    storage.checkpoint(trial, "allocated", "SYNTHETIC-B01-4-I11-SIGNAL")
    # Per-process memfds: fixture and production Boundary are built here.
    with launcher.synthetic_fixture(Path(fixture_root), life.FIXTURE_FILES) as fixture, \
            evidence.streams(trial) as sink, launcher.recording() as launches:
        result = life._capture_fixed(crash.launch_factory(fixture, payload), ResourcePolicy(30, 4096), sink)
    if result["reason"] is not None:
        storage.checkpoint(trial, "incomplete")
summary = {k: result[k] for k in ("reason", "pid1_signal_sent", "pid1_exit_observed",
                                  "launcher_killed", "both_pipes_eof")}
print(json.dumps(dict(summary, launches=launches)), flush=True)
sys.exit(3 if result["reason"] == "interrupted" else 0)
'''


def run(root, scenario, handle_term=True):
    import trial_storage as storage
    supervisor = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", SUPERVISOR, str(SCRIPTS), crash.PAYLOAD, str(root),
         str(crash.fixture_root(root)), "1" if handle_term else "0"],
        cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, close_fds=True, start_new_session=True)
    pidfds = []
    try:
        tree = crash.wait_for_sleepers(supervisor)
        for pid in tree:
            try:
                pidfds.append(os.pidfd_open(pid))
            except ProcessLookupError:
                raise ValueError("Sandbox process vanished before the signal") from None
        if scenario == "sigint_group":
            os.killpg(supervisor.pid, signal.SIGINT)
        else:
            os.kill(supervisor.pid, SIGNALS[scenario])
        stdout, stderr = supervisor.communicate(timeout=TERMINATION)
        deadline = time.monotonic() + TERMINATION
        while time.monotonic() < deadline and not all(crash.exited(fd) for fd in pidfds):
            time.sleep(0.05)
        terminated = all(crash.exited(fd) for fd in pidfds)
    finally:
        for fd in pidfds:
            if not crash.exited(fd):
                try:
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            os.close(fd)
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait()
    try:
        result = json.loads(stdout.splitlines()[0]) if stdout else {}
    except (ValueError, IndexError):
        result = {}
    if type(result) is dict and "launches" in result:
        try:
            launcher.adopt(result.pop("launches"))
        except ValueError:
            launcher.unavailable("supervisor_record_invalid")
    else:
        launcher.unavailable("supervisor_record_missing")
    trials = [p for p in Path(root).iterdir() if p.name.startswith("des-trial-")]
    checks = {"signal_point_reached": len(tree) >= 3, "single_trial": len(trials) == 1}
    if not checks["single_trial"]:
        return checks, {"returncode": supervisor.returncode}
    trial = trials[0]
    report = storage.inspect(trial)
    checks.update({
        "supervisor_exit_interrupted": supervisor.returncode == INTERRUPTED_EXIT and stderr == b"",
        "capture_stopped_interrupted": (result.get("reason") == "interrupted"
                                        and result.get("pid1_signal_sent") is True
                                        and result.get("pid1_exit_observed") is True
                                        and result.get("launcher_killed") is False
                                        and result.get("both_pipes_eof") is True),
        "sandbox_terminated": terminated,
        "lock_released": crash.lock_free(trial, storage),
        "partial_output_preserved": (
            (trial / "evidence/synthetic-stdout.bin").read_bytes() == MARKER
            and (trial / "evidence/synthetic-stderr.bin").read_bytes() == b""),
        "incomplete_checkpoint": (report["checkpoint"] == "incomplete"
                                  and report["integrity"] == "verified"
                                  and report["execution_status"] is None),
    })
    observed = {"returncode": supervisor.returncode, "reason": result.get("reason"),
                "checkpoint": report["checkpoint"], "integrity": report["integrity"]}
    return checks, observed


def expected_checks():
    return {f"{scenario}_{name}" for scenario in SIGNALS for name in
            ("signal_point_reached", "single_trial", "supervisor_exit_interrupted",
             "capture_stopped_interrupted", "sandbox_terminated", "lock_released",
             "partial_output_preserved", "incomplete_checkpoint")}


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "supervisor_signals": "not_verified",
              "reason": "startup_required", "checks": {}, "observed": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-supervisor-signals-", dir="/tmp") as directory:
            for scenario in SIGNALS:
                root = Path(directory) / scenario
                root.mkdir(mode=0o700)
                checks, observed = run(root, scenario)
                report["checks"].update({f"{scenario}_{k}": v for k, v in checks.items()})
                report["observed"][scenario] = observed
    except KeyboardInterrupt:
        report.update(supervisor_signals="failed", reason="interrupted")
        return report
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        report.update(supervisor_signals="failed", reason="supervisor_signals_error")
        return report
    checks = report["checks"]
    if set(checks) == expected_checks() and all(v is True for v in checks.values()):
        report.update(supervisor_signals="observed_success", reason="synthetic_checks_only")
    else:
        report.update(supervisor_signals="failed", reason="check_failed")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["supervisor_signals"] == "observed_success" else 1)
