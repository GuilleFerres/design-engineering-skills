"""B01.3a: common offline backend diagnostics, never an agent launcher.

The existing probes remain independent. A successful diagnostic is not an
attestation of the production configuration or permission to launch Claude.
"""
import json
import sys
from types import MappingProxyType

import trial_bwrap_probe as startup
import trial_bwrap_filesystem as fs
import trial_bwrap_network as net
import trial_bwrap_processes as proc
import trial_bwrap_lifecycle as life
from trial_isolation import CAPABILITIES
import trial_bwrap_launcher as launcher

ORDER = ("startup", "filesystem", "network", "processes", "lifecycle")
EXPECTED = MappingProxyType({
    "startup": frozenset(),
    "filesystem": fs.CHECKS | {"host_inventory_unchanged"},
    "network": net.CHILD_CHECKS | {"host_receivers_positive_control"} |
        {name + "_host_no_activity" for name in
         ("tcp_ipv4", "tcp_ipv6", "udp_ipv4", "udp_ipv6", "unix_path", "unix_abstract")},
    "processes": frozenset(level + "_" + key for level in proc.LEVELS
                            for key in proc.CHECKS) | {"host_credential_unchanged"},
    "lifecycle": frozenset(mode + "_" + key for mode in life.SCENARIOS for key in
        ("readiness_observed", "expected_stop", "bounded_capture", "launcher_reaped",
         "namespace_init_verified", "namespace_init_exited", "no_launcher_kill_fallback",
         "both_pipes_eof", "bounded_elapsed")),
})
# Coverage hints only; no capability is promoted to verified.
COVERAGE = MappingProxyType({
    # A successful fixed echo is not fail-closed evidence (coverage review);
    # I10 is exercised by trial_bwrap_fail_closed.py.
    "startup": (),
    "filesystem": ("fixture_read", "fixture_readonly", "host_filesystem",
                   "safe_mounts", "evidence_isolation"),
    "network": ("network",),
    "processes": ("credentials", "descendants", "privileges_and_fds"),
    "lifecycle": ("termination", "output_limit"),
})


def _probes():
    return (startup.startup_probe, fs.filesystem_probe, net.network_probe,
            proc.process_probe, life.lifecycle_probe)


def summarize_stage(name, raw):
    """Validate exact known check keys, not just counts or success strings."""
    if (type(raw) is not dict or type(raw.get("schema_version")) is not int
            or raw["schema_version"] != 1
            or raw.get("execution_allowed") is not False
            or raw.get("boundary_verified") is not False):
        raise ValueError("Invalid probe envelope")
    status = raw.get(name)
    if status not in ("observed_success", "failed", "not_verified"):
        raise ValueError("Unknown probe status")
    checks = raw.get("checks", {})
    if type(checks) is not dict or set(checks) - EXPECTED[name]:
        raise ValueError("Unknown check inventory")
    if any(type(value) is not bool for value in checks.values()):
        raise ValueError("Invalid check value")
    if status == "observed_success":
        reason = "fixed_echo_only" if name == "startup" else "synthetic_checks_only"
        if raw.get("reason") != reason or set(checks) != EXPECTED[name] or not all(checks.values()):
            raise ValueError("Inconsistent success")
    return {"status": status, "checks": dict(sorted(checks.items())),
            "expected_checks": len(EXPECTED[name]),
            "passed_checks": sum(checks.values())}


@launcher.reports_launches
def diagnose():
    """Run only the five repository-owned synthetic probes, in fixed order.

    No caller payload, paths, credentials, or cached success inputs accepted.
    Unexpected exceptions and malformed reports stop the sequence.
    """
    report = {"schema_version": 1, "backend": "linux-offline-candidate",
              "diagnostics": "not_verified", "reason": "not_started",
              "execution_allowed": False, "boundary_verified": False,
              "stages": {name: {"status": "not_run", "checks": {},
                                  "expected_checks": len(EXPECTED[name]),
                                  "passed_checks": 0} for name in ORDER},
              "capabilities": {name: "not_verified" for name in CAPABILITIES},
              "synthetic_coverage": [], "passed_checks": 0,
              "expected_checks": sum(map(len, EXPECTED.values()))}
    for name, run in zip(ORDER, _probes()):
        try:
            stage = summarize_stage(name, run())
        except KeyboardInterrupt:
            report.update(diagnostics="failed", reason="interrupted", stopped_at=name)
            return report
        except Exception:
            # Do not expose arbitrary exception strings, host paths or secrets.
            report.update(diagnostics="failed", reason="probe_error", stopped_at=name)
            return report
        report["stages"][name] = stage
        report["passed_checks"] += stage["passed_checks"]
        if stage["status"] != "observed_success":
            report.update(diagnostics=stage["status"], reason="stage_not_successful",
                          stopped_at=name)
            return report
        report["synthetic_coverage"].extend(COVERAGE[name])
    report.update(diagnostics="observed_success", reason="synthetic_diagnostics_only")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("No arguments accepted")
    report = diagnose()
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["diagnostics"] == "observed_success" else 1)
