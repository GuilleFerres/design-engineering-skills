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

Builders that take a launcher Boundary are relayed through the launcher's
Relay variant, so the relay runs after the descriptor-closing bootstrap and
every intermediate process starts with descriptors above 2 closed (9b.4,
decision D6). Before 9b.4 the relay ran before the bootstrap and the
intermediates inherited every descriptor Bubblewrap passed. Builders still
returning raw argv without the bootstrap (filesystem, not migrated yet) keep
the legacy rewrite after "--".
"""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_bwrap_experiments as experiments
import trial_bwrap_filesystem as filesystem
import trial_bwrap_host_decoys as host_decoys
import trial_bwrap_network as network
import trial_bwrap_network_external as network_external
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

PYTHON = ["/usr/bin/python3", "-I", "-B", "-c"]
RELAY = launcher.RELAY
BOOTSTRAP = launcher.anchored.BOOTSTRAP
JUSTIFICATION = "I07: the probe payload is relayed through descendants after the bootstrap"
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
    """Legacy: route a python payload without the bootstrap through the relay.

    A payload behind the bootstrap is refused: inserting the relay before it
    would let intermediates inherit every descriptor (D6). Use relayed_boundary().
    """
    if depth == 0:
        return list(argv)
    if "--" not in argv:
        raise ValueError("No payload separator")
    index = argv.index("--") + 1
    if argv[index:index + 4] != PYTHON or len(argv) < index + 5 or argv[index + 4] == BOOTSTRAP:
        raise ValueError("Unexpected payload shape")
    return argv[:index + 4] + [RELAY, str(depth)] + argv[index + 4:]


def relayed_boundary(boundary, depth):
    """The same spec plus the launcher's Relay variant (depth 0: unchanged)."""
    if depth == 0:
        return boundary
    spec = boundary.spec
    return experiments.build(fixture=spec.fixture, info_fd=spec.info_fd,
                             variants=spec.variants + (experiments.Relay(depth),),
                             justification=JUSTIFICATION)


@contextmanager
def descend(module, builder, depth):
    """Yields the list of launches that went through the relay."""
    original = getattr(module, builder)
    launches = []

    def wrapped(*args, **kwargs):
        if args and type(args[0]) is launcher.Boundary:
            argv = original(relayed_boundary(args[0], depth), *args[1:], **kwargs)
        else:
            argv = at_depth(original(*args, **kwargs), depth)
        if RELAY not in argv:
            raise ValueError("Builder ignored the relay")
        launches.append(argv)
        return argv
    setattr(module, builder, wrapped)
    try:
        yield launches
    finally:
        setattr(module, builder, original)


def witness(depth):
    with tempfile.TemporaryDirectory(prefix="des-descendants-", dir="/tmp") as directory, \
            launcher.synthetic_fixture(Path(directory) / "atlas", {"fixture.txt": b"witness"}) as sealed:
        boundary = relayed_boundary(launcher.production(fixture=sealed), depth)
        result = subprocess.run(boundary.python(WITNESS), cwd="/", env={"LANG": "C"},
                                stdin=subprocess.DEVNULL, capture_output=True,
                                pass_fds=boundary.pass_fds(), close_fds=True, timeout=10, check=False)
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
