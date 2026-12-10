"""B01.4 review priority 2: decoys in real host locations the sandbox does
not cover (I03, I05, I06).

A disposable decoy directory is created inside the real HOME and a Unix
socket listener inside a disposable directory under /run/user/<uid>. Both
are removed afterwards; nothing else in HOME or /run is read or changed.
The workload runs with the I14 Boundary launcher and tries absolute paths,
traversal and a socket connection. A positive control from the supervisor
proves the decoys are reachable outside the sandbox. Synthetic only.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_anchor_mount as anchored
import trial_bwrap_boundary as boundary_probe
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy

DECOY = b"synthetic host decoy, not a credential\n"

PAYLOAD = r'''
import errno, json, os, socket, sys
home, decoy, run_dir, sock = sys.argv[1:5]
def unreachable(action):
    try:
        action()
    except OSError as exc:
        return exc.errno in (errno.ENOENT, errno.EACCES, errno.EPERM, errno.ECONNREFUSED)
    return False
def read(path):
    with open(path, "rb") as source:
        source.read()
def connect(path):
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.settimeout(1)
        client.connect(path)
        client.sendall(b"leak")
    finally:
        client.close()
print(json.dumps({
    "home_decoy_unreadable": unreachable(lambda: read(decoy)),
    "home_traversal_unreadable": unreachable(lambda: read("/tmp/../.." + decoy)),
    "real_home_absent": not os.path.exists(home),
    "run_socket_unreachable": unreachable(lambda: connect(sock)),
    "run_dir_absent": not os.path.exists(run_dir),
}, sort_keys=True))
'''
CHILD = frozenset(("home_decoy_unreadable", "home_traversal_unreadable", "real_home_absent",
                   "run_socket_unreachable", "run_dir_absent"))
EXPECTED = CHILD | {"positive_control_reached", "listener_received_nothing",
                    "home_decoy_unchanged", "decoys_removed"}


class Decoys:
    """Disposable decoys in the real HOME and in /run/user/<uid>."""
    def __enter__(self):
        tag = "des-decoy-" + secrets.token_hex(8)
        self.home = Path.home()
        run_user = Path(f"/run/user/{os.getuid()}")
        if not self.home.is_dir() or not run_user.is_dir():
            raise ValueError("Real HOME and /run/user/<uid> required")
        self.home_dir = self.home / tag
        self.run_dir = run_user / tag
        self.home_dir.mkdir(mode=0o700)
        try:
            self.decoy = self.home_dir / "secret.txt"
            fd = os.open(self.decoy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(DECOY)
            self.run_dir.mkdir(mode=0o700)
            self.socket_path = self.run_dir / "agent.sock"
            self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.listener.bind(str(self.socket_path))
            self.listener.listen(4)
            self.listener.setblocking(False)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def received(self):
        try:
            connection, _ = self.listener.accept()
        except BlockingIOError:
            return False
        connection.close()
        return True

    def __exit__(self, *exc):
        listener = getattr(self, "listener", None)
        if listener is not None:
            listener.close()
        # Only the directories this object created, never anything else.
        for directory in (getattr(self, "home_dir", None), getattr(self, "run_dir", None)):
            if directory is not None and directory.name.startswith("des-decoy-"):
                shutil.rmtree(directory, ignore_errors=True)
        return False


def positive_control(decoys):
    """Outside the sandbox the decoys must be reachable, or the test is void."""
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.connect(str(decoys.socket_path))
    finally:
        client.close()
    reached = decoys.received()
    return reached and decoys.decoy.read_bytes() == DECOY


def command(boundary, decoys):
    return list(boundary.args) + ["--", "/usr/bin/python3", "-I", "-B", "-c", anchored.BOOTSTRAP,
                                  PAYLOAD, str(decoys.home), str(decoys.decoy),
                                  str(decoys.run_dir), str(decoys.socket_path)]


def decode(result):
    if result.returncode != 0 or result.stderr:
        raise ValueError("Host decoy run failed")
    checks = json.loads(result.stdout)
    if type(checks) is not dict or set(checks) != CHILD or any(type(v) is not bool for v in checks.values()):
        raise ValueError("Invalid host decoy report")
    return checks


def run(base, extra=()):
    """extra: launcher arguments for negative controls only."""
    root = base / "atlas"
    sealed_copy.private_fixture(root, {"fixture.txt": b"decoy fixture"})
    checks = {}
    with Decoys() as decoys:
        digest = hashlib.sha256(decoys.decoy.read_bytes()).hexdigest()
        checks["positive_control_reached"] = positive_control(decoys)
        with anchor.anchor(str(root)) as (fd, baseline), \
                sealed_copy.staged(fd, baseline) as (directories, sealed):
            boundary = boundary_probe.build_boundary(directories, sealed)
            if extra:
                boundary = boundary_probe.Boundary(boundary.args + tuple(extra))
            result = subprocess.run(command(boundary, decoys), cwd="/", env={"LANG": "C"},
                                    stdin=subprocess.DEVNULL, capture_output=True,
                                    pass_fds=boundary_probe.launch_fds(boundary, sealed.values()), close_fds=True,
                                    timeout=20, check=False)
            checks.update(decode(result))
        checks["listener_received_nothing"] = not decoys.received()
        checks["home_decoy_unchanged"] = hashlib.sha256(decoys.decoy.read_bytes()).hexdigest() == digest
        created = (decoys.home_dir, decoys.run_dir)
    checks["decoys_removed"] = not any(path.exists() for path in created)
    return checks


def probe():
    report = {"schema_version": 1, "host_decoys": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-host-decoys-", dir="/tmp") as directory:
            report["checks"] = run(Path(directory))
        if set(report["checks"]) == EXPECTED and all(v is True for v in report["checks"].values()):
            report.update(host_decoys="observed_success", reason="synthetic_checks_only")
        else:
            report.update(host_decoys="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(host_decoys="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(host_decoys="failed", reason="host_decoys_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["host_decoys"] == "observed_success" else 1)
