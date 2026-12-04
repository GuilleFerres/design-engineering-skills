"""B01.2e: bounded lifecycle observations for fixed synthetic workloads only."""
import hashlib
import json
import os
import selectors
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import trial_bwrap_probe as startup

LIMIT = 4096
TIMEOUT = 4.0
CLEANUP = 2.0
SCENARIOS = ("normal", "orphan", "timeout", "stdout_limit", "stderr_limit")
PAYLOAD = r'''
import os, sys, time
mode, host_ns = sys.argv[1:]
if os.getpid() != 1 or os.readlink("/proc/self/ns/pid") == host_ns:
    raise RuntimeError("PID namespace required")
if os.read(0, 1) != b"G":
    raise RuntimeError("supervisor authorization missing")
os.write(1, b"PID1_READY\n")
if mode == "normal":
    os.write(1, b"NORMAL_DONE\n")
    sys.exit(0)
r, w = os.pipe()
child = os.fork()
if child == 0:
    os.close(r)
    grandchild = os.fork()
    if grandchild == 0:
        os.write(1, b"GRANDCHILD_READY\n")
        os.write(w, b"G")
        os.close(w)
        time.sleep(20)
        os._exit(0)
    os.write(1, b"CHILD_READY\n")
    os.write(w, b"C")
    os.close(w)
    if mode != "orphan":
        time.sleep(20)
    os._exit(0)
os.close(w)
ready = b""
while len(ready) < 2:
    chunk = os.read(r, 2-len(ready))
    if not chunk:
        raise RuntimeError("missing readiness")
    ready += chunk
os.close(r)
if sorted(ready) != [67, 71]:
    raise RuntimeError("invalid readiness")
if mode == "orphan":
    os.waitpid(child, 0)
    os.write(1, b"ORPHAN_READY\n")
    sys.exit(0)
os.write(1, b"TREE_READY\n")
if mode == "timeout":
    time.sleep(20)
elif mode in ("stdout_limit", "stderr_limit"):
    fd = 1 if mode == "stdout_limit" else 2
    for _ in range(32):
        os.write(fd, b"x" * 4096)
    time.sleep(20)
else:
    raise RuntimeError("unknown scenario")
'''


def probe_command(mode, host_ns, info_fd):
    if mode not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    return startup.probe_command()[:-3] + [
        "--cap-drop", "ALL", "--as-pid-1", "--info-fd", str(info_fd), "--",
        "/usr/bin/python3", "-I", "-B", "-c", PAYLOAD, mode, host_ns]


def pidfd_exited(fd):
    return bool(select.select([fd], [], [], 0)[0])


def identify_pid1(proc, info_fd, deadline):
    """Pin only the direct namespace-init child announced by our launcher."""
    data = bytearray()
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([info_fd], [], [], remaining)[0]:
            raise TimeoutError("Bubblewrap identity timeout")
        chunk = os.read(info_fd, 1024)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > 4096:
            raise ValueError("Oversized Bubblewrap identity")
    obj = json.loads(data)
    if type(obj) is not dict:
        raise ValueError("Invalid Bubblewrap identity")
    pid = obj.get("child-pid")
    if type(pid) is not int or pid <= 1 or pid in (os.getpid(), proc.pid):
        raise ValueError("Invalid namespace PID")
    fd = os.pidfd_open(pid)
    try:
        status = dict(line.split(":", 1) for line in
                      Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
        ns = [int(x) for x in status["NSpid"].split()]
        fdinfo = dict(line.split(":", 1) for line in
                      Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines() if ":" in line)
        if (proc.poll() is not None or int(status["PPid"]) != proc.pid
                or len(ns) < 2 or ns[0] != pid or ns[-1] != 1
                or int(fdinfo["Pid"]) != pid or pidfd_exited(fd)):
            raise ValueError("Unverified namespace init identity")
        return fd
    except BaseException:
        os.close(fd)
        raise


def cancel_pid1(fd):
    signal.pidfd_send_signal(fd, signal.SIGKILL)


def capture(mode, host_ns):
    """Bound combined retained bytes; signal only a pinned namespace init."""
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    eof = set()
    reason = None
    overflow_stream = None
    total = 0
    killed = False
    start = time.monotonic()
    info_r, info_w = os.pipe()
    try:
        proc = subprocess.Popen(probe_command(mode, host_ns, info_w), cwd="/",
                                env={"LANG": "C"}, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                close_fds=True, pass_fds=(info_w,), bufsize=0,
                                start_new_session=True)
    except BaseException:
        os.close(info_r)
        raise
    finally:
        os.close(info_w)
    deadline = start + TIMEOUT
    cleanup_deadline = None
    pidfd = None
    pid1_signal_sent = False
    pid1_exit_observed = False
    try:
        try:
            pidfd = identify_pid1(proc, info_r, deadline)
            proc.stdin.write(b"G")
            proc.stdin.flush()
        finally:
            proc.stdin.close()
        with selectors.DefaultSelector() as selector:
            for name in buffers:
                pipe = getattr(proc, name)
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, name)
            while True:
                now = time.monotonic()
                if len(eof) == 2 and proc.poll() is not None and pidfd_exited(pidfd):
                    break
                if reason is None and now >= deadline:
                    reason = "timeout"
                if reason is not None and cleanup_deadline is None:
                    if not pidfd_exited(pidfd):
                        cancel_pid1(pidfd)
                        pid1_signal_sent = True
                    cleanup_deadline = now + CLEANUP
                end = cleanup_deadline if cleanup_deadline is not None else deadline
                if now >= end:
                    break
                try:
                    events = selector.select(min(0.05, end-now))
                    for key, _ in sorted(events, key=lambda event: event[0].data != "stdout"):
                        try:
                            chunk = os.read(key.fd, 4096)
                        except BlockingIOError:
                            continue
                        name = key.data
                        if not chunk:
                            eof.add(name)
                            selector.unregister(key.fileobj)
                            continue
                        room = max(0, LIMIT-total)
                        retained = chunk[:room]
                        buffers[name].extend(retained)
                        total += len(retained)
                        if len(chunk) > room and reason is None:
                            reason = "output_limit"
                            overflow_stream = name
                except KeyboardInterrupt:
                    reason = reason or "interrupted"
    finally:
        try:
            if pidfd is not None and not pidfd_exited(pidfd):
                try:
                    cancel_pid1(pidfd)
                except OSError:
                    pass
            if proc.poll() is None:
                proc.kill()
                killed = True
            try:
                proc.wait(timeout=CLEANUP)
            except subprocess.TimeoutExpired:
                pass
            pid1_exit_observed = pidfd is not None and pidfd_exited(pidfd)
        finally:
            os.close(info_r)
            if pidfd is not None:
                os.close(pidfd)
            for name in buffers:
                getattr(proc, name).close()
    return {"reason": reason, "returncode": proc.returncode,
            "launcher_reaped": proc.returncode is not None,
            "launcher_killed": killed, "both_pipes_eof": len(eof) == 2,
            "pid1_identified": pidfd is not None, "pid1_signal_sent": pid1_signal_sent,
            "pid1_exit_observed": pid1_exit_observed,
            "overflow_stream": overflow_stream,
            "stdout": bytes(buffers["stdout"]), "stderr": bytes(buffers["stderr"]),
            "retained_bytes": total,
            "elapsed_seconds": time.monotonic()-start}


