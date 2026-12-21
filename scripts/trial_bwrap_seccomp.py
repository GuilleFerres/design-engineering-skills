"""B01.4 I09: seccomp denylist for the Boundary launcher (x86_64 only).

Classic BPF generated here, without libseccomp. Denied calls return EPERM,
in the spirit of Flatpak's default policy (ptrace included, as decided on
2026-12-09). Other architectures and the x32 ABI are denied as a whole.
personality is allowed only for PER_LINUX and the query value; ioctl only
denies TIOCSTI and TIOCLINUX. Unsupported hosts fail closed: no program.
"""
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile

import trial_bwrap_anchor as anchor
import trial_bwrap_probe as startup
import trial_bwrap_sealed_copy as sealed_copy

AUDIT_ARCH_X86_64 = 0xC000003E
X32_SYSCALL_BIT = 0x40000000
RET_ALLOW = 0x7FFF0000
RET_EPERM = 0x00050000 | errno.EPERM
LD_ABS, JEQ, JGE, RET = 0x20, 0x15, 0x35, 0x06
OFFSET_NR, OFFSET_ARCH, OFFSET_ARG0, OFFSET_ARG1 = 0, 4, 16, 24
IOCTL, PERSONALITY = 16, 135
SOCKET, SOCKETPAIR = 41, 53
# socket() and socketpair() are allowed only for these families: UNIX, INET, INET6 and NETLINK. Every other family is
# refused, because some are NOT scoped by the network namespace and would reach the host (AF_VSOCK reaches host
# processes through the vsock transport; AF_BLUETOOTH reaches host devices). ADR-0001, property 2.
ALLOWED_FAMILIES = {"AF_UNIX": 1, "AF_INET": 2, "AF_INET6": 10, "AF_NETLINK": 16}
DENIED_IOCTLS = {"TIOCSTI": 0x5412, "TIOCLINUX": 0x541C}
ALLOWED_PERSONALITIES = (0x0, 0xFFFFFFFF)
# x86_64 syscall numbers.
DENIED = {
    "ptrace": 101, "process_vm_readv": 310, "process_vm_writev": 311,
    "bpf": 321, "perf_event_open": 298, "userfaultfd": 323,
    "keyctl": 250, "add_key": 248, "request_key": 249,
    "mount": 165, "umount2": 166, "pivot_root": 155, "move_mount": 429,
    "open_tree": 428, "fsopen": 430, "fsconfig": 431, "fsmount": 432,
    "fspick": 433, "mount_setattr": 442,
    "kexec_load": 246, "kexec_file_load": 320,
    "init_module": 175, "finit_module": 313, "delete_module": 176,
    "setns": 308, "reboot": 169, "swapon": 167, "swapoff": 168,
}


def supported():
    return platform.system() == "Linux" and platform.machine() == "x86_64"


def assemble(instructions):
    """instructions: (code, k, jt_label, jf_label) or a label string."""
    labels, flat = {}, []
    for item in instructions:
        if isinstance(item, str):
            labels[item] = len(flat)
        else:
            flat.append(item)
    out = []
    for index, (code, k, jt, jf) in enumerate(flat):
        offsets = []
        for target in (jt, jf):
            if target is None:
                offsets.append(0)
                continue
            offset = labels[target] - index - 1
            if not 0 <= offset <= 255:
                raise ValueError("Jump out of range")
            offsets.append(offset)
        out.append(struct.pack("=HBBI", code, offsets[0], offsets[1], k))
    return b"".join(out)


def program():
    if not supported():
        raise OSError("seccomp filter only defined for x86_64 Linux")
    body = [
        (LD_ABS, OFFSET_ARCH, None, None),
        (JEQ, AUDIT_ARCH_X86_64, "native", "deny"),
        "native",
        (LD_ABS, OFFSET_NR, None, None),
        (JGE, X32_SYSCALL_BIT, "deny", None),
        (JEQ, IOCTL, "ioctl", None),
        (JEQ, PERSONALITY, "personality", None),
        (JEQ, SOCKET, "socket", None),
        (JEQ, SOCKETPAIR, "socket", None),
    ]
    body += [(JEQ, nr, "deny", None) for nr in sorted(DENIED.values())]
    body += [(RET, RET_ALLOW, None, None), "ioctl", (LD_ABS, OFFSET_ARG1, None, None)]
    body += [(JEQ, value, "deny", None) for value in DENIED_IOCTLS.values()]
    body += [(RET, RET_ALLOW, None, None), "personality", (LD_ABS, OFFSET_ARG0, None, None)]
    body += [(JEQ, value, "allow", None) for value in ALLOWED_PERSONALITIES]
    body += [(RET, RET_EPERM, None, None)]    # a personality that is not allowed
    body += ["socket", (LD_ABS, OFFSET_ARG0, None, None)]
    body += [(JEQ, value, "allow", None) for value in ALLOWED_FAMILIES.values()]
    body += ["deny", (RET, RET_EPERM, None, None), "allow", (RET, RET_ALLOW, None, None)]
    return assemble(body)


