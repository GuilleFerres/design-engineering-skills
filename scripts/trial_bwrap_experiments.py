"""B01.4 9b: experimental launcher variants, for probes and negative controls.

Never imported by the real runner (scripts/claude_trials.py); a test checks
it. Every boundary built here carries an "experimental:" profile and a
written justification, and require_production() refuses it.
"""
import trial_bwrap_launcher as launcher

from trial_bwrap_launcher import (  # noqa: F401 - re-exported closed set
    AnchoredSource, AsPid1, BackendOverride, ExtraTmpfs, HostBind, HostBinds,
    LeakedFds, MinimalRoot, MountPlanSource, NoBootstrap, NoSeccomp,
    NoRemountRo, NoUsernsRestriction, Relay, RoBindFixture, SealedFileOverride, ShareNet,
    WritableMarker)


def build(*, fixture, variants, justification, info_fd=None):
    if type(variants) is not tuple:
        raise ValueError("Variants must be a tuple")
    spec = launcher.LaunchSpec(fixture, info_fd, variants)
    return launcher._experimental(spec, justification)
