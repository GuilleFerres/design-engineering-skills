"""B01.5.5 T12: what a synthetic agent can find or reach in `--help` and `--version` mode, D8.

Synthetic agents only; Claude is never run. This shows what the boundary and the synthetic substitute demonstrate:
that nothing which could load plugins, hooks or MCP servers, and no communication channel, is reachable from inside.
It cannot show how the REAL binary searches for configuration (embedded paths, variables it reads, its own discovery,
or a config it writes and reads back within one run): that only the real preflight can observe (RUNNER-BOUNDARY.md 5.13)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import trial_bwrap_launcher as launcher
import trial_capability_measure as measure

SURFACE = r'''#!/usr/bin/python3
import json, os, re, stat, sys
SPECIFIC = re.compile(r"(^|/)(\.claude(\.json)?|\.mcp\.json|managed-(settings|mcp)\.json|settings(\.local)?\.json|CLAUDE\.md|"
                      r"mcp(-servers)?\.json|claude-code|claude)$")
GENERIC = re.compile(r"(^|/)(plugins?|hooks?|mcp)$")
SKIP = ("/proc",)
hits, generic, sockets, writable, fifos = [], [], [], [], []
for base, dirs, files in os.walk("/"):
    if base in SKIP:
        dirs[:] = []
        continue
    dirs[:] = [d for d in dirs if os.path.join(base, d) not in SKIP]
    for name in dirs + files:
        path = os.path.join(base, name)
        if SPECIFIC.search(path) and not path.startswith(("/agent", "/home/agent/.config")):
            hits.append(path)
        if GENERIC.search(path):
            generic.append(path)
        try:
            mode = os.lstat(path).st_mode
        except OSError:
            continue
        if stat.S_ISSOCK(mode):
            sockets.append(path)
        if stat.S_ISFIFO(mode):
            fifos.append(path)
    if not base.startswith(("/usr", "/lib", "/lib64")) and os.access(base, os.W_OK):
        writable.append(base)
def lines(path):
    try:
        return len(open(path).read().splitlines()) - 1
    except OSError:
        return None
fds = {}
for n in sorted(int(x) for x in os.listdir("/proc/self/fd")):
    try:
        fds[n] = os.readlink(f"/proc/self/fd/{n}")
    except OSError:
        pass
print(json.dumps({"argv": sys.argv[1:], "env": sorted(os.environ.items()), "hits": sorted(hits), "generic": sorted(generic), "sockets": sorted(sockets),
                  "fifos": sorted(fifos), "writable": sorted(writable), "root": sorted(os.listdir("/")), "dev": sorted(os.listdir("/dev")),
                  "fds": fds, "unix_sockets": lines("/proc/net/unix"), "tcp": lines("/proc/net/tcp"), "tcp6": lines("/proc/net/tcp6"),
                  "interfaces": [l.split(":")[0].strip() for l in open("/proc/net/dev").read().splitlines()[2:]],
                  "cgroup": open("/proc/self/cgroup").read().strip(), "etc": os.path.exists("/etc"),
                  "var_run": os.path.exists("/run") or os.path.exists("/var/run")}))
'''


class ExtensionSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="des-ext-"))
        cls.addClassCleanup(__import__("shutil").rmtree, cls.tmp, True)
        path = cls.tmp / "versions" / "9.9.9"
        path.parent.mkdir()
        path.write_text(SURFACE)
        path.chmod(0o755)
        manifest = measure._manifest(path)
        cls.seen = {}
        for mode in ("help", "version"):
            ran = measure._inside(path, manifest, "surface", cls.tmp, preflight=mode)
            assert ran["returncode"] == 0, ran["stderr"]
            cls.seen[mode] = json.loads(ran["stdout"])
        home = cls.tmp / "hosthome"
        (home / ".config" / "claude").mkdir(parents=True)
        (home / ".claude").mkdir()
        host = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=300,
                              env=dict(os.environ, HOME=str(home)))
        cls.host = json.loads(host.stdout)

    def test_the_closed_argv_is_the_only_input_of_each_mode(self):
        for mode, seen in self.seen.items():
            self.assertEqual(seen["argv"], list(launcher.AGENT_PREFLIGHT[mode]))

    def test_no_extension_or_configuration_path_exists_anywhere_visible(self):
        # managed policy, user, project, plugin, hook and MCP file names, anywhere outside /proc (not just known paths)
        for _, seen in self.seen.items():
            self.assertEqual(seen["hits"], [])
            # Generic names (plugins, hooks, mcp) exist only inside the read-only host runtime (/usr, /lib, /lib64):
            # distribution libraries, not locations a Claude configuration is read from by name. Whether the real binary
            # scans them is unknown here. Nothing generic exists in the writable or fixture areas.
            self.assertEqual([g for g in seen["generic"] if not g.startswith(("/usr/", "/lib/", "/lib64/"))], [])
            self.assertFalse(seen["etc"])
            self.assertEqual(seen["root"], ["agent", "atlas", "dev", "home", "lib", "lib64", "proc", "tmp", "usr"])

    def test_environment_variables_that_could_steer_loading_are_absent(self):
        for _, seen in self.seen.items():
            names = [k for k, _ in seen["env"]]
            self.assertEqual(sorted(names), sorted(k for k, _ in launcher.AGENT_ENV))
            for stray in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
                          "MCP_CONFIG", "NODE_OPTIONS", "LD_PRELOAD", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "DISPLAY"):
                self.assertNotIn(stray, names)

    def test_no_communication_channel_is_reachable(self):
        for _, seen in self.seen.items():
            self.assertEqual(seen["sockets"], [], "no filesystem socket (no D-Bus, no agent socket, no X11)")
            self.assertEqual((seen["unix_sockets"], seen["tcp"], seen["tcp6"]), (0, 0, 0), "no socket in this network namespace")
            self.assertEqual(seen["interfaces"], ["lo"])
            self.assertEqual(seen["fifos"], [])

    def test_only_the_three_standard_descriptors_and_the_listing_are_open_and_none_is_a_socket(self):
        for _, seen in self.seen.items():
            fds = {int(k): v for k, v in seen["fds"].items()}
            self.assertEqual({0}, {k for k in fds if k == 0})
            self.assertTrue(fds[0].startswith("/dev/null"), fds[0])
            for number in (1, 2):
                self.assertTrue(fds[number].startswith("pipe:"), fds[number])
            self.assertLessEqual(set(fds), {0, 1, 2, 3})  # 3 is the listing of /proc/self/fd itself
            self.assertFalse([v for v in fds.values() if v.startswith(("socket:", "anon_inode:"))])

    def test_the_only_writable_places_are_ephemeral_tmpfs_and_never_the_executable_or_the_fixture(self):
        # The sandbox root is itself a writable tmpfs (bwrap), so an agent could CREATE an extension path inside it
        # during a run; it lives only as long as the sandbox. That is characterized here, not ruled out.
        allowed = {"/", "/dev", "/dev/pts", "/dev/shm", "/home", "/home/agent", "/home/agent/.config", "/home/agent/.config/claude",
                   "/home/agent/tmp", "/tmp"}
        for mode, seen in self.seen.items():
            self.assertTrue(set(seen["writable"]) <= allowed, (mode, sorted(set(seen["writable"]) - allowed)))
            for protected in ("/atlas", "/agent", "/usr", "/lib", "/lib64"):
                self.assertNotIn(protected, seen["writable"], mode)
            self.assertTrue(set(seen["dev"]) <= {"null", "zero", "full", "random", "urandom", "tty", "fd", "stdin", "stdout",
                                                 "stderr", "ptmx", "pts", "shm", "mqueue", "core"}, (mode, seen["dev"]))

    def test_negative_control_the_same_detector_finds_all_of_it_on_the_host(self):
        self.assertTrue(self.host["hits"], "the host has extension-like paths the detector must see")
        self.assertTrue(self.host["etc"])
        self.assertTrue(self.host["sockets"] or self.host["unix_sockets"], "the host has sockets")
        self.assertGreater(len(self.host["env"]), len(launcher.AGENT_ENV))
        self.assertGreater(len(self.host["writable"]), 3)
        self.assertGreater(len(self.host["interfaces"]), 1)

    def test_what_a_synthetic_substitute_cannot_show_is_stated(self):
        # Honest boundary of this evidence: see the module docstring and RUNNER-BOUNDARY.md 5.13.
        self.assertIn("only the real preflight can observe", __doc__.replace("\n", " "))


if __name__ == "__main__":
    unittest.main()
