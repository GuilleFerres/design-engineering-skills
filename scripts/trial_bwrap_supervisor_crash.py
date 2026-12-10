"""B01.4 I11: abrupt supervisor death during a synthetic sandboxed capture.

A disposable supervisor process allocates a B16 trial in a temporary store,
takes the writer lock, records the "allocated" checkpoint and starts the
fixed lifecycle capture of a payload that writes a marker, forks a
persistent descendant and then waits. The harness pins every process with
pidfds, kills the supervisor with SIGKILL and observes what is left:
processes, lock, storage consistency and stored output. No agent runs.
"""
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time

import trial_bwrap_launcher as launcher
import trial_bwrap_lifecycle as life
import trial_bwrap_probe as startup

SCRIPTS = Path(__file__).resolve().parent
MARKER = b"PARTIAL_MARKER\n"
SETTLE = 10.0
TERMINATION = 5.0

PAYLOAD = r'''
import os
os.write(1, b"PARTIAL_MARKER\n")
if os.fork() == 0:
    os.execv("/usr/bin/sleep", ["sleep", "60"])
os.execv("/usr/bin/sleep", ["sleep", "61"])
'''

# Sealed memfds are per process: the supervisor builds its own fixture and
# Boundary at a path the harness owns (a killed supervisor cleans nothing).
SUPERVISOR = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import trial_bwrap_evidence as evidence
import trial_bwrap_launcher as launcher
import trial_bwrap_lifecycle as life
import trial_bwrap_supervisor_crash as crash
import trial_storage as storage
from trial_bwrap_supervisor import ResourcePolicy
payload, root, fixture_root = sys.argv[2:5]
as_pid_1 = sys.argv[5] == "1"


def factory(info_fd):
    # The harness kills this process: report the launch as soon as it is built.
    with launcher.recording() as launches:
        launch = crash.launch_factory(fixture, payload, as_pid_1)(info_fd)
    print(json.dumps({"launches": launches}), flush=True)
    return launch


trial = storage.allocate(root)
with storage.locked(trial):
    storage.checkpoint(trial, "allocated", "SYNTHETIC-B01-4-I11")
    with launcher.synthetic_fixture(Path(fixture_root), life.FIXTURE_FILES) as fixture, \
            evidence.streams(trial) as sink:
        life._capture_fixed(factory, ResourcePolicy(30, 4096), sink)
    raise SystemExit("capture returned before the supervisor was killed")
