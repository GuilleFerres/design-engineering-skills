#!/usr/bin/env python3
"""B01.5.5 stage A: measure the preflight capabilities with a SYNTHETIC agent through the
production boundary (RUNNER-BOUNDARY.md 5.4). Never starts the real Claude binary and never
writes the capability registry: it produces a report and a *proposal* for a human to review.

Each capability has a detector run inside the boundary and a negative control: the same
detector run where the protection is absent, which must observe the opposite."""
import fcntl
import hashlib
import json
import mmap
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import skills
import trial_bwrap_agent_delivery as delivery
import trial_bwrap_launcher as launcher
import trial_bwrap_probe
import trial_capabilities as cap
import trial_evidence
import trial_storage

VERSION = "9.9.9"  # synthetic substitute; the report marks it so
SENTINEL = "DES_SENTINEL_SECRET"
BIG = 5 * 1024**3 // 2  # 2.5 GiB, above the 2 GiB address-space limit
# The synthetic agent: the mode comes from a fixture file because the real argv is closed.
AGENT = r'''#!/usr/bin/python3
import json, mmap, os, socket, sys, time
mode = open(os.environ.get("DES_MODE_FILE", "/atlas/MODE")).read().split()
if "--version" in sys.argv:
    print("%s"); sys.exit(0)
if mode[0] == "hang":
    time.sleep(600)
if mode[0] == "flood":
    sys.stdout.write("x" * 400000); sys.exit(0)
out = {"env": dict(os.environ), "uid": os.getuid(), "fds": sorted(int(n) for n in os.listdir("/proc/self/fd")),
       "interfaces": [l.split(":")[0].strip() for l in open("/proc/net/dev").read().splitlines()[2:]]}
s = socket.socket(); s.settimeout(1)
try:
    s.connect(("127.0.0.1", int(mode[1]))); out["connect"] = "connected"
except OSError as exc:
    out["connect"] = "failed:%%s" %% exc.errno
home = os.environ.get("HOME", "/home/agent")
out["home_start"] = sorted(os.listdir(home)) if os.path.isdir(home) else None
try:
    open(os.path.join(home, "marker"), "w").write("x"); out["home_write"] = "ok"
except OSError as exc:
    out["home_write"] = "failed:%%s" %% exc.errno
out["host_home_visible"] = os.path.exists(mode[2])
def mount_of(path):
    for line in open("/proc/self/mountinfo"):
        f = line.split()
        if f[4] == path:
            i = f.index("-")
            return {"root": f[3], "dev": f[2], "opts": f[5].split(","), "fstype": f[i + 1], "source": f[i + 2],
                    "super": f[i + 3].split(",")}
out["home_mount"] = mount_of(home)
out["agent_mount"] = mount_of("/agent")
cfg = os.environ.get("CLAUDE_CONFIG_DIR", "")
out["config_same_mount"] = cfg.startswith(home + "/") and os.path.isdir(cfg) and os.stat(cfg).st_dev == os.stat(home).st_dev
try:
    with open(os.path.join(home, "fill"), "wb") as f:
        for _ in range(64):
            f.write(b"x" * 1024 * 1024)
    out["tmpfs_fill"] = "no_limit"
except OSError as exc:
    out["tmpfs_fill"] = "ENOSPC" if exc.errno == 28 else "failed:%%s" %% exc.errno
try:
    mmap.mmap(-1, %d); out["mmap_big"] = "ok"
except (OSError, ValueError, MemoryError):
    out["mmap_big"] = "refused"
try:
    open(sys.argv[0], "ab"); out["exe_writable"] = True
except OSError:
    out["exe_writable"] = False
out["exe_mode"] = os.stat(sys.argv[0]).st_mode & 0o7777
out["exe_size"] = os.stat(sys.argv[0]).st_size
out["home_mode"] = os.stat(home).st_mode & 0o7777
import hashlib
out["exe_sha256"] = hashlib.sha256(open(sys.argv[0], "rb").read()).hexdigest()
print(json.dumps(out))
''' % (VERSION, BIG)


def _agent_file(directory):
    path = Path(directory) / "versions" / VERSION
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(AGENT)
    path.chmod(0o755)
    return path


def _manifest(path):
    data = path.read_bytes()
    return {"schema_version": 1, "agents": {VERSION: {"sha256": hashlib.sha256(data).hexdigest(),
                                                        "size": len(data), "dependencies": {}}}}


