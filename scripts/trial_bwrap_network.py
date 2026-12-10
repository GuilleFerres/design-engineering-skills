"""B01.2c: fixed local network isolation probe, no external traffic."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import tempfile

import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

PAYLOAD = r'''
import errno, json, os, socket, sys
host_ns, p4, p6, u4, u6, unix_path, abstract_name, token = sys.argv[1:]
checks = {"network_namespace_distinct": os.readlink("/proc/self/ns/net") != host_ns}
errors = {errno.ECONNREFUSED, errno.ENETUNREACH, errno.EHOSTUNREACH,
          errno.EACCES, errno.EPERM, errno.ENOENT, errno.EADDRNOTAVAIL}
def blocked(name, family, kind, address):
    try:
        with socket.socket(family, kind) as s:
            s.settimeout(0.5)
            s.connect(address)
            s.sendall(token.encode())
    except OSError as exc:
        checks[name] = exc.errno in errors
    else:
        checks[name] = False

blocked("tcp_ipv4_blocked", socket.AF_INET, socket.SOCK_STREAM, ("127.0.0.1", int(p4)))
blocked("tcp_ipv6_blocked", socket.AF_INET6, socket.SOCK_STREAM, ("::1", int(p6)))
blocked("unix_path_blocked", socket.AF_UNIX, socket.SOCK_STREAM, unix_path)
blocked("unix_abstract_blocked", socket.AF_UNIX, socket.SOCK_STREAM, "\0" + abstract_name)
# UDP send success is not proof of delivery. Host checks actual reception.
# The same local-only receiver test covers DNS transport, not real DNS resolution.
for name, family, address in (
        ("udp_ipv4_attempted", socket.AF_INET, ("127.0.0.1", int(u4))),
        ("udp_ipv6_attempted", socket.AF_INET6, ("::1", int(u6)))):
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.sendto(token.encode(), address)
        checks[name] = True
    except OSError as exc:
        checks[name] = exc.errno in errors
print(json.dumps(checks, sort_keys=True))
'''
CHILD_CHECKS = frozenset(("network_namespace_distinct", "tcp_ipv4_blocked",
                          "tcp_ipv6_blocked", "unix_path_blocked",
                          "unix_abstract_blocked", "udp_ipv4_attempted",
                          "udp_ipv6_attempted"))


def decode_checks(stdout):
    data = json.loads(stdout)
    if type(data) is not dict or set(data) != CHILD_CHECKS:
        raise ValueError("Unexpected network check inventory")
    if any(type(value) is not bool for value in data.values()):
        raise ValueError("Unexpected network check result")
    return data


def receiver(stack, family, kind, address):
    s = stack.enter_context(socket.socket(family, kind))
    if family == socket.AF_INET6:
        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    s.bind(address)
    if kind == socket.SOCK_STREAM:
        s.listen(4)
    s.setblocking(False)
    return s


def positive_control(s, token):
    """Prove each receiver works from the host, before testing isolation."""
    with socket.socket(s.family, s.type) as sender:
        sender.settimeout(1)
        if s.type == socket.SOCK_STREAM:
            sender.connect(s.getsockname())
            sender.sendall(token)
            if not select.select([s], [], [], 1)[0]:
                return False
            conn, _ = s.accept()
            with conn:
                conn.settimeout(1)
                return conn.recv(128) == token
        sender.sendto(token, s.getsockname())
        if not select.select([s], [], [], 1)[0]:
            return False
        return s.recv(128) == token


def probe_command(boundary, args):
    return boundary.python(PAYLOAD, *args)


def network_probe():
    report = {"schema_version": 1, "network": "not_verified",
              "reason": "startup_required", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-net-probe-", dir="/tmp") as directory, ExitStack() as stack:
            path = str(Path(directory) / "receiver.sock")
            abstract = "des-net-" + secrets.token_hex(12)
            token = secrets.token_hex(16)
            listeners = {
                "tcp_ipv4": receiver(stack, socket.AF_INET, socket.SOCK_STREAM, ("127.0.0.1", 0)),
                "tcp_ipv6": receiver(stack, socket.AF_INET6, socket.SOCK_STREAM, ("::1", 0)),
                "udp_ipv4": receiver(stack, socket.AF_INET, socket.SOCK_DGRAM, ("127.0.0.1", 0)),
                "udp_ipv6": receiver(stack, socket.AF_INET6, socket.SOCK_DGRAM, ("::1", 0)),
                "unix_path": receiver(stack, socket.AF_UNIX, socket.SOCK_STREAM, path),
                "unix_abstract": receiver(stack, socket.AF_UNIX, socket.SOCK_STREAM, "\0" + abstract),
            }
            controls = [positive_control(s, token.encode()) for s in listeners.values()]
            report["checks"]["host_receivers_positive_control"] = all(controls)
            if not all(controls):
                report["reason"] = "host_control_failed"
                return report
            args = [os.readlink("/proc/self/ns/net")] + [
                str(listeners[k].getsockname()[1]) for k in
                ("tcp_ipv4", "tcp_ipv6", "udp_ipv4", "udp_ipv6")
            ] + [path, abstract, token]
            try:
                fixture = stack.enter_context(launcher.synthetic_fixture(
                    Path(directory) / "atlas", {"fixture.txt": b"network fixture"}))
                boundary = launcher.production(fixture=fixture)
                result = subprocess.run(probe_command(boundary, args), cwd="/", env={"LANG": "C"},
                                        stdin=subprocess.DEVNULL, capture_output=True,
                                        pass_fds=boundary.pass_fds(), close_fds=True,
                                        timeout=10, check=False)
                if result.returncode or result.stderr:
                    report.update(network="failed", reason="payload_failed")
                else:
                    report["checks"].update(decode_checks(result.stdout))
                    report.update(network="failed", reason="check_failed")
            except subprocess.TimeoutExpired:
                report.update(network="failed", reason="payload_timeout")
            except (OSError, ValueError, UnicodeError):
                report.update(network="failed", reason="payload_invalid")
            ready = select.select(list(listeners.values()), [], [], 0.3)[0]
            for name, s in listeners.items():
                report["checks"][name + "_host_no_activity"] = s not in ready
            if ready:
                report.update(network="failed", reason="host_activity_detected")
            elif (set(report["checks"]) == CHILD_CHECKS | {"host_receivers_positive_control"} |
                  {name + "_host_no_activity" for name in listeners}
                  and all(report["checks"].values())):
                report.update(network="observed_success", reason="synthetic_checks_only")
    except (OSError, ValueError):
        report.update(network="not_verified", reason="host_receiver_or_control_unavailable")
    return report


if __name__ == "__main__":
    report = network_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["network"] == "observed_success" else 1)
