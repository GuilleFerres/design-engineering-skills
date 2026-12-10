"""B01.4 I08: no traffic to host addresses outside loopback, nor DNS.

Synthetic TCP/UDP receivers listen on this host's own non-loopback IPv4
and global IPv6 addresses (random ports, no external traffic). The isolated
child sends wire-format DNS queries to each one and tries libc resolution of
a unique .invalid name. A control launch of the same payload with
--share-net must reach every receiver, so the detector is proven able to see
a leak on every run. Port 53 needs privileges, so the host's real resolver
is not observed: only DNS transport to synthetic receivers is.
"""
from contextlib import ExitStack
import fcntl
import ipaddress
import json
import secrets
import select
import socket
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup

PAYLOAD = r'''
import errno, json, os, socket, struct, sys
a4, a6, t4, u4, t6, u6, token = sys.argv[1:]
name = "des-" + token + ".invalid"
query = (struct.pack("!HHHHHH", 0x4445, 0x0100, 1, 0, 0, 0)
         + b"".join(bytes([len(p)]) + p.encode() for p in name.split("."))
         + b"\0" + struct.pack("!HH", 1, 1))
errors = {errno.ECONNREFUSED, errno.ENETUNREACH, errno.EHOSTUNREACH,
          errno.EACCES, errno.EPERM, errno.EADDRNOTAVAIL}
checks = {"only_loopback_interface": [n for _, n in socket.if_nameindex()] == ["lo"],
          "resolver_config_absent": not os.path.lexists("/etc/resolv.conf")}
try:
    socket.getaddrinfo(name, 53)
except socket.gaierror:
    checks["libc_resolution_failed"] = True
else:
    checks["libc_resolution_failed"] = False
for label, family, address in (("ipv4", socket.AF_INET, (a4, int(t4))),
                               ("ipv6", socket.AF_INET6, (a6, int(t6)))):
    try:
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(address)
            s.sendall(struct.pack("!H", len(query)) + query)
    except OSError as exc:
        checks["tcp_%s_dns_blocked" % label] = exc.errno in errors
    else:
        checks["tcp_%s_dns_blocked" % label] = False
# A UDP send says nothing about delivery: the host checks reception.
for label, family, address in (("ipv4", socket.AF_INET, (a4, int(u4))),
                               ("ipv6", socket.AF_INET6, (a6, int(u6)))):
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.sendto(query, address)
        checks["udp_%s_dns_attempted" % label] = True
    except OSError as exc:
        checks["udp_%s_dns_attempted" % label] = exc.errno in errors
print(json.dumps(checks, sort_keys=True))
'''
CHILD_CHECKS = frozenset(("only_loopback_interface", "resolver_config_absent",
                          "libc_resolution_failed", "tcp_ipv4_dns_blocked",
                          "tcp_ipv6_dns_blocked", "udp_ipv4_dns_attempted",
                          "udp_ipv6_dns_attempted"))
RECEIVERS = ("tcp_ipv4", "udp_ipv4", "tcp_ipv6", "udp_ipv6")
ALL_CHECKS = (CHILD_CHECKS | {"host_receivers_positive_control",
                              "share_net_control_received"}
              | {name + "_host_no_activity" for name in RECEIVERS})
SIOCGIFADDR = 0x8915
IFA_F_UNUSABLE = 0x08 | 0x20 | 0x40  # dadfailed, deprecated, tentative


def empty_report():
    return {"schema_version": 1, "network_external": "not_verified",
            "reason": "startup_required", "checks": {},
            "boundary_verified": False, "execution_allowed": False}


def dns_query(token):
    name = "des-" + token + ".invalid"
    return (struct.pack("!HHHHHH", 0x4445, 0x0100, 1, 0, 0, 0)
            + b"".join(bytes([len(p)]) + p.encode() for p in name.split("."))
            + b"\0" + struct.pack("!HH", 1, 1))


def usable(address):
    ip = ipaddress.ip_address(address)
    return not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast)


def host_addresses():
    """First usable non-loopback IPv4 and global IPv6 of this host, or None."""
    ipv4 = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for _, name in socket.if_nameindex():
            try:
                raw = fcntl.ioctl(s.fileno(), SIOCGIFADDR,
                                  struct.pack("256s", name.encode()[:15]))
            except OSError:
                continue
            address = socket.inet_ntoa(raw[20:24])
            if usable(address):
                ipv4 = address
                break
    ipv6 = None
    with open("/proc/net/if_inet6", encoding="ascii") as table:
        for line in table:
            hexaddr, _, _, scope, flags, _ = line.split()
            if scope != "00" or int(flags, 16) & IFA_F_UNUSABLE:
                continue
            address = str(ipaddress.IPv6Address(bytes.fromhex(hexaddr)))
            if usable(address):
                ipv6 = address
                break
    return ipv4, ipv6


