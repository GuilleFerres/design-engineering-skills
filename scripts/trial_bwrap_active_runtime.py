"""B01.4b.3-b.4: fixed static runtime checks; no agent execution."""
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile

import trial_bwrap_minimal_runtime as minimal
import trial_bwrap_anchor as anchor
from trial_bwrap_runtime import manifest
import trial_bwrap_launcher as launcher

PATHS = ("/usr", "/lib", "/lib64", "/home", "/usr/bin/python3", "/bin/sh")
EXPECTED = b"ACTIVE_RUNTIME_OK\n"
STAGES = ("close_range", "empty_environment", "fd3_closed",
          *("absent:"+path for path in PATHS), "readonly_runtime",
          "root_inventory", "write_marker")
# Closed inventory of the sandbox root: Bubblewrap 0.9.0 creates only the
# mount point of the single explicit bind (observed locally, 2026-12-09).
ROOT_ENTRIES = (".", "..", "runtime")
FAILURES = {20+i: stage for i, stage in enumerate(STAGES)}
ENV_DETAILS = {41: "unexpected_variable", 42: "unexpected_pwd_value",
               43: "additional_variable", 44: "execve_returned"}
FAILURES.update(dict.fromkeys(ENV_DETAILS, "empty_environment"))


def image():
    # Fixed x86-64 code: close_range, check envp, fcntl, access, open,
    # getdents64, write, exit.
    code = bytearray()
    patches = []
    data = {}
    def emit(hexcode):
        code.extend(bytes.fromhex(hexcode))
    def mov(reg, value):
        emit(reg)
        code.extend(struct.pack("<I", value))
    failures = []
    def branch():
        emit("0f85")
        label = "fail"+str(len(failures))
        failures.append(label)
        patches.append((len(code), label))
        code.extend(bytes(4))
    def pointer(label):
        emit("488d3d")
        patches.append((len(code), label))
        code.extend(bytes(4))
    def expect(value):
        emit("483d")
        code.extend(struct.pack("<i", value))
        branch()
    # Close all nonstandard descriptors before checking anything else.
    mov("b8", 436)
    mov("bf", 3)
    mov("be", 0xffffffff)
    emit("31d20f05")
    expect(0)
    # Bubblewrap 0.9.0 sets PWD after --clearenv. Permit only its exact
    # synthetic PWD=/ at bootstrap, then exec the fixed image with envp
    # pointing to a NULL entry. The second entry must have empty envp.
    # argc=1 and argv[1]=NULL are guaranteed by the fixed command.
    emit("48837c241800")  # cmp qword [rsp+24], 0
    emit("0f84")          # je environment_ready
    patches.append((len(code), "environment_ready"))
    code.extend(bytes(4))
    emit("488b442418")    # mov rax, [rsp+24]
    emit("81385057443d")  # cmp dword [rax], 'PWD='
    branch()
    env_failure = failures[-1]
    patches[-1] = (patches[-1][0], "env41")
    def env_reject(detail):
        emit("0f85")
        patches.append((len(code), "env"+str(detail)))
        code.extend(bytes(4))
    emit("668178042f00")  # cmp word [rax+4], '/\\0'
    env_reject(42)
    emit("48837c242000")  # cmp qword [rsp+32], 0 (no second variable)
    env_reject(43)
    data["self"] = b"/runtime/bin/probe\0"
    mov("b8", 59)        # execve
    pointer("self")
    emit("488d742408")    # lea rsi, [rsp+8] (argv)
    emit("488d542420")    # lea rdx, [rsp+32] (empty envp)
    emit("0f05")
    emit("e9")            # execve returned: fail closed
    patches.append((len(code), "env44"))
    code.extend(bytes(4))
    environment_ready = len(code)
    # Verify a deliberately inherited descriptor (fixed slot 3 not assumed):
    # close_range success is the kernel guarantee; check slot 3 as a sentinel.
    mov("b8", 72)
    mov("bf", 3)
    mov("be", 1)
    emit("0f05")
    expect(-9)
    for i, path in enumerate(PATHS):
        label = "path"+str(i)
        data[label] = path.encode()+b"\0"
        mov("b8", 21)
        pointer(label)
        emit("31f60f05")
        expect(-2)
    # Try creating a new file, avoiding ETXTBSY on the running executable.
    data["write"] = b"/runtime/bin/denied\0"
    mov("b8", 2)
    pointer("write")
    mov("be", 0xc1)
    mov("ba", 0o600)
    emit("0f05")
    expect(-30)
    # Enumerate "/" and accept exactly ".", ".." and one "runtime".
    # Registers: rbx dirfd, r13 bytes read, r14 offset, r15 runtime count.
    def jump(opcode, label):
        emit(opcode)
        patches.append((len(code), label))
        code.extend(bytes(4))
    data["root"] = b"/\0"
    emit("4881ec00100000")  # sub rsp, 4096 (dirent buffer)
    mov("b8", 2)            # open("/", O_RDONLY|O_DIRECTORY)
    pointer("root")
    mov("be", 0x10000)
    emit("0f05")
    emit("4885c0")          # test rax, rax
    emit("0f88")            # js root_inventory failure
    root_failure = "fail"+str(len(failures))
    failures.append(root_failure)
    patches.append((len(code), root_failure))
    code.extend(bytes(4))
    emit("4889c3")          # mov rbx, rax
    def getdents():
        mov("b8", 217)
        emit("4889df4889e6")  # mov rdi, rbx; mov rsi, rsp
        mov("ba", 4096)
        emit("0f054885c0")    # syscall; test rax, rax
    getdents()
    jump("0f8e", root_failure)  # jle: error or empty directory
    emit("4989c5")          # mov r13, rax
    emit("4531f64531ff")    # xor r14d, r14d; xor r15d, r15d
    loop = len(code)
    emit("4e8d2434")        # lea r12, [rsp+r14]
    emit("410fb7442410")    # movzx eax, word [r12+16] (d_reclen)
    emit("85c0")            # test eax, eax
    jump("0f84", root_failure)
    emit("4901c6")          # add r14, rax
    emit("498b4c2413")      # mov rcx, [r12+19] (d_name)
    emit("48ba")            # mov rdx, "runtime\0"
    code.extend(b"runtime\0")
    emit("4839d1")          # cmp rcx, rdx
    jump("0f84", "root_runtime")
    emit("89ca81e2ffff000081fa2e000000")  # dx == ".\0"
    jump("0f84", "root_next")
    emit("89ca81e2ffffff0081fa2e2e0000")  # edx & 0xffffff == "..\0"
    jump("0f84", "root_next")
    jump("e9", root_failure)  # any other name
    root_runtime = len(code)
    emit("49ffc7")          # inc r15
    root_next = len(code)
    emit("4d39ee")          # cmp r14, r13
    jump("0f82", "root_loop")
    jump("0f85", root_failure)  # entry overran the returned bytes
    emit("4983ff01")        # cmp r15, 1
    jump("0f85", root_failure)
    getdents()
    jump("0f85", root_failure)  # more entries than one read returned
    mov("b8", 3)            # close(rbx)
    emit("4889df0f05")
    emit("4881c400100000")  # add rsp, 4096
    mov("b8", 1)
    mov("bf", 1)
    emit("488d35")
    patches.append((len(code), "message"))
    code.extend(bytes(4))
    mov("ba", len(EXPECTED))
    emit("0f05")
    expect(len(EXPECTED))
    mov("b8", 60)
    emit("31ff0f05")
    labels = {"environment_ready": environment_ready, "root_loop": loop,
              "root_runtime": root_runtime, "root_next": root_next}
    if len(failures) != len(STAGES):
        raise ValueError("Unexpected stage inventory")
    for i, label in enumerate(failures):
        labels[label] = len(code)
        mov("b8", 60)
        mov("bf", 20+i)
        emit("0f05")
    for number in ENV_DETAILS:
        labels["env"+str(number)] = len(code)
        mov("b8", 60)
        mov("bf", number)
        emit("0f05")
    data["message"] = EXPECTED
    for label, value in data.items():
        labels[label] = len(code)
        code.extend(value)
    for offset, label in patches:
        struct.pack_into("<i", code, offset, labels[label]-offset-4)
    base, offset = 0x400000, 120
    size = offset+len(code)
    return (struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01"+bytes(9),
                        2,62,1,base+offset,64,0,0,64,56,1,0,0,0)
            +struct.pack("<IIQQQQQQ",1,5,0,base,base,size,size,4096)+code)