_OBSERVED = {}  # preflight name -> profile digests of every boundary this process measured through


def _inside(path, manifest, mode, scratch, preflight="help", limits=None):
    files = {"MODE": mode.encode(), "README.txt": b"synthetic\n"}
    with delivery.delivered(path, VERSION, manifest=manifest) as exe, \
            launcher.synthetic_fixture(Path(scratch) / f"fx{time.monotonic_ns()}", files) as fx:
        boundary = launcher.agent(fixture=fx, executable=exe, preflight=preflight, limits=limits)
        profile_digest = boundary.profile_digest()
        _OBSERVED.setdefault(preflight, set()).add(profile_digest)
        result = launcher.run_preflight(boundary)
        return {**result, "profile": boundary.profile, "profile_digest": profile_digest,
                "executable_sha256": exe.sha256}


def _host(path, mode, scratch, extra_fd=None):
    """The same detector with no protection: host environment, host network, real HOME."""
    env = dict(os.environ, **{SENTINEL: "leak"}, HOME=str(Path(scratch) / "hosthome"),
               DES_MODE_FILE=str(Path(scratch) / "hostmode"))
    (Path(scratch) / "hosthome").mkdir(exist_ok=True)
    (Path(scratch) / "hostmode").write_text(mode)
    done = subprocess.run([sys.executable, str(path)], env=env, capture_output=True, text=True, timeout=30,
                          pass_fds=(extra_fd,) if extra_fd is not None else ())
    return _parse({"stdout": done.stdout})   # F3: an unreadable host probe reads red, it never raises


# What a probe that did not report looks like: every capability that depends on it must read red, never raise.
FAILED_PROBE = {"env": {}, "uid": -1, "fds": [-1], "interfaces": ["?"], "connect": "unknown", "home_start": None,
                "home_write": "unknown", "host_home_visible": True, "home_mount": None, "agent_mount": None,
                "config_same_mount": False, "tmpfs_fill": "unknown", "mmap_big": "unknown", "exe_writable": None,
                "exe_sha256": "", "exe_mode": None, "exe_size": None, "home_mode": None, "probe_failed": True}


def _parse(result):
    """The probe's report, or FAILED_PROBE when it did not print one (F3: this must fail closed, not crash)."""
    try:
        report = json.loads(result["stdout"])
    except ValueError:
        return dict(FAILED_PROBE)
    return report if isinstance(report, dict) and "exe_sha256" in report else dict(FAILED_PROBE)


def _home_mount_ok(mount, host_devices, home_bytes):
    """A fresh tmpfs of the size we asked for. A bind of host data (even of a host tmpfs such as /dev/shm)
    shows a device the host also lists and a sub-directory root; a fresh tmpfs has neither."""
    mount = mount or {}
    return ((mount.get("fstype"), mount.get("source"), mount.get("root")) == ("tmpfs", "tmpfs", "/")
            and mount.get("dev") not in host_devices and f"size={home_bytes // 1024}k" in mount.get("super", []))


def _agent_mount_ok(mount, size):
    """The read-only copy lives on its own tmpfs of exactly the page-aligned size of the executable (F1)."""
    mount = mount or {}
    return ("ro" in mount.get("opts", []) and mount.get("fstype") == "tmpfs"
            and f"size={launcher.page_aligned(size) // 1024}k" in mount.get("super", []))


def _home_controls(good, host_devices, home_bytes):
    """Negative control of the HOME mount check (F2): the real description is accepted and each way a mount can
    stop being a fresh, bounded, private tmpfs is rejected, so every clause of the check is exercised."""
    some_host_device = next(iter(host_devices), "0:0")
    broken = {"host device": {**good, "dev": some_host_device}, "sub-directory root": {**good, "root": "/data"},
              "not tmpfs": {**good, "fstype": "ext4"}, "not a tmpfs source": {**good, "source": "/dev/sda1"},
              "no size": {**good, "super": [x for x in good["super"] if not x.startswith("size=")]},
              "wrong size": {**good, "super": [x if not x.startswith("size=") else "size=1k" for x in good["super"]]},
              "missing": None}
    return {"accepts_real": _home_mount_ok(good, host_devices, home_bytes),
            "rejected": {name: not _home_mount_ok(mount, host_devices, home_bytes) for name, mount in broken.items()}}


