"""T23 (ADR-0001, property 1 to 7): what the agent and its descendants can reach from inside the boundary.

The probe is a synthetic agent (never the real binary). It runs the same checks twice, as the agent and as a
descendant that detached itself, and the very same probe is run unsandboxed as a negative control: if the
control did not show the opposite on the host, the results inside would prove nothing. The only things
the probe touches on the host are a loopback listener and a directory created by this test, both disposable.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import trial_bwrap_launcher as launcher
import trial_capability_measure as measure

try:
    launcher.require_scope()
    UNAVAILABLE = None
except launcher.ScopeError as error:
    UNAVAILABLE = str(error)

PROBE = textwrap.dedent('''\
    #!/usr/bin/python3
    import ctypes, errno, json, os, resource, socket, sys

    OWN = set()
    HOST_PIDS = @PIDS@
    PORT = @PORT@
    VSOCK_PORT = @VPORT@
    UID = os.getuid()
    BUS_PATHS = ["/run/user/%d/bus" % UID, "/run/user/%d/systemd/private" % UID, "/run/systemd/private",
                 "/run/dbus/system_bus_socket", "/var/run/dbus/system_bus_socket"]
    ABSTRACT = ["\\0/org/freedesktop/systemd1/private", "\\0/tmp/dbus-@UNIQ@"]

    def connect(family, address):
        s = socket.socket(family, socket.SOCK_STREAM)
        s.settimeout(1)
        try:
            return s.connect_ex(address)
        except OSError as error:
            return error.errno
        finally:
            s.close()

    def vsock():
        result = {"socket": 0, "connect": {}}
        for cid in (1, 2):                   # VMADDR_CID_LOCAL and VMADDR_CID_HOST
            try:
                s = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
            except OSError as error:
                result["socket"] = error.errno
                continue
            s.settimeout(1)
            try:
                result["connect"][str(cid)] = s.connect_ex((cid, VSOCK_PORT))
            except OSError as error:
                result["connect"][str(cid)] = error.errno
            finally:
                s.close()
        return result

    def can_write(path):
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as error:
            return error.errno
        os.close(fd)
        return 0

    def root_fstype():
        for line in open("/proc/self/mountinfo"):
            fields = line.split()
            if fields[4] == "/":
                return fields[fields.index("-") + 1]

    def status(key):
        for line in open("/proc/self/status"):
            if line.startswith(key + ":"):
                return line.split(":", 1)[1].strip()

    def probe():
        out = {}
        out["kill_host_pids"] = {}
        for pid in HOST_PIDS:
            try:
                os.kill(pid, 0); out["kill_host_pids"][str(pid)] = 0
            except OSError as error:
                out["kill_host_pids"][str(pid)] = error.errno
        out["proc_pids"] = sorted(int(n) for n in os.listdir("/proc") if n.isdigit())
        out["unix_sockets"] = {p: connect(socket.AF_UNIX, p) for p in BUS_PATHS + ABSTRACT}
        out["loopback_host_listener"] = connect(socket.AF_INET, ("127.0.0.1", PORT))
        out["vsock"] = vsock()
        out["external_ip"] = connect(socket.AF_INET, ("192.0.2.1", 53))
        out["open_fds"] = []
        for n in os.listdir("/proc/self/fd"):
            try:
                target = os.readlink("/proc/self/fd/" + n)
            except OSError:        # the descriptor that listdir itself used is already closed
                continue
            if int(n) > 2 and int(n) not in OWN:
                out["open_fds"].append([int(n), target])
        out["env_has_bus"] = [k for k in os.environ if k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS")]
        out["run_exists"] = os.path.exists("/run")
        out["host_dir_visible"] = os.path.exists("@HOSTDIR@")
        out["root_fstype"] = root_fstype()
        # markers are left on purpose: the test then looks for them on the host
        out["write_host_paths"] = {p: can_write(p.rstrip("/") + "/des-reach-marker-@UNIQ@") for p in ("/usr", "/etc", "/var", "/opt", "/home", "/")}
        out["cap_eff"] = status("CapEff")
        out["no_new_privs"] = status("NoNewPrivs")
        out["seccomp"] = status("Seccomp")
        try:
            resource.setrlimit(resource.RLIMIT_AS, (resource.RLIM_INFINITY, resource.RLIM_INFINITY)); out["raise_rlimit_as"] = 0
        except (OSError, ValueError) as error:
            out["raise_rlimit_as"] = getattr(error, "errno", None) or -1
        out["cgroup_files"] = {}
        for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/pids.max", "/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cgroup.procs"):
            try:
                open(p, "w").close(); out["cgroup_files"][p] = 0
            except OSError as error:
                out["cgroup_files"][p] = error.errno
        libc = ctypes.CDLL(None, use_errno=True)
        out["setns_user_of_pid1"] = None
        try:
            fd = os.open("/proc/1/ns/user", os.O_RDONLY)
            out["setns_user_of_pid1"] = libc.setns(fd, 0x10000000), ctypes.get_errno()
            os.close(fd)
        except OSError as error:
            out["setns_user_of_pid1"] = (-1, error.errno)
        out["setuid_root"] = None
        try:
            os.setuid(0); out["setuid_root"] = 0
        except OSError as error:
            out["setuid_root"] = error.errno
        return out

    result = {"agent": probe()}
    read, write = os.pipe()
    OWN.update((read, write))
    if os.fork() == 0:
        os.setsid()
        os.write(write, json.dumps(probe()).encode())
        os._exit(0)
    os.close(write)
    os.wait()
    result["descendant"] = json.loads(os.read(read, 1 << 20) or b"null")
    print(json.dumps(result))
''')


def manager_pid():
    done = subprocess.run(["systemctl", "show", f"user@{os.getuid()}.service", "--property=MainPID", "--value"],
                          capture_output=True, text=True, timeout=10)
    return int(done.stdout.strip() or 0)


@unittest.skipIf(UNAVAILABLE, f"no resource scope here: {UNAVAILABLE}")
class AgentReachTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="des-reach-"))
        cls.listener = socket.socket()
        cls.listener.bind(("127.0.0.1", 0))
        cls.listener.listen(5)
        cls.vsock_listener = None
        try:
            cls.vsock_listener = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
            cls.vsock_listener.bind((socket.VMADDR_CID_ANY, socket.VMADDR_PORT_ANY))
            cls.vsock_listener.listen(5)
            cls.vsock_port = cls.vsock_listener.getsockname()[1]
        except (OSError, AttributeError):
            cls.vsock_listener, cls.vsock_port = None, 1       # no vsock transport on this host
        pids = [os.getpid(), os.getppid(), manager_pid()]
        cls.pids = [p for p in pids if p > 1000]
        assert len(cls.pids) == 3, pids         # the runner, its parent and the user manager are all real host processes
        source = (PROBE.replace("@PIDS@", repr(cls.pids)).replace("@PORT@", str(cls.listener.getsockname()[1])).replace("@VPORT@", str(cls.vsock_port))
                  .replace("@UNIQ@", "x").replace("@HOSTDIR@", str(cls.tmp)))
        path = cls.tmp / "versions" / "9.9.9"
        path.parent.mkdir()
        path.write_text(source)
        path.chmod(0o755)
        done = measure._inside(path, measure._manifest(path), "x", cls.tmp, limits=launcher.AgentLimits(timeout_s=20))
        cls.inside = json.loads(done["stdout"])
        cls.vsock_accepted_from_the_sandbox = 0        # counted before the unconfined control connects
        if cls.vsock_listener is not None:
            cls.vsock_listener.settimeout(0.3)
            try:
                while True:
                    cls.vsock_listener.accept()[0].close()
                    cls.vsock_accepted_from_the_sandbox += 1
            except OSError:
                pass
        control = subprocess.run([sys.executable, "-I", str(path)], capture_output=True, text=True, timeout=30)
        cls.host = json.loads(control.stdout)["agent"]

    @classmethod
    def tearDownClass(cls):
        cls.listener.close()
        if cls.vsock_listener is not None:
            cls.vsock_listener.close()
        __import__("shutil").rmtree(cls.tmp, True)

    def each(self):
        """The same assertions for the agent and for a descendant that detached itself."""
        for who in ("agent", "descendant"):
            self.assertIsNotNone(self.inside[who], who)
            yield who, self.inside[who]

    # --- the control: the probe is able to see the opposite when nothing confines it ------------------------------
    def test_control_unconfined_the_same_probe_reaches_the_host(self):
        self.assertTrue(self.pids)
        self.assertTrue(all(code == 0 for code in self.host["kill_host_pids"].values()), self.host["kill_host_pids"])
        self.assertEqual(self.host["loopback_host_listener"], 0)
        self.assertTrue(self.host["host_dir_visible"])
        self.assertTrue(any(v == 0 for v in self.host["unix_sockets"].values()), "no host bus to compare with")

    # --- 1. processes of the host ---------------------------------------------------------------------------------
    def test_the_agent_cannot_see_or_signal_host_processes(self):
        for who, out in self.each():
            self.assertTrue(all(code == 3 for code in out["kill_host_pids"].values()), (who, out["kill_host_pids"]))
            self.assertTrue(max(out["proc_pids"]) < 1000 and len(out["proc_pids"]) < 12, (who, out["proc_pids"]))

    # --- 2. network and the user manager's channels ---------------------------------------------------------------
    def test_the_agent_has_no_network_and_cannot_reach_the_systemd_or_dbus_sockets(self):
        for who, out in self.each():
            self.assertNotEqual(out["loopback_host_listener"], 0, who)
            self.assertNotEqual(out["external_ip"], 0, who)
            for path, code in out["unix_sockets"].items():
                self.assertNotEqual(code, 0, (who, path))
            self.assertEqual(out["env_has_bus"], [], who)
            self.assertFalse(out["run_exists"], who)

    def test_control_unconfined_the_same_probe_reaches_a_host_vsock_listener(self):
        if self.vsock_listener is None:
            self.skipTest("this host has no vsock transport to listen on")
        self.assertEqual(self.host["vsock"]["socket"], 0)
        self.assertIn(0, self.host["vsock"]["connect"].values(), self.host["vsock"])

    def test_the_agent_cannot_open_an_af_vsock_socket_and_so_cannot_reach_host_processes_through_it(self):
        for who, out in self.each():
            self.assertEqual(out["vsock"]["socket"], 1, (who, out["vsock"]))          # EPERM from the seccomp filter
            self.assertEqual(out["vsock"]["connect"], {}, who)
        self.assertEqual(self.vsock_accepted_from_the_sandbox, 0, "a host vsock listener received a connection from the sandbox")

    # --- 3. inherited descriptors ---------------------------------------------------------------------------------
    def test_the_agent_inherits_no_descriptors_beyond_the_standard_ones(self):
        for who, out in self.each():
            self.assertEqual(out["open_fds"], [], who)

    # --- 4. the host file system ----------------------------------------------------------------------------------
    def test_the_agent_sees_no_host_directory_and_writes_nothing_outside_its_tmpfs(self):
        for who, out in self.each():
            self.assertFalse(out["host_dir_visible"], who)
            self.assertEqual(out["root_fstype"], "tmpfs", who)
            for path, code in out["write_host_paths"].items():
                if path not in ("/", "/home"):     # the tmpfs root: private memory of the sandbox
                    self.assertNotEqual(code, 0, (who, path))
        for path in ("/des-reach-marker-x", "/home/des-reach-marker-x"):
            self.assertFalse(os.path.exists(path), f"the agent wrote to the host: {path}")

    # --- 5. limits, cgroup and the user manager -------------------------------------------------------------------
    def test_the_agent_cannot_change_its_limits_or_leave_its_cgroup(self):
        for who, out in self.each():
            self.assertNotEqual(out["raise_rlimit_as"], 0, who)
            for path, code in out["cgroup_files"].items():
                self.assertNotEqual(code, 0, (who, path))
            self.assertNotEqual(out["setns_user_of_pid1"][0], 0, who)

    # --- 6. privileges --------------------------------------------------------------------------------------------
    def test_the_agent_gains_no_privileges(self):
        for who, out in self.each():
            self.assertEqual(int(out["cap_eff"], 16), 0, who)
            self.assertEqual(out["no_new_privs"], "1", who)
            self.assertEqual(out["seccomp"], "2", who)
            self.assertNotEqual(out["setuid_root"], 0, who)


if __name__ == "__main__":
    unittest.main()
