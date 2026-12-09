"""B01.4 I07: child and grandchild attempt the same accesses.

The capability probes (filesystem, loopback network, external network and
DNS, host decoys) run unchanged, with their own decoys and controls, but
their payload is started through a fixed relay inside the sandbox: at depth
0 the relay execs the payload; otherwise it starts another relay one level
down, passing every descriptor it holds, and forwards its output and exit
status. Each probe must reach observed_success with exactly the same checks
and values at depths 1 and 2 as in the initial process. A witness payload
proves the requested depth is the real one. The process probe already runs
its checks at three levels. Synthetic only.
"""
from contextlib import contextmanager
import json
import subprocess
import sys

import trial_bwrap_filesystem as filesystem
import trial_bwrap_host_decoys as host_decoys
import trial_bwrap_network as network
import trial_bwrap_network_external as network_external
import trial_bwrap_probe as startup

PYTHON = ["/usr/bin/python3", "-I", "-B", "-c"]
RELAY = r'''
import os, subprocess, sys
depth, code, args = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
if depth == 0:
    os.execv("/usr/bin/python3", ["/usr/bin/python3", "-I", "-B", "-c", code, *args])
relay = open("/proc/self/cmdline", "rb").read().split(b"\0")[4].decode()
# close_fds=False: the descendant inherits everything this process holds.
result = subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", relay, str(depth - 1), code, *args],
                        close_fds=False)
sys.exit(result.returncode)
'''
WITNESS = r'''
import os
hops, pid = 0, os.getppid()
while pid != 1:
    hops += 1
    pid = int(open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()[1])
print(hops)
'''
DEPTHS = (1, 2)
# name, module, command builder, probe function, report status key
PROBES = (
    ("filesystem", filesystem, "probe_command", "filesystem_probe", "filesystem"),
    ("network", network, "probe_command", "network_probe", "network"),
    ("network_external", network_external, "command", "network_external_probe", "network_external"),
    ("host_decoys", host_decoys, "command", "probe", "host_decoys"),
)


def empty_report():
    return {"schema_version": 1, "descendants": "not_verified",
            "reason": "startup_required", "checks": {},
            "boundary_verified": False, "execution_allowed": False}


def expected_checks():
    checks = {"witness_depth_%d" % depth for depth in (0, *DEPTHS)}
    for name, *_ in PROBES:
        checks.add(name + "_depth_0_observed_success")
        for depth in DEPTHS:
            checks.add("%s_depth_%d_observed_success" % (name, depth))
            checks.add("%s_depth_%d_same_checks" % (name, depth))
            checks.add("%s_depth_%d_relayed" % (name, depth))
    return checks


def at_depth(argv, depth):
    """Route the fixed python payload after "--" through the relay."""
    if depth == 0:
        return list(argv)
    if "--" not in argv:
        raise ValueError("No payload separator")
    index = argv.index("--") + 1
    if argv[index:index + 4] != PYTHON or len(argv) < index + 5:
        raise ValueError("Unexpected payload shape")
    return argv[:index + 4] + [RELAY, str(depth)] + argv[index + 4:]


@contextmanager
def descend(module, builder, depth):
    """Yields the list of launches that went through the relay."""
    original = getattr(module, builder)
    relayed = []

    def wrapped(*args, **kwargs):
        argv = at_depth(original(*args, **kwargs), depth)
        relayed.append(argv)
        return argv
    setattr(module, builder, wrapped)
    try:
        yield relayed
    finally:
        setattr(module, builder, original)


def witness(depth):
    argv = at_depth(startup.probe_command()[:-3] + ["--", *PYTHON, WITNESS], depth)
    result = subprocess.run(argv, cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                            capture_output=True, close_fds=True, timeout=10, check=False)
    if result.returncode or result.stderr:
        raise ValueError("Witness failed")
    return int(result.stdout)


def descendants_probe():
    report = empty_report()
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    checks = report["checks"]
    try:
        for depth in (0, *DEPTHS):
            checks["witness_depth_%d" % depth] = witness(depth) == depth
        for name, module, builder, function, key in PROBES:
            base = getattr(module, function)()
            checks[name + "_depth_0_observed_success"] = base[key] == "observed_success"
            for depth in DEPTHS:
                with descend(module, builder, depth) as relayed:
                    result = getattr(module, function)()
                # Without this, a probe that bypassed the builder would rerun
                # at depth 0 and match trivially.
                checks["%s_depth_%d_relayed" % (name, depth)] = bool(relayed)
                checks["%s_depth_%d_observed_success" % (name, depth)] = (
                    result[key] == "observed_success")
                checks["%s_depth_%d_same_checks" % (name, depth)] = (
                    result["checks"] == base["checks"])
    except subprocess.TimeoutExpired:
        report.update(descendants="failed", reason="payload_timeout")
        return report
    except (OSError, ValueError):
        report.update(descendants="failed", reason="payload_invalid")
        return report
    if set(checks) == expected_checks() and all(checks.values()):
        report.update(descendants="observed_success", reason="synthetic_checks_only")
    else:
        report.update(descendants="failed", reason="check_failed")
    return report


if __name__ == "__main__":
    report = descendants_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["descendants"] == "observed_success" else 1)