def _processes_with(tag):
    found = 0
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                found += tag in (entry / "cmdline").read_bytes().decode(errors="replace")
            except OSError:
                pass
    return found


def measure(scratch):
    """Return {capability: {"passed": bool, ...}} plus host facts. `scratch` is a private dir."""
    scratch = Path(scratch)
    agent = _agent_file(scratch)
    manifest = _manifest(agent)
    results = {}
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    os.environ[SENTINEL] = "leak"
    try:
        os.environ.pop("PYTHONHASHSEED", None)
        mode = f"probe {port} {Path.home()}"
        run = _inside(agent, manifest, mode, scratch)
        inside = _parse(run)
        probe_ok = run["returncode"] == 0 and not run["timed_out"]
        version_run = _inside(agent, manifest, mode, scratch, preflight="version")  # the second closed profile
        probe_ok = probe_ok and version_run["returncode"] == 0 and version_run["stdout"].strip() == VERSION
        with open("/dev/null") as extra:
            host = _host(agent, mode, scratch, extra_fd=extra.fileno())
        tamper = _digest_check_fires(agent, manifest, scratch)
        seals = _seals(agent, manifest)
        agent_mount = inside["agent_mount"] or {}
        results["sealed_delivery"] = {
            "passed": probe_ok and inside["exe_sha256"] == manifest["agents"][VERSION]["sha256"]
                      and run["executable_sha256"] == inside["exe_sha256"]
                      and all(seals.values())                                  # write, grow, shrink and seal refused
                      and inside["exe_writable"] is False
                      and inside["exe_mode"] == 0o500                           # F1: not just "not writable"
                      and _agent_mount_ok(agent_mount, inside["exe_size"] or 0)  # F1: ro flag, tmpfs and its size
                      and tamper["returncode"] == launcher.AGENT_EXIT_DIGEST and tamper["stdout"] == ""
                      and "agent digest mismatch" in tamper["stderr"],
            "negative_control": _tampered_manifest_is_refused(agent, manifest, scratch)
                                and _unsealed_control_is_detected(),
            "observed": {"profile": run["profile"], "exe_writable": inside["exe_writable"],
                         "exe_mode": inside["exe_mode"], "agent_mount": agent_mount,
                         "seals_refused": seals, "agent_mount_ro": "ro" in agent_mount.get("opts", []),
                         "in_sandbox_sha256_matches_manifest": inside["exe_sha256"] == manifest["agents"][VERSION]["sha256"],
                         "in_sandbox_digest_mismatch_exit": tamper["returncode"]}}
        results["network_blocked"] = {
            "passed": probe_ok and inside["connect"].startswith("failed") and inside["interfaces"] in (["lo"], []),
            "negative_control": host["connect"] == "connected" and len(host["interfaces"]) > 1,
            "observed": {"inside_connect": inside["connect"], "inside_interfaces": inside["interfaces"]}}
        results["env_isolated"] = {
            "passed": probe_ok and SENTINEL not in inside["env"]
                      and inside["env"] == dict(launcher.AGENT_ENV),
            "negative_control": SENTINEL in host["env"],
            "observed": {"inside_env_keys": sorted(inside["env"])}}
        home_mount = inside["home_mount"] or {}
        home_controls = (_home_controls(home_mount, _host_devices(), launcher.AgentLimits().home_bytes)
                         if home_mount else {"accepts_real": False, "rejected": {"no mount": False}})
        results["ephemeral_home"] = {
            "passed": probe_ok and inside["home_write"] == "ok" and not inside["host_home_visible"]
                      and _home_mount_ok(home_mount, _host_devices(), launcher.AgentLimits().home_bytes)
                      and inside["home_mode"] == 0o700                          # F1
                      and inside["home_start"] == [".config", "tmp"] and inside["config_same_mount"] is True
                      and not Path(launcher.AGENT_HOME, "marker").exists(),
            "negative_control": host["host_home_visible"] and (scratch / "hosthome" / "marker").exists()
                                and home_controls["accepts_real"] and all(home_controls["rejected"].values()),
            "observed": {"home_write": inside["home_write"], "host_home_visible": inside["host_home_visible"],
                         "home_mode": inside["home_mode"], "home_mount_controls": home_controls,
                         "home_mount": inside["home_mount"], "home_start": inside["home_start"],
                         "config_same_mount": inside["config_same_mount"]}}
        results["descriptors_closed"] = {
            "passed": probe_ok and set(inside["fds"]) <= {0, 1, 2, 3},  # 3 is the listing fd itself
            "negative_control": len(set(host["fds"]) - {0, 1, 2}) > 1,
            "observed": {"inside_fds": inside["fds"]}}
        results["resource_limits"] = _limits(agent, manifest, scratch, inside, host)
        results["signal_termination"] = _termination(agent, manifest, scratch)
    finally:
        listener.close()
        os.environ.pop(SENTINEL, None)
    return results


