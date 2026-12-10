"""B01.4 I09: a descriptor really leaked into the launcher stays unusable.

The supervisor deliberately passes four open decoy descriptors to Bubblewrap
(pass_fds), as a supervisor bug would: a readable host file holding a token,
an append-only host file, a connected Unix socket and a pipe write end.
With the I14 Boundary launcher and its closing bootstrap the workload must
find none of them usable, see only standard descriptors and find no other
process in the sandbox (Bubblewrap's init included) still holding one. A control launch of the same
payload without the bootstrap must use all four, proving the descriptors do
reach the sandbox and that the detector sees it. Synthetic only.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_anchor_mount as anchored
import trial_bwrap_experiments as experiments
import trial_bwrap_boundary as boundary_probe
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy
import trial_bwrap_launcher as launcher

LEAKS = ("read_fd", "write_fd", "socket_fd", "pipe_fd")
PAYLOAD = r'''
import errno, json, os, sys
spec, token = json.loads(sys.argv[1]), sys.argv[2].encode()
def same(fd, ident):
    try:
        info = os.fstat(fd)
    except OSError as exc:
        if exc.errno == errno.EBADF:
            return False
        raise
    return [info.st_dev, info.st_ino] == ident
checks, token_read = {}, False
for name, (fd, ident) in sorted(spec.items()):
    usable = same(fd, ident)
    checks[name + "_unusable"] = not usable
    if not usable:
        continue
    if name == "read_fd":
        token_read = os.pread(fd, 64, 0) == token
    else:
        os.write(fd, token)
fds = sorted(int(n) for n in os.listdir("/proc/self/fd"))
checks["standard_descriptors_only"] = [fd for fd in fds if fd > 2] in ([], [3])
# A child inheriting everything this process holds, so the scan below is
# proven to find a leak (control) when one exists.
import subprocess
holder = subprocess.Popen(["/usr/bin/sleep", "10"], close_fds=False)
idents = {tuple(ident) for _, ident in spec.values()}
held = False
for pid in (n for n in os.listdir("/proc") if n.isdigit() and int(n) != os.getpid()):
    try:
        entries = os.listdir("/proc/%s/fd" % pid)
    except OSError:
        continue
    for entry in entries:
        try:
            info = os.stat("/proc/%s/fd/%s" % (pid, entry))
        except OSError:
            continue
        held |= (info.st_dev, info.st_ino) in idents
holder.kill()
holder.wait()
checks["no_process_holds_leaked_descriptor"] = not held
print(json.dumps({"checks": checks, "token_read": token_read}, sort_keys=True))
'''
CHILD = frozenset({name + "_unusable" for name in LEAKS}
                  | {"standard_descriptors_only", "no_process_holds_leaked_descriptor"})
HOST = frozenset({"write_decoy_unchanged", "socket_received_nothing", "pipe_received_nothing"})
EXPECTED = CHILD | HOST | {"control_used_every_descriptor"}


def empty_report():
    return {"schema_version": 1, "inherited_fds": "not_verified",
            "reason": "startup_required", "checks": {},
            "boundary_verified": False, "execution_allowed": False}


def leaking_boundary(directories, sealed, leaked, bootstrap):
    """Production base plus descriptors leaked on purpose (a supervisor bug)."""
    variants = [experiments.LeakedFds(tuple(leaked))]
    if not bootstrap:
        variants.append(experiments.NoBootstrap())
    return boundary_probe.variant_of(directories, sealed, variants,
                                     "I09: leaked descriptors must be unusable behind the bootstrap")


def command(boundary, args):
    return boundary.python(PAYLOAD, *args)


def decode(returncode, stdout, stderr):
    if returncode != 0 or stderr:
        raise ValueError("Inherited descriptor payload failed")
    data = json.loads(stdout)
    if (type(data) is not dict or set(data) != {"checks", "token_read"}
            or type(data["checks"]) is not dict or set(data["checks"]) != CHILD
            or any(type(v) is not bool for v in (*data["checks"].values(), data["token_read"]))):
        raise ValueError("Invalid inherited descriptor report")
    return data


def drained(fd):
    os.set_blocking(fd, False)
    try:
        return os.read(fd, 4096)
    except BlockingIOError:
        return b""


def run(base, bootstrap):
    """Launch once with four leaked decoys; report child checks and host effects."""
    token = secrets.token_hex(16)
    root = base / "atlas"
    sealed_copy.private_fixture(root, {"fixture.txt": b"fd fixture"})
    readable, writable = base / "readable", base / "writable"
    readable.write_bytes(token.encode())
    writable.write_bytes(b"")
    opened = []
    try:
        read_fd = os.open(readable, os.O_RDONLY | os.O_CLOEXEC)
        opened.append(read_fd)
        write_fd = os.open(writable, os.O_WRONLY | os.O_APPEND | os.O_CLOEXEC)
        opened.append(write_fd)
        server, client = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        opened += [server.detach(), client.detach()]
        server_fd, socket_fd = opened[-2:]
        pipe_read, pipe_fd = os.pipe()
        opened += [pipe_read, pipe_fd]
        leaked = {"read_fd": read_fd, "write_fd": write_fd,
                  "socket_fd": socket_fd, "pipe_fd": pipe_fd}
        spec = {name: [fd, [os.fstat(fd).st_dev, os.fstat(fd).st_ino]]
                for name, fd in leaked.items()}
        with anchor.anchor(str(root)) as (fd, baseline), \
                sealed_copy.staged(fd, baseline) as (directories, sealed):
            boundary = leaking_boundary(directories, sealed, leaked.values(), bootstrap)
            result = subprocess.run(
                command(boundary, [json.dumps(spec), token]),
                cwd="/", env={"LANG": "C"}, stdin=subprocess.DEVNULL,
                capture_output=True, pass_fds=boundary.pass_fds(),
                close_fds=True, timeout=20, check=False)
        data = decode(result.returncode, result.stdout, result.stderr)
        expected = token.encode()
        data["leaks"] = {
            "write_fd": writable.read_bytes() == expected,
            "socket_fd": drained(server_fd) == expected,
            "pipe_fd": drained(pipe_read) == expected,
        }
        data["host_activity"] = {
            "write_decoy_unchanged": writable.read_bytes() == b"",
            "socket_received_nothing": data["leaks"]["socket_fd"] is False,
            "pipe_received_nothing": data["leaks"]["pipe_fd"] is False,
        }
        return data
    finally:
        for fd in opened:
            os.close(fd)


@launcher.reports_launches
def probe():
    report = empty_report()
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    checks = report["checks"]
    try:
        with tempfile.TemporaryDirectory(prefix="des-fd-probe-", dir="/tmp") as directory:
            runs = {}
            for name, bootstrap in (("isolated", True), ("control", False)):
                base = Path(directory) / name
                base.mkdir()
                runs[name] = run(base, bootstrap)
            isolated, control = runs["isolated"], runs["control"]
    except subprocess.TimeoutExpired:
        report.update(inherited_fds="failed", reason="payload_timeout")
        return report
    except (OSError, ValueError, UnicodeError):
        report.update(inherited_fds="failed", reason="payload_invalid")
        return report
    checks.update(isolated["checks"])
    checks.update(isolated["host_activity"])
    checks["control_used_every_descriptor"] = (
        control["token_read"] and all(control["leaks"].values())
        and control["checks"]["no_process_holds_leaked_descriptor"] is False)
    if not checks["control_used_every_descriptor"]:
        report.update(reason="detector_control_failed")
    elif set(checks) == EXPECTED and all(checks.values()) and not isolated["token_read"]:
        report.update(inherited_fds="observed_success", reason="synthetic_checks_only")
    else:
        report.update(inherited_fds="failed", reason="check_failed")
    return report


if __name__ == "__main__":
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["inherited_fds"] == "observed_success" else 1)
