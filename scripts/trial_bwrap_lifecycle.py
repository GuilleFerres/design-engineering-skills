"""B01.2e: bounded lifecycle observations for fixed synthetic workloads only."""
import hashlib
import json
import os
import selectors
import subprocess
import sys
import time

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


def probe_command(mode, host_ns):
    if mode not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    return startup.probe_command()[:-3] + [
        "--cap-drop", "ALL", "--as-pid-1", "--",
        "/usr/bin/python3", "-I", "-B", "-c", PAYLOAD, mode, host_ns]


def capture(mode, host_ns):
    """Bound combined retained bytes and time; never signal a host PID by number."""
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    eof = set()
    reason = None
    overflow_stream = None
    total = 0
    killed = False
    start = time.monotonic()
    proc = subprocess.Popen(probe_command(mode, host_ns), cwd="/",
                            env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            close_fds=True, bufsize=0, start_new_session=True)
    deadline = start + TIMEOUT
    cleanup_deadline = None
    try:
        with selectors.DefaultSelector() as selector:
            for name in buffers:
                pipe = getattr(proc, name)
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, name)
            while True:
                now = time.monotonic()
                if len(eof) == 2 and proc.poll() is not None:
                    break
                if reason is None and now >= deadline:
                    reason = "timeout"
                if reason is not None and cleanup_deadline is None:
                    # Only our Popen child. Bubblewrap's die-with-parent and
                    # the synthetic PID1 lifecycle are tested, not assumed.
                    if proc.poll() is None:
                        proc.kill()
                        killed = True
                    cleanup_deadline = now + CLEANUP
                end = cleanup_deadline if cleanup_deadline is not None else deadline
                if now >= end:
                    break
                try:
                    events = selector.select(min(0.05, end-now))
                    for key, _ in events:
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
        if proc.poll() is None:
            proc.kill()
            killed = True
        try:
            proc.wait(timeout=CLEANUP)
        except subprocess.TimeoutExpired:
            pass
        for name in buffers:
            getattr(proc, name).close()
    return {"reason": reason, "returncode": proc.returncode,
            "launcher_reaped": proc.returncode is not None,
            "launcher_killed": killed, "both_pipes_eof": len(eof) == 2,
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
                     and result["launcher_killed"])
    correct_stream = (result["overflow_stream"] == mode.split("_")[0]
                      if mode.endswith("_limit") else result["overflow_stream"] is None)
    return {
        "readiness_observed": markers <= set(stdout.splitlines()),
        "expected_stop": result["reason"] == expected_reason and expected_exit and correct_stream,
        "bounded_capture": bounded and (result["retained_bytes"] == LIMIT if mode.endswith("_limit") else True),
        "launcher_reaped": result["launcher_reaped"],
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
                k: result[k] for k in ("reason", "returncode", "retained_bytes", "overflow_stream")}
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
    except (OSError, ValueError):
        report.update(lifecycle="failed", reason="probe_error")
    return report


if __name__ == "__main__":
    report = lifecycle_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["lifecycle"] == "observed_success" else 1)