def _host_devices():
    """Device numbers of every mount the host namespace lists; a bind of host data shows one of them."""
    with open("/proc/self/mountinfo") as mounts:
        return {line.split()[2] for line in mounts}


def _seals(agent, manifest):
    """Seals of the delivered memfd, read back and tried actively (D4 conditions 2 and 5)."""
    with delivery.delivered(agent, VERSION, manifest=manifest) as exe:
        delivery.verify_seals(exe.fd)
        return delivery.active_seal_checks(exe.fd)


def _unsealed_control_is_detected():
    """Negative control (D4 condition 6): a memfd without seals fails both the read-back and the active tries."""
    fd = os.memfd_create("des-unsealed", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        os.write(fd, b"x" * 4096)
        try:
            delivery.verify_seals(fd)
            return False
        except delivery.DeliveryError:
            pass
        return not any(delivery.active_seal_checks(fd).values())
    finally:
        os.close(fd)


def _digest_check_fires(agent, manifest, scratch):
    """D4 condition 4 inside the sandbox: the same sealed copy launched with a digest that does not
    match must stop at the bootstrap (exit 97) before running anything."""
    with delivery.delivered(agent, VERSION, manifest=manifest) as exe, \
            launcher.synthetic_fixture(Path(scratch) / "fxtamper", {"MODE": b"probe 1 x", "README.txt": b"s\n"}) as fx:
        wrong = launcher._mint_executable(exe.fd, "0" * 64, exe.size, exe.version)
        try:
            return launcher.run_preflight(launcher.agent(fixture=fx, executable=wrong, preflight="help"))
        finally:
            launcher._retire_executable(wrong)


def _tampered_manifest_is_refused(agent, manifest, scratch):
    bad = json.loads(json.dumps(manifest))
    bad["agents"][VERSION]["sha256"] = "0" * 64
    try:
        _inside(agent, bad, f"probe 1 {Path.home()}", scratch)
    except delivery.DeliveryError:
        return True
    return False


def _limits(agent, manifest, scratch, inside, host):
    flood = _inside(agent, manifest, "flood", scratch)
    return {"passed": inside["tmpfs_fill"] == "ENOSPC" and inside["mmap_big"] == "refused"
                      and flood["output_truncated"] and len(flood["stdout"]) <= launcher.AgentLimits().output_bytes
                      and {"memory_bytes", "output_bytes", "timeout_s", "processes", "memory_aggregate", "swap",
                           "cpu"} <= set(flood["limits_enforced"])
                      and flood["limits_not_enforced"] == [],
            "negative_control": host["tmpfs_fill"] == "no_limit" and host["mmap_big"] == "ok",
            "observed": {"tmpfs_fill": inside["tmpfs_fill"], "mmap_big": inside["mmap_big"],
                         "flood_truncated": flood["output_truncated"], "enforced": flood["limits_enforced"],
                         "not_enforced": flood["limits_not_enforced"]}}


def _termination(agent, manifest, scratch):
    before = _processes_with("/agent/claude")
    started = time.monotonic()
    run = _inside(agent, manifest, "hang", scratch, limits=launcher.AgentLimits(timeout_s=2))
    elapsed = time.monotonic() - started
    time.sleep(0.5)  # let the kernel reap the group before counting
    after = _processes_with("/agent/claude")
    # Negative control: the detector does see a live process carrying the tag.
    live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "/agent/claude"])
    try:
        time.sleep(0.3)
        detects = _processes_with("/agent/claude") > before
    finally:
        live.kill()
        live.wait()
    return {"passed": run["timed_out"] and elapsed < 15 and after == before,
            "negative_control": detects,
            "observed": {"timed_out": run["timed_out"], "returncode": run["returncode"],
                         "elapsed_s": round(elapsed, 1), "leftover": after - before}}