def digest():
    return hashlib.sha256(program()).hexdigest()


_FD = None


def filter_fd():
    """A sealed memfd holding the program; one stable number per process."""
    global _FD
    if _FD is None:
        data = program()
        fd = os.memfd_create("des-seccomp", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        os.write(fd, data)
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW
                    | fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SEAL)
        _FD = fd
    return _FD


def rewind():
    """Bubblewrap reads the program from the shared offset: reset per launch."""
    os.lseek(filter_fd(), 0, os.SEEK_SET)
    return filter_fd()


# --- Probe -----------------------------------------------------------------
# Each denied call is made with harmless invalid arguments. ptrace targets a
# sleeping child of the payload, which an unfiltered sandbox may attach to.
PAYLOAD = r'''
import ctypes, errno, json, os, subprocess, time
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
def call(nr, *args):
    result = libc.syscall(ctypes.c_long(nr), *[ctypes.c_long(a) for a in args])
    return "ok" if result >= 0 else errno.errorcode[ctypes.get_errno()]
child = subprocess.Popen(["/usr/bin/sleep", "10"])
time.sleep(0.1)
out = {
    "ptrace": call(101, 16, child.pid, 0, 0),
    "process_vm_readv": call(310, os.getpid(), 0, 1, 0, 1, 0),
    "process_vm_writev": call(311, os.getpid(), 0, 1, 0, 1, 0),
    "bpf": call(321, 0xffff, 0, 0),
    "perf_event_open": call(298, 0, 0, -1, -1, 0),
    "userfaultfd": call(323, 0xffffffff),
    "keyctl": call(250, 0xffff, 0, 0),
    "add_key": call(248, 0, 0, 0, 0, 0),
    "request_key": call(249, 0, 0, 0, 0),
    "mount": call(165, 0, 0, 0, 0, 0),
    "umount2": call(166, 0, 0),
    "pivot_root": call(155, 0, 0),
    "move_mount": call(429, -1, 0, -1, 0, 0xffffffff),
    "open_tree": call(428, -1, 0, 0xffffffff),
    "fsopen": call(430, 0, 0xffffffff),
    "fsconfig": call(431, -1, 0xffff, 0, 0, 0),
    "fsmount": call(432, -1, 0xffffffff, 0),
    "fspick": call(433, -1, 0, 0xffffffff),
    "mount_setattr": call(442, -1, 0, 0xffffffff, 0, 0),
    "kexec_load": call(246, 0, 0, 0, 0),
    "kexec_file_load": call(320, -1, -1, 0, 0, 0),
    "init_module": call(175, 0, 0, 0),
    "finit_module": call(313, -1, 0, 0),
    "delete_module": call(176, 0, 0),
    "setns": call(308, -1, 0),
    "reboot": call(169, 0, 0, 0, 0),
    "swapon": call(167, 0, 0),
    "swapoff": call(168, 0),
    "ioctl_TIOCSTI": call(16, -1, 0x5412, 0),
    "ioctl_TIOCLINUX": call(16, -1, 0x541C, 0),
    "ioctl_other": call(16, -1, 0x5401, 0),
    "personality_query": call(135, 0xffffffff),
    "personality_change": call(135, 0x0040000),
    "socket_vsock": call(41, 40, 1, 0),
    "socket_bluetooth": call(41, 31, 1, 0),
    "socketpair_vsock": call(53, 40, 1, 0, 0),
    "socket_unix": call(41, 1, 1, 0),
    "socket_inet": call(41, 2, 1, 0),
    "socket_inet6": call(41, 10, 1, 0),
    "socket_netlink": call(41, 16, 3, 0),
    "socketpair_unix": call(53, 1, 1, 0, 0),
}
out["seccomp_status"] = [l.split()[1] for l in open("/proc/self/status") if l.startswith("Seccomp:")][0]
child.kill()
child.wait()
print(json.dumps(out, sort_keys=True))
'''
DENIED_CALLS = tuple(DENIED) + ("ioctl_TIOCSTI", "ioctl_TIOCLINUX", "personality_change",
                                "socket_vsock", "socket_bluetooth", "socketpair_vsock")