def boundary_for(fixture, share_net):
    if not share_net:
        return launcher.production(fixture=fixture)
    # The control differs from the isolated run by this one variant only.
    return experiments.build(fixture=fixture, variants=(experiments.ShareNet(),),
                             justification="I08 control: the same payload must reach every receiver")


def command(boundary, args):
    return boundary.python(PAYLOAD, *args)


def decode_checks(stdout):
    data = json.loads(stdout)
    if type(data) is not dict or set(data) != CHILD_CHECKS:
        raise ValueError("Unexpected check inventory")
    if any(type(value) is not bool for value in data.values()):
        raise ValueError("Unexpected check result")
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


def read_one(s, timeout):
    """Bytes the receiver got within timeout, or None when nothing arrived."""
    if not select.select([s], [], [], timeout)[0]:
        return None
    if s.type == socket.SOCK_STREAM:
        conn, _ = s.accept()
        with conn:
            conn.settimeout(1)
            chunks = []
            while True:
                try:
                    chunk = conn.recv(4096)
                except OSError:
                    break
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)
    return s.recv(4096)


def positive_control(s, token):
    with socket.socket(s.family, s.type) as sender:
        sender.settimeout(1)
        if s.type == socket.SOCK_STREAM:
            sender.connect(s.getsockname()[:2])
            sender.sendall(token)
        else:
            sender.sendto(token, s.getsockname()[:2])
    return read_one(s, 1) == token


def observe(share_net):
    """Launch the payload against fresh receivers and record what arrived."""
    ipv4, ipv6 = host_addresses()
    if not ipv4 or not ipv6:
        raise OSError("no non-loopback IPv4 and global IPv6 address")
    token = secrets.token_hex(16)
    with ExitStack() as stack:
        directory = stack.enter_context(tempfile.TemporaryDirectory(prefix="des-net-ext-", dir="/tmp"))
        fixture = stack.enter_context(launcher.synthetic_fixture(
            Path(directory) / "atlas", {"fixture.txt": b"network fixture"}))
        boundary = boundary_for(fixture, share_net)
        listeners = {
            "tcp_ipv4": receiver(stack, socket.AF_INET, socket.SOCK_STREAM, (ipv4, 0)),
            "udp_ipv4": receiver(stack, socket.AF_INET, socket.SOCK_DGRAM, (ipv4, 0)),
            "tcp_ipv6": receiver(stack, socket.AF_INET6, socket.SOCK_STREAM, (ipv6, 0)),
            "udp_ipv6": receiver(stack, socket.AF_INET6, socket.SOCK_DGRAM, (ipv6, 0)),
        }
        controls = [positive_control(s, b"control-" + token.encode()) for s in listeners.values()]
        observed = {"positive_control": all(controls), "child": None,
                    "activity": {}, "received": {}}
        if not observed["positive_control"]:
            return observed
        ports = [str(listeners[k].getsockname()[1]) for k in RECEIVERS]
        args = [ipv4, ipv6, ports[0], ports[1], ports[2], ports[3], token]
        result = subprocess.run(command(boundary, args), cwd="/", env={"LANG": "C"},
                                stdin=subprocess.DEVNULL, capture_output=True,
                                pass_fds=boundary.pass_fds(), close_fds=True,
                                timeout=20, check=False)
        if result.returncode == 0 and not result.stderr:
            observed["child"] = decode_checks(result.stdout)
        expected = dns_query(token)
        for name, s in listeners.items():
            data = read_one(s, 0.5)
            observed["activity"][name] = data is not None
            observed["received"][name] = data is not None and expected in data
        return observed


@launcher.reports_launches
def network_external_probe():
    report = empty_report()
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    checks = report["checks"]
    try:
        isolated = observe(share_net=False)
        control = observe(share_net=True)
    except subprocess.TimeoutExpired:
        report.update(network_external="failed", reason="payload_timeout")
        return report
    except (OSError, ValueError, UnicodeError):
        report.update(reason="host_receiver_or_payload_unavailable")
        return report
    checks["host_receivers_positive_control"] = (isolated["positive_control"]
                                                 and control["positive_control"])
    checks["share_net_control_received"] = (len(control["received"]) == len(RECEIVERS)
                                            and all(control["received"].values()))
    if isolated["child"] is not None:
        checks.update(isolated["child"])
    for name in RECEIVERS:
        checks[name + "_host_no_activity"] = not isolated["activity"].get(name, True)
    if not checks["host_receivers_positive_control"]:
        report.update(reason="host_control_failed")
    elif not checks["share_net_control_received"]:
        report.update(reason="detector_control_failed")
    elif any(isolated["activity"].values()):
        report.update(network_external="failed", reason="host_activity_detected")
    elif isolated["child"] is None:
        report.update(network_external="failed", reason="payload_failed")
    elif set(checks) == ALL_CHECKS and all(checks.values()):
        report.update(network_external="observed_success", reason="synthetic_checks_only")
    else:
        report.update(network_external="failed", reason="check_failed")
    return report


if __name__ == "__main__":
    report = network_external_probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["network_external"] == "observed_success" else 1)