def prepare(root):
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    (root/"bin").mkdir(mode=0o700)
    (root/"bin").chmod(0o700)
    fd = os.open(root/"bin/probe", os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as out:
        out.write(image())
        out.flush()
        os.fchmod(out.fileno(),0o500)


def verify(fd):
    if manifest(fd) != (("bin/probe",(hashlib.sha256(image()).hexdigest(),0o500)),):
        raise ValueError("Active runtime manifest mismatch")


@launcher.reports_launches
def probe():
    report = {"schema_version":1,"active_runtime":"not_verified","reason":"unsupported_host",
              "checks":{},"execution_allowed":False,"boundary_verified":False}
    if sys.platform != "linux" or platform.machine() != "x86_64" or os.geteuid()==0:
        return report
    if not os.access(minimal.startup.BWRAP,os.X_OK):
        report["reason"]="backend_unavailable"
        return report
    try:
        with tempfile.TemporaryDirectory(prefix="des-active-runtime-",dir="/tmp") as directory:
            root=Path(directory)/"runtime"
            prepare(root)
            with anchor.anchor(str(root)) as (fd, baseline):
                verify(fd)
                anchor.revalidate(str(root),fd,baseline)
                report["checks"]["manifest_valid"]=True
                launch=minimal.boundary(fd)
                result=subprocess.run(minimal.command(launch),cwd="/",env={"LANG":"C","DES_SYNTHETIC_ENV":"sentinel"},
                                      stdin=subprocess.DEVNULL,capture_output=True,pass_fds=launch.pass_fds(),
                                      close_fds=True,timeout=10,check=False)
                report["checks"]["active_checks_passed"]=result.stdout==EXPECTED and result.returncode==0
                report["checks"]["stderr_empty"]=not result.stderr
                report["returncode"]=result.returncode
                if not report["checks"]["active_checks_passed"]:
                    report["failed_stage"]=FAILURES.get(result.returncode,"unclassified")
                    if result.returncode in ENV_DETAILS:
                        report["environment_detail"]=ENV_DETAILS[result.returncode]
                verify(fd)
                report["checks"]["runtime_unchanged"]=anchor.revalidate(str(root),fd,baseline)
        report.update(active_runtime="observed_success" if all(report["checks"].values()) else "failed",
                      reason="fixed_active_checks_only" if all(report["checks"].values()) else "check_failed")
    except KeyboardInterrupt:
        report.update(active_runtime="failed",reason="interrupted")
    except (OSError,ValueError,subprocess.TimeoutExpired):
        report.update(active_runtime="failed",reason="runtime_error")
    return report


if __name__=="__main__":
    if len(sys.argv)!=1:
        sys.exit("No arguments accepted")
    report=probe()
    print(json.dumps(report,sort_keys=True))
    sys.exit(0 if report["active_runtime"]=="observed_success" else 1)