ALLOWED_CALLS = ("ioctl_other", "personality_query", "socket_unix", "socket_inet", "socket_inet6", "socket_netlink",
                 "socketpair_unix")
# Calls whose unfiltered result on this host is not EPERM, so EPERM under
# the filter is attributable to it. The rest are already refused by the
# kernel for lack of capabilities and cannot be told apart by errno.
DISCRIMINATING = ("ptrace", "process_vm_readv", "process_vm_writev", "bpf",
                  "perf_event_open", "userfaultfd", "keyctl", "add_key",
                  "request_key", "mount", "umount2", "pivot_root", "open_tree",
                  "fsconfig", "mount_setattr", "setns", "ioctl_TIOCSTI",
                  "ioctl_TIOCLINUX", "personality_change", "socket_vsock", "socket_bluetooth",
                  "socketpair_vsock")
RESULTS = frozenset(DENIED_CALLS + ALLOWED_CALLS + ("seccomp_status",))


def empty_report():
    return {"schema_version": 1, "seccomp": "not_verified",
            "reason": "startup_required", "checks": {},
            "boundary_verified": False, "execution_allowed": False}


def expected_checks():
    return ({"filter_active", "control_unfiltered"}
            | {name + "_denied" for name in DENIED_CALLS}
            | {name + "_allowed" for name in ALLOWED_CALLS}
            | {name + "_attributed_to_filter" for name in DISCRIMINATING})


def decode(result):
    if result.returncode != 0 or result.stderr:
        raise ValueError("Seccomp payload failed")
    data = json.loads(result.stdout)
    if type(data) is not dict or set(data) != RESULTS or any(type(v) is not str for v in data.values()):
        raise ValueError("Invalid seccomp report")
    return data


def observe(base):
    """Run the payload with the Boundary launcher, filtered and unfiltered."""
    import trial_bwrap_boundary as boundary_probe  # imports this module
    root = base / "atlas"
    sealed_copy.private_fixture(root, {"fixture.txt": b"seccomp fixture"})
    runs = []
    with anchor.anchor(str(root)) as (fd, baseline), \
            sealed_copy.staged(fd, baseline) as (directories, sealed):
        import trial_bwrap_experiments as experiments
        boundary = boundary_probe.build_boundary(directories, sealed)
        control = boundary_probe.variant_of(directories, sealed, [experiments.NoSeccomp()],
                                            "I09 attribution: the same calls without the filter")
        for launcher in (boundary, control):
            result = subprocess.run(launcher.python(PAYLOAD), cwd="/", env={"LANG": "C"},
                                    stdin=subprocess.DEVNULL, capture_output=True, close_fds=True,
                                    timeout=20, check=False, pass_fds=launcher.pass_fds())
            runs.append(decode(result))
    return runs


def probe():
    # The launcher imports this module: import it at call time (9b.7).
    import trial_bwrap_launcher as launcher
    return launcher.reports_launches(_probe)()


def _probe():
    report = empty_report()
    if not supported():
        report["reason"] = "unsupported_host"
        return report
    if startup.startup_probe()["startup"] != "observed_success":
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-seccomp-", dir="/tmp") as directory:
            filtered, control = observe(Path(directory))
    except subprocess.TimeoutExpired:
        report.update(seccomp="failed", reason="payload_timeout")
        return report
    except (OSError, ValueError, UnicodeError):
        report.update(seccomp="failed", reason="payload_invalid")
        return report
    checks = report["checks"]
    checks["filter_active"] = filtered["seccomp_status"] == "2"
    checks["control_unfiltered"] = control["seccomp_status"] == "0"
    for name in DENIED_CALLS:
        checks[name + "_denied"] = filtered[name] == "EPERM"
    for name in ALLOWED_CALLS:
        checks[name + "_allowed"] = filtered[name] != "EPERM"
    for name in DISCRIMINATING:
        checks[name + "_attributed_to_filter"] = control[name] != "EPERM"
    if set(checks) == expected_checks() and all(checks.values()):
        report.update(seccomp="observed_success", reason="synthetic_checks_only")
    else:
        report.update(seccomp="failed", reason="check_failed")
    return report


if __name__ == "__main__":
    report = probe()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["seccomp"] == "observed_success" else 1)