def host_facts():
    done = subprocess.run([trial_bwrap_probe.BWRAP, "--version"], capture_output=True, text=True, timeout=10)
    return {"kernel": os.uname().release, "arch": os.uname().machine, "python": platform.python_version(),
            "bwrap": done.stdout.strip(), "agent_version": VERSION, "synthetic": True}


def _git(*args):
    done = subprocess.run(["git", *args], cwd=skills.ROOT, capture_output=True, text=True, timeout=30)
    return done.stdout.strip() if done.returncode == 0 else None


def code_state():
    """The commit the detectors ran at and whether the tree matched it. A dirty tree is not promotable."""
    commit, status = _git("rev-parse", "HEAD"), _git("status", "--porcelain")
    return {"commit": commit, "tree_clean": status == "" if status is not None else None}


def profile_evidence():
    """Profile digests observed through the measurement against the ones the gate will compute (D6.1)."""
    observed = {name: sorted(found) for name, found in _OBSERVED.items()}
    single = {name: found[0] for name, found in observed.items() if len(found) == 1}
    reference = launcher.reference_profile_digests()
    return {"profile_digests": single, "reference_profile_digests": reference,
            "matches_reference": set(single) == set(cap.PROFILES) and single == reference}


def assemble(results, profiles, state):
    """The report body; `promotable` needs a clean tree and a measured profile equal to the reference."""
    return {"schema_version": 2, "stage": "A", "host": host_facts(), "fingerprint": cap.fingerprint(VERSION),
            "code": state, **profiles, "results": results,
            "disclaimer": "Synthetic substitute only: this does not validate real agent execution (D8).",
            "promotable": state["tree_clean"] is True and profiles["matches_reference"],
            "all_passed": all(r["passed"] and r["negative_control"] for r in results.values())
                          and profiles["matches_reference"],
            "missing_required": sorted(set(cap.PREFLIGHT_REQUIRED) - set(results))}


def report(scratch):
    _OBSERVED.clear()
    results = measure(scratch)
    return assemble(results, profile_evidence(), code_state())


def seal(body, directory):
    """Evidence rule (B16): private, fsynced files plus a SHA-256 of the report."""
    directory = Path(directory)
    data = skills.json_bytes(body)
    with trial_storage.private_open(directory / "measurement.json") as f:
        f.write(data)
    proposal = {"schema_version": 1, "preflight_authorization": None, "capabilities": {
        name: {"status": "not_verified", "PROPOSED_EVIDENCE": {"profile": "agent:preflight",
               "fingerprint": body["fingerprint"], "profile_digests": body["profile_digests"],
               "evidence_sha256": hashlib.sha256(data).hexdigest(),
               "measured": r["passed"], "negative_control_ok": r["negative_control"],
               "independent_verifier": "PENDIENTE", "approval": "PENDIENTE (Decisión del usuario)"}}
        for name, r in body["results"].items()}}
    with trial_storage.private_open(directory / "proposed_registry.json") as f:
        f.write(skills.json_bytes(proposal))
    return hashlib.sha256(data).hexdigest()


def main():
    """`measure <dir> [--record]`: seal into <dir>; with --record also store the report and its binding in the
    persistent evidence store (experimental unless the tree is clean, the profile matches and everything passed)."""
    record = "--record" in sys.argv[2:]
    skills.require(set(sys.argv[2:]) <= {"--record"}, "Argumentos no reconocidos")
    out = Path(sys.argv[1]).resolve()
    skills.require(not out.is_relative_to(skills.ROOT), "El informe no puede escribirse dentro del repositorio")
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="des-measure-") as scratch:
        body = report(scratch)
    digest = seal(body, out)
    stored = None
    if record:
        stored = trial_evidence.write("promotable" if body["promotable"] and body["all_passed"] else "experimental", body)
        skills.require(stored["report_sha256"] == digest, "El informe almacenado no coincide con el sellado")
    print(json.dumps({"all_passed": body["all_passed"], "promotable": body["promotable"], "evidence_sha256": digest,
                      "stored": stored,
                      "capabilities": {k: [v["passed"], v["negative_control"]] for k, v in body["results"].items()}}, indent=1))
    return 0 if body["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
