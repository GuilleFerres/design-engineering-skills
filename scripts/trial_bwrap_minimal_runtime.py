"""B01.4b.2: fixed x86-64 ELF smoke test with no dynamic runtime."""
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
import trial_bwrap_experiments as experiments
import trial_bwrap_launcher as launcher
import trial_bwrap_probe as startup
from trial_bwrap_runtime import manifest

EXPECTED_OUTPUT = b"MINIMAL_RUNTIME_OK\n"
# Linux x86-64: write(1, message, length); exit(0).
# No interpreter, external libraries, shell, or compiler.
def image():
    message = EXPECTED_OUTPUT
    code = (b"\xb8\x01\x00\x00\x00"      # mov eax, 1
            b"\xbf\x01\x00\x00\x00"      # mov edi, 1
            b"\x48\x8d\x35\x10\x00\x00\x00"  # lea rsi, [rip+16]
            + b"\xba" + struct.pack("<I", len(message))
            + b"\x0f\x05\xb8\x3c\x00\x00\x00\x31\xff\x0f\x05")
    base = 0x400000
    offset = 64 + 56
    size = offset + len(code) + len(message)
    ehdr = struct.pack("<16sHHIQQQIHHHHHH",
                       b"\x7fELF\x02\x01\x01" + bytes(9),
                       2, 62, 1, base+offset, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, base, base, size, size, 4096)
    return ehdr + phdr + code + message


def prepare(root):
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    (root/"bin").mkdir(mode=0o700)
    (root/"bin").chmod(0o700)
    fd = os.open(root/"bin/probe", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(image())
        stream.flush()
        os.fchmod(stream.fileno(), 0o500)


def verify(fd):
    expected = (("bin/probe", (hashlib.sha256(image()).hexdigest(), 0o500)),)
    if manifest(fd) != expected:
        raise ValueError("Executable runtime integrity mismatch")


BINARY = "/runtime/bin/probe"
JUSTIFICATION = ("B01.4b.2-b.4: the static runtime must run without /usr, /lib, /proc "
                 "or /dev; the production base would mount them and hide their absence")


def boundary(fd):
    """Minimal root profile (LAUNCHER.md group 5): only /runtime, plus seccomp."""
    return experiments.build(fixture=None, variants=(experiments.MinimalRoot(fd),),
                             justification=JUSTIFICATION)


def command(boundary):
    return boundary.runtime(BINARY)


@launcher.reports_launches
def probe():
    report = {"schema_version": 1, "minimal_runtime": "not_verified",
              "reason": "unsupported_host", "checks": {},
              "boundary_verified": False, "execution_allowed": False}
    if sys.platform != "linux" or platform.machine() != "x86_64" or os.geteuid() == 0:
        return report
    if not Path(startup.BWRAP).is_file() or not os.access(startup.BWRAP, os.X_OK):
        report["reason"] = "backend_unavailable"
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-minimal-runtime-", dir="/tmp") as directory:
            root = Path(directory)/"runtime"
            prepare(root)
            with anchor.anchor(str(root)) as (fd, baseline):
                verify(fd)
                anchor.revalidate(str(root), fd, baseline)
                report["checks"]["manifest_valid"] = True
                launch = boundary(fd)
                result = subprocess.run(command(launch), cwd="/", env={"LANG":"C"},
                                        stdin=subprocess.DEVNULL, capture_output=True,
                                        pass_fds=launch.pass_fds(), close_fds=True, timeout=10, check=False)
                report["checks"]["fixed_output"] = result.stdout == EXPECTED_OUTPUT
                report["checks"]["exit_success"] = result.returncode == 0
                report["checks"]["stderr_empty"] = not result.stderr
                verify(fd)
                report["checks"]["runtime_unchanged"] = anchor.revalidate(str(root), fd, baseline)
        if all(report["checks"].values()):
            report.update(minimal_runtime="observed_success", reason="fixed_static_smoke_only")
        else:
            report.update(minimal_runtime="failed", reason="check_failed")
    except KeyboardInterrupt:
        report.update(minimal_runtime="failed", reason="interrupted")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        report.update(minimal_runtime="failed", reason="runtime_error")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    result = probe()
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["minimal_runtime"] == "observed_success" else 1)
