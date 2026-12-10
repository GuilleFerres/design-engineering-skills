"""B01.4c.1: observe abrupt death of a disposable synthetic supervisor."""
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import trial_bwrap_launcher as launcher
import trial_bwrap_lifecycle as life
import trial_bwrap_probe as startup

WAIT = 3.0
EXPECTED = frozenset(("tree_ready", "supervisor_sigkill", "launcher_exited",
                      "namespace_init_exited", "workload_exited", "child_exited",
                      "grandchild_exited",
                      "no_emergency_signal"))


def status(pid):
    return dict(line.split(":", 1) for line in
                Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)


def children(pid):
    return [int(x) for x in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]


def pin(pid, parent, namespace=False):
    fd = os.pidfd_open(pid)
    try:
        s = status(pid)
        ns = [int(x) for x in s["NSpid"].split()]
        info = dict(line.split(":",1) for line in
                    Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines() if ":" in line)
        if (int(s["PPid"]) != parent or int(info["Pid"]) != pid
                or life.pidfd_exited(fd) or (namespace and len(ns)<2)):
            raise ValueError("Unverified process identity")
        return fd
    except BaseException:
        os.close(fd)
        raise


def worker_launch(fixture, info_fd):
    """Production launch of the fixed timeout workload (single launcher, 9b)."""
    host_ns = os.readlink("/proc/self/ns/pid")
    build = life.production_launch(fixture, lambda b: life.probe_command(b, "timeout", host_ns))
    return build(info_fd)


def worker(root):
    # Fixed workload; parent observer will kill this worker only after readiness.
    # The sealed fixture lives under the observer's directory: this worker dies
    # by SIGKILL, so the observer removes it.
    with launcher.synthetic_fixture(Path(root) / "atlas", life.FIXTURE_FILES) as fixture:
        run_worker(fixture)


def run_worker(fixture):
    r,w = os.pipe()
    try:
        with launcher.recording() as launches:
            launch = worker_launch(fixture, w)
        proc = subprocess.Popen(launch.argv,
                                cwd="/", env={"LANG":"C"}, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                pass_fds=launch.pass_fds, close_fds=True, bufsize=0)
    finally:
        os.close(w)
    fd = None
    try:
        fd = life.identify_pid1(proc,r,time.monotonic()+WAIT)
        proc.stdin.write(b"G")
        proc.stdin.close()
        data = bytearray()
        deadline = time.monotonic()+WAIT
        while b"TREE_READY\n" not in data:
            remaining = deadline-time.monotonic()
            if remaining<=0 or not select.select([proc.stdout],[],[],remaining)[0]:
                raise TimeoutError("Tree readiness timeout")
            chunk = os.read(proc.stdout.fileno(),1024)
            if not chunk or len(data)+len(chunk)>4096:
                raise ValueError("Invalid tree readiness")
            data.extend(chunk)
        if not {b"WORKLOAD_READY",b"CHILD_READY",b"GRANDCHILD_READY",b"TREE_READY"} <= set(bytes(data).splitlines()):
            raise ValueError("Missing tree markers")
        print(json.dumps({"launcher":proc.pid,"launches":launches}),flush=True)
        # Bounded lifetime even if observer fails.
        time.sleep(15)
    finally:
        if fd is not None:
            if not life.pidfd_exited(fd):
                life.cancel_pid1(fd)
            os.close(fd)
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=WAIT)
        os.close(r)
        proc.stdout.close()


def adopt_launches(obj):
    """Merge the launch record the worker printed with its readiness (9b.7)."""
    try:
        launcher.adopt(obj["launches"])
    except (ValueError, KeyError, TypeError):
        launcher.unavailable("worker_record_invalid")


def launcher_record_missing():
    launcher.unavailable("worker_record_missing")


def observe():
    root = tempfile.mkdtemp(prefix="des-abrupt-", dir="/tmp")
    try:
        return observe_in(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def observe_in(root):
    checks = dict.fromkeys(EXPECTED,False)
    proc = subprocess.Popen([sys.executable,"-E","-s",str(Path(__file__).resolve()),"--worker",root],
                            env={"LANG":"C"},stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,close_fds=True)
    fds = {}
    adopted = False
    try:
        if not select.select([proc.stdout],[],[],2*WAIT+1)[0]:
            raise TimeoutError("Worker readiness timeout")
        line = proc.stdout.readline(1024)
        obj = json.loads(line)
        adopt_launches(obj)
        adopted = True
        launcher = obj["launcher"]
        if type(launcher) is not int or launcher not in children(proc.pid):
            raise ValueError("Invalid launcher")
        fds["launcher"] = pin(launcher,proc.pid)
        init, = children(launcher)
        fds["namespace_init"] = pin(init,launcher,True)
        if status(init)["NSpid"].split()[-1]!="1":
            raise ValueError("Not namespace init")
        # Production launch (no --as-pid-1): Bubblewrap's init is PID 1 and
        # the fixed workload is its child, so the tree has one more level.
        workload, = children(init)
        fds["workload"] = pin(workload,init,True)
        child, = children(workload)
        fds["child"] = pin(child,workload,True)
        grandchild, = children(child)
        fds["grandchild"] = pin(grandchild,child,True)
        if len({os.readlink(f"/proc/{p}/ns/pid") for p in (init,workload,child,grandchild)})!=1:
            raise ValueError("Namespace mismatch")
        if any(life.pidfd_exited(fd) for fd in fds.values()):
            raise ValueError("Tree not alive")
        checks["tree_ready"]=True
        proc.kill()
        checks["supervisor_sigkill"]=proc.wait(timeout=WAIT)==-signal.SIGKILL
        deadline=time.monotonic()+WAIT
        while time.monotonic()<deadline and not all(life.pidfd_exited(fd) for fd in fds.values()):
            time.sleep(0.02)
        for name,fd in fds.items():
            checks[name+"_exited"]=life.pidfd_exited(fd)
        checks["no_emergency_signal"]=all(checks[n+"_exited"] for n in fds)
    finally:
        if not adopted:
            # The worker may have launched before failing: never report [].
            launcher_record_missing()
        # Cleanup never converts a failed observation into success.
        for name in ("namespace_init","grandchild","child","workload","launcher"):
            fd=fds.get(name)
            if fd is not None:
                try:
                    if not life.pidfd_exited(fd):
                        signal.pidfd_send_signal(fd,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                finally:
                    os.close(fd)
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=WAIT)
        proc.stdout.close()
    return checks


@launcher.reports_launches
def probe():
    report={"schema_version":1,"abrupt_death":"not_verified","reason":"startup_required",
            "checks":{},"execution_allowed":False,"boundary_verified":False}
    if startup.startup_probe()["startup"]!="observed_success":
        return report
    try:
        report["checks"]=observe()
        good=set(report["checks"])==EXPECTED and all(v is True for v in report["checks"].values())
        report.update(abrupt_death="observed_success" if good else "failed",
                      reason="synthetic_checks_only" if good else "check_failed")
    except KeyboardInterrupt:
        report.update(abrupt_death="failed",reason="interrupted")
    except (OSError,ValueError,KeyError,subprocess.TimeoutExpired):
        report.update(abrupt_death="failed",reason="observation_error")
    return report


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--worker":
        worker(sys.argv[2])
    elif len(sys.argv)==1:
        result=probe()
        print(json.dumps(result,sort_keys=True))
        sys.exit(0 if result["abrupt_death"]=="observed_success" else 1)
    else:
        sys.exit("Unknown argument")