def assess(mode, result):
    stdout = result["stdout"]
    markers = {b"PID1_READY"}
    if mode == "normal":
        markers.add(b"NORMAL_DONE")
    else:
        markers.update((b"CHILD_READY", b"GRANDCHILD_READY",
                        b"ORPHAN_READY" if mode == "orphan" else b"TREE_READY"))
    expected_reason = ("timeout" if mode == "timeout" else
                       "output_limit" if mode.endswith("_limit") else None)
    bounded = (result["retained_bytes"] == len(stdout)+len(result["stderr"])
               and 0 <= result["retained_bytes"] <= LIMIT)
    expected_exit = (result["returncode"] == 0 if expected_reason is None
                     else result["returncode"] is not None and result["returncode"] != 0
                     and result["pid1_signal_sent"])
    correct_stream = (result["overflow_stream"] == mode.split("_")[0]
                      if mode.endswith("_limit") else result["overflow_stream"] is None)
    return {
        "readiness_observed": markers <= set(stdout.splitlines()),
        "expected_stop": result["reason"] == expected_reason and expected_exit and correct_stream,
        "bounded_capture": bounded and (result["retained_bytes"] == LIMIT if mode.endswith("_limit") else True),
        "launcher_reaped": result["launcher_reaped"],
        "namespace_init_verified": result["pid1_identified"],
        "namespace_init_exited": result["pid1_exit_observed"],
        "no_launcher_kill_fallback": not result["launcher_killed"],
        "both_pipes_eof": result["both_pipes_eof"],
        "bounded_elapsed": result["elapsed_seconds"] < TIMEOUT + 2*CLEANUP,
    }


def lifecycle_probe():
    report = {"schema_version": 1, "lifecycle": "not_verified",
              "reason": "startup_required", "checks": {}, "observations": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        host_ns = os.readlink("/proc/self/ns/pid")
        for mode in SCENARIOS:
            result = capture(mode, host_ns)
            checks = assess(mode, result)
            report["checks"].update({mode+"_"+k: v for k, v in checks.items()})
            report["observations"][mode] = {
                k: result[k] for k in ("reason", "returncode", "retained_bytes", "overflow_stream",
                             "pid1_identified", "pid1_signal_sent", "pid1_exit_observed", "launcher_killed")}
            for stream in ("stdout", "stderr"):
                # Only fixed synthetic bytes; retain their hashes and size.
                report["observations"][mode][stream+"_sha256"] = hashlib.sha256(result[stream]).hexdigest()
                report["observations"][mode][stream+"_bytes"] = len(result[stream])
            if not all(checks.values()):
                report.update(lifecycle="failed", reason="scenario_failed")
                return report
        report.update(lifecycle="observed_success", reason="synthetic_checks_only")
    except KeyboardInterrupt:
        report.update(lifecycle="failed", reason="interrupted")
    except (OSError, ValueError, KeyError, AttributeError):
        report.update(lifecycle="failed", reason="probe_error")
    return report


if __name__ == "__main__":
    report = lifecycle_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["lifecycle"] == "observed_success" else 1)