'''
AS_PID_1_JUSTIFICATION = (
    "I11 negative control: with --as-pid-1 the exec'd workload is the namespace "
    "PID 1 and outlives the killed supervisor; sandbox_terminated must fail and "
    "the harness must still kill every pinned survivor.")


def launch_factory(fixture, payload, as_pid_1=False):
    """Capture launch for the supervisor process: production Boundary, or the
    typed experimental variant AsPid1 for the negative control only."""
    if as_pid_1:
        import trial_bwrap_experiments as experiments

        def make(info_fd):
            return experiments.build(fixture=fixture, variants=(experiments.AsPid1(),),
                                     justification=AS_PID_1_JUSTIFICATION, info_fd=info_fd)
        return life.launch_factory(make, lambda boundary: boundary.python(payload))
    return life.production_launch(fixture, lambda boundary: boundary.python(payload))


def fixture_root(root):
    """Where the supervisor seals its fixture: a sibling of the store."""
    root = Path(root)
    return root.with_name(root.name + "-fixture")


def children(pid):
    found = []
    try:
        tasks = os.listdir(f"/proc/{pid}/task")
    except FileNotFoundError:
        return found
    for task in tasks:
        try:
            text = Path(f"/proc/{pid}/task/{task}/children").read_text()
        except FileNotFoundError:
            continue
        found.extend(int(value) for value in text.split())
    return found


def descendants(pid):
    pending, found = [pid], []
    while pending:
        for child in children(pending.pop()):
            found.append(child)
            pending.append(child)
    return found


def comm(pid):
    try:
        return Path(f"/proc/{pid}/comm").read_text().strip()
    except FileNotFoundError:
        return None


def adopt_launches(stdout):
    """Merge the launch record the supervisor printed on its first line (9b.7)."""
    try:
        launcher.adopt(json.loads(stdout.splitlines()[0])["launches"])
    except (ValueError, IndexError, KeyError, TypeError):
        launcher.unavailable("supervisor_record_missing")


def exited(fd, timeout=0.0):
    return bool(select.select([fd], [], [], timeout)[0])


def wait_for_sleepers(supervisor):
    """Both sandboxed sleeps exist only after the marker was written."""
    deadline = time.monotonic() + SETTLE
    while time.monotonic() < deadline:
        if supervisor.poll() is not None:
            raise ValueError("Supervisor exited before the crash point")
        tree = descendants(supervisor.pid)
        if sum(1 for pid in tree if comm(pid) == "sleep") == 2:
            return tree
        time.sleep(0.05)
    raise TimeoutError("Sandbox did not reach the crash point")


def lock_free(trial, storage):
    try:
        with storage.locked(trial):
            return True
    except Exception:
        return False


def run(root, backup, as_pid_1=False):
    """as_pid_1 selects the AsPid1 negative control (tests only)."""
    import trial_storage as storage
    supervisor = subprocess.Popen(
        [sys.executable, "-I", "-B", "-c", SUPERVISOR, str(SCRIPTS), PAYLOAD, str(root),
         str(fixture_root(root)), "1" if as_pid_1 else "0"],
        cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True)
    pidfds = []
    try:
        tree = wait_for_sleepers(supervisor)
        for pid in tree:
            try:
                pidfds.append(os.pidfd_open(pid))
            except ProcessLookupError:
                raise ValueError("Sandbox process vanished before the crash") from None
        os.kill(supervisor.pid, signal.SIGKILL)
        supervisor.wait(timeout=TERMINATION)
        deadline = time.monotonic() + TERMINATION
        while time.monotonic() < deadline and not all(exited(fd) for fd in pidfds):
            time.sleep(0.05)
        checks = {"crash_point_reached": len(tree) >= 3,
                  "supervisor_killed": supervisor.returncode == -signal.SIGKILL,
                  "sandbox_terminated": all(exited(fd) for fd in pidfds)}
    finally:
        for fd in pidfds:
            # Measured above; never leave a survivor behind, even on failure.
            if not exited(fd):
                try:
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            os.close(fd)
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait()
        # The pipe holds at most the record line; never block on a stray writer.
        ready = select.select([supervisor.stdout], [], [], 1.0)[0]
        adopt_launches(os.read(supervisor.stdout.fileno(), 65536) if ready else b"")
        supervisor.stdout.close()
        supervisor.stderr.close()
    trials = [p for p in Path(root).iterdir() if p.name.startswith("des-trial-")]
    checks["single_trial"] = len(trials) == 1
    if not checks["single_trial"]:
        return checks, {}
    trial = trials[0]
    checks["lock_released"] = lock_free(trial, storage)
    before = storage.inspect(trial)
    # Streamed bytes exist but no checkpoint covers them yet.
    checks["partial_unsealed_after_crash"] = (before["integrity"] == "unsealed"
                                              and before["checkpoint"] == "allocated")
    checks["partial_output_preserved"] = (
        (trial / "evidence/synthetic-stdout.bin").read_bytes() == MARKER
        and (trial / "evidence/synthetic-stderr.bin").read_bytes() == b"")
    report = storage.seal(trial)
    checks["storage_consistent"] = report["integrity"] == "verified"
    checks["no_false_completion"] = (report["checkpoint"] == "recovered_partial"
                                     and report["execution_status"] is None)
    recovered = storage.recover(trial, backup)
    checks["recovery_verified"] = (recovered["integrity"] == "verified"
                                   and recovered["files"] == report["files"])
    observed = {"checkpoint": report["checkpoint"], "evidence_files": sorted(report["files"])}
    return checks, observed


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "supervisor_crash": "not_verified",
              "reason": "startup_required", "checks": {}, "observed": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-supervisor-crash-", dir="/tmp") as directory:
            base = Path(directory)
            (base / "store").mkdir(mode=0o700)
            (base / "backup").mkdir(mode=0o700)
            report["checks"], report["observed"] = run(base / "store", base / "backup")
        if report["checks"] and all(v is True for v in report["checks"].values()):
            report.update(supervisor_crash="observed_success", reason="synthetic_checks_only")
        else:
            report.update(supervisor_crash="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(supervisor_crash="failed", reason="interrupted")
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        report.update(supervisor_crash="failed", reason="supervisor_crash_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["supervisor_crash"] == "observed_success" else 1)
