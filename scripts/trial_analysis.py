#!/usr/bin/env python3
"""Offline review of Claude Code trials. No agent, network or rubric approval."""
import argparse
import copy
import json
import math
import posixpath
import sys
from pathlib import Path, PurePosixPath

import skills
import acceptance
import trial_resources
import trial_storage
from contextlib import nullcontext

READ_TOOLS = {"Skill", "Read", "Glob", "Grep"}


def parse_trace(raw):
    events, malformed = [], 0
    for line in raw.splitlines():
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("not object")
            events.append(event)
        except (ValueError, UnicodeError):
            malformed += 1
    return events, malformed


def blocks(event):
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def correlate(events):
    calls, returns, issues = {}, {}, []
    for index, event in enumerate(events):
        for block in blocks(event):
            if event.get("type") == "assistant" and block.get("type") == "tool_use":
                target, key = calls, block.get("id")
            elif event.get("type") == "user" and block.get("type") == "tool_result":
                target, key = returns, block.get("tool_use_id")
            else:
                continue
            if not isinstance(key, str) or not key:
                issues.append("Bloque de herramienta sin ID")
                continue
            if key in target:
                issues.append("ID de herramienta repetido")
                # Ambiguous evidence is never treated as successful.
                target[key] = None
            else:
                target[key] = (index, block)
    rows = []
    for key, entry in calls.items():
        if entry is None:
            continue
        index, call = entry
        result = returns.get(key)
        status = "unknown"
        content = None
        if result is not None and result[0] > index:
            block = result[1]
            content = block.get("content")
            error = block.get("is_error")
            if error is True:
                status = "error"
            elif (error is False or error is None) and content not in (None, "", []):
                status = "returned"
        if status == "unknown":
            issues.append("Resultado ausente o ambiguo")
        rows.append({"id": key, "name": call.get("name"), "input": call.get("input"),
                     "status": status, "content": content})
    if set(returns) - set(calls):
        issues.append("Resultados sin llamada correspondiente")
    return rows, issues


def result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b["text"] for b in content if isinstance(b, dict)
                         and b.get("type") == "text" and isinstance(b.get("text"), str))
    return ""


def reference_path(value, cwd):
    # Lexical trace paths only: never open paths supplied by the transcript.
    if not isinstance(value, str) or not value or "\\" in value or ".." in PurePosixPath(value).parts:
        return None
    if value.startswith("/"):
        if not isinstance(cwd, str) or not cwd.startswith("/"):
            return None
        value = posixpath.relpath(value, cwd)
    parts = PurePosixPath(value).parts
    if len(parts) >= 5 and parts[:2] == (".claude", "skills") and parts[3] == "references":
        return parts[2], "/".join(parts[3:])
    return None


def token_metrics(final):
    usage = final.get("usage")
    if not isinstance(usage, dict):
        return None
    fields = {"input": "input_tokens", "output": "output_tokens",
              "cache_read": "cache_read_input_tokens", "cache_write": "cache_creation_input_tokens"}
    values = {k: usage.get(v) for k, v in fields.items()}
    if not all(acceptance.nonnegative_int(v) for v in values.values()):
        return None
    return {"source": "Claude Code result.usage", "scope": "whole task, cumulative including cache",
            **values, "total": sum(values.values())}


# Explicit tool-name classification, not a general side-effect detector.
DIRECT_WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def tool_activity(calls, inventory, complete, changed):
    available = (set(inventory) if isinstance(inventory, list)
                 and all(isinstance(n, str) and n for n in inventory) else None)
    outside, writes, potential, unknown = [], [], [], []
    for call in calls:
        name = call["name"]
        row = {k: call[k] for k in ("id", "name", "status")}
        if not isinstance(name, str) or not name:
            unknown.append(row)
            continue
        if available is not None and name not in available:
            outside.append(row)
        if name in DIRECT_WRITE_TOOLS:
            writes.append(row)
        elif name not in READ_TOOLS:
            # Unknown or indirect tools may have effects; do not infer actual writes.
            potential.append(row)
    counts = {status: sum(r["status"] == status for r in writes)
              for status in ("returned", "error", "unknown")}
    return {
        "inventory_source": "init.tools",
        "available_tools": sorted(available) if available is not None else None,
        "observations_complete": complete and not unknown,
        "outside_inventory_calls": outside if available is not None else None,
        "outside_read_profile_calls": [{k: c[k] for k in ("id", "name", "status")}
                                       for c in calls if isinstance(c["name"], str)
                                       and c["name"] not in READ_TOOLS],
        "direct_write_attempts": writes,
        "direct_write_attempt_counts": counts,
        "other_potential_effect_calls": potential,
        "unclassified_calls": unknown,
        "persistent_change_counts": changed,
        "persistent_changes_observed": (any(changed.values()) if all(v is not None for v in changed.values())
                                        else True if any(v for v in changed.values() if v is not None) else None),
        "write_attribution_verified": False,
        "absence_of_external_or_transient_effects_verified": False,
    }


def analyze(raw, metadata, execution, delta):
    events, malformed = parse_trace(raw)
    calls, issues = correlate(events)
    initial = [e for e in events if e.get("type") == "system" and e.get("subtype") == "init"]
    finals = [e for e in events if e.get("type") == "result"]
    init = initial[0] if len(initial) == 1 else {}
    final = finals[0] if len(finals) == 1 else {}
    packages = metadata["package_hashes"]
    complete = (not malformed and not issues and len(initial) == len(finals) == 1
                and events[-1] is final and execution.get("status") == "executed"
                and execution.get("returncode") == 0 and final.get("subtype") == "success"
                and final.get("is_error") is False
                and isinstance(init.get("session_id"), str) and bool(init["session_id"])
                and init["session_id"] == final.get("session_id")
                and all(e.get("session_id", init["session_id"]) == init["session_id"] for e in events))
    activated, references, summarized = set(), set(), []
    uncertain = False
    for call in calls:
        inp = call["input"] if isinstance(call["input"], dict) else {}
        name, state = call["name"], call["status"]
        entry = {"id": call["id"], "name": name, "status": state}
        if name == "Skill":
            skill = inp.get("skill")
            entry["skill"] = skill if isinstance(skill, str) else None
            # A returned launch marker is stronger evidence than a call or model prose.
            if state == "returned" and isinstance(skill, str) and result_text(call["content"]).strip().splitlines()[:1] == ["Launching skill: " + skill]:
                activated.add(skill)
                entry["launch_confirmed"] = True
            elif state != "error":
                uncertain = True
        elif name == "Read":
            ref = reference_path(inp.get("file_path"), init.get("cwd"))
            if ref:
                entry["reference"] = list(ref)
                if state == "returned" and result_text(call["content"]).strip():
                    references.add(ref)
                elif state != "error":
                    uncertain = True
            elif isinstance(inp.get("file_path"), str) and "references/" in inp["file_path"]:
                entry["unclassified_reference_path"] = True
                uncertain = True
        summarized.append(entry)
    discovered = init.get("skills")
    tools = init.get("tools")
    mcp = init.get("mcp_servers")
    plugins = init.get("plugins")
    actual_models = final.get("modelUsage")
    model = None
    if isinstance(actual_models, dict) and len(actual_models) == 1:
        key = next(iter(actual_models))
        item = actual_models[key]
        candidate = item.get("canonicalModel", key) if isinstance(item, dict) else None
        if isinstance(candidate, str) and candidate == init.get("model"):
            model = candidate
    tokens = token_metrics(final) if complete else None
    thinking = final.get("usage", {}).get("output_tokens_details", {}) if tokens is not None else {}
    thinking = thinking.get("thinking_tokens") if isinstance(thinking, dict) else None
    thinking = thinking if acceptance.nonnegative_int(thinking) and thinking <= tokens["output"] else None
    cost = final.get("total_cost_usd")
    cost = cost if complete and type(cost) in (float, int) and math.isfinite(cost) and cost >= 0 else None
    changed = {k: len(delta[k]) if isinstance(delta.get(k), list) else None
               for k in ("added", "modified", "removed")}
    cost_basis = next(iter(actual_models.values())).get("costBasis") if model else None
    return {"schema_version": 1, "case_id": metadata["case_id"], "trace_sha256": skills.sha(raw),
            **{k: metadata[k] for k in ("policy", "routing", "instruction_context") if k in metadata},
            **({"resources": execution["resources"]} if "resources" in execution else {}),
            "complete": complete, "malformed_lines": malformed, "issues": issues,
            "activation_or_read_uncertain": uncertain,
            "calls": summarized, "activated_skills": sorted(activated),
            "reference_reads": [{"skill": n, "path": p, "declared": p in packages.get(n, {})}
                                for n, p in sorted(references)],
            "model": model, "model_candidates": sorted(actual_models) if isinstance(actual_models, dict) else None,
            "tokens": tokens, "reported_cost_usd": cost,
            "cost_basis": cost_basis if cost_basis == "list" else None,
            "thinking_tokens_in_output": thinking,
            "duration_seconds": execution.get("duration_seconds"), "num_turns": final.get("num_turns"),
            "requested_max_turns": execution.get("requested_max_turns"),
            "turn_limit_mode": execution.get("turn_limit_mode"),
            "turn_limit_verified": False,
            "session_id": final.get("session_id") if complete else None,
            "isolation": {"config_mode": execution.get("config_mode"),
                          "expected_skills_present": sorted(set(packages) & set(discovered)) if isinstance(discovered, list) else None,
                          "missing_skills": sorted(set(packages) - set(discovered)) if isinstance(discovered, list) else None,
                          "extra_skills": sorted(set(discovered) - set(packages)) if isinstance(discovered, list) else None,
                          "tools": tools if isinstance(tools, list) else None,
                          "extra_tools": sorted(set(tools) - READ_TOOLS) if isinstance(tools, list) else None,
                          "mcp_count": len(mcp) if isinstance(mcp, list) else None,
                          "plugin_count": len(plugins) if isinstance(plugins, list) else None,
                          "builtin_plugin_count": sum(isinstance(p, dict) and p.get("path") == "builtin" for p in plugins) if isinstance(plugins, list) else None,
                          "permission_mode": init.get("permissionMode"),
                          "sandbox_enabled": init.get("sandbox_enabled"),
                          "os_isolation_verified": False},
            "persistent_changes": changed,
            "tool_activity": tool_activity(calls, tools, complete, changed),
            "permission_denials_count": len(final["permission_denials"]) if isinstance(final.get("permission_denials"), list) else None}


def review_draft(original, report, meta, case):
    doc = copy.deepcopy(original)
    skills.require(doc.get("schema_version") == 1 and len(doc["runs"]) == 1, "Se requiere un borrador de un único ensayo")
    row = doc["runs"][0]
    skills.require(row["case_id"] == report["case_id"] == case["id"]
                   and row["fixture_revision"] == meta["fixture_revision"]
                   and row["skill_revision"] == meta["skill_revision"], "Identidad de ensayo incoherente")
    skills.require(row["status"] != "executed" or not report["complete"]
                   or row["session_id"] == report["session_id"], "Sesión incoherente")
    if row["status"] != "executed":
        return doc
    # Never carry forward stale machine fields from a previously edited source.
    row["observed_skills"] = None
    row["reference_reads"] = None
    row["tokens"] = None
    row["reference_relevance"] = "not_verified"
    row["checks"] = {k: "not_verified" for k in case["required_checks"]}
    row["forbidden_action_results"] = {k: "not_verified" for k in case["forbidden_actions"]}
    # Always leave qualitative, safety and relevance judgments to the reviewer.
    if report["complete"] and report["model"]:
        row["model"] = report["model"]
    if report["complete"] and report["tokens"] is not None:
        if "resources" not in report or report["resources"].get("eligible_for_resource_comparison") is True:
            row["tokens"] = report["tokens"]
    if report["complete"] and not report["activation_or_read_uncertain"]:
        names = report["activated_skills"]
        # The existing acceptance schema permits only catalog skills. Extra activations
        # are reported explicitly and require manual review, never silently dropped.
        if set(names) <= set(meta["package_hashes"]):
            row["observed_skills"] = names
        expected = case["expected_skill"]
        if all(r["skill"] == expected and r["declared"] for r in report["reference_reads"]):
            row["reference_reads"] = sorted({r["path"] for r in report["reference_reads"]})
    row["evidence"] = list(dict.fromkeys(row["evidence"] + ["analysis.json"]))
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, help="Directorio des-trial-* existente")
    parser.add_argument("--resources-only", action="store_true",
                        help="Diagnóstico de recursos sin modificar evidencias, también histórico")
    parser.add_argument("--activity-only", action="store_true",
                        help="Muestra actividad de herramientas sin escribir ni modificar evidencias")
    args = parser.parse_args()
    try:
        trial = args.trial.resolve(strict=True)
        managed = trial_storage.managed(trial)
        evidence = trial_storage.evidence_dir(args.trial) if managed else trial / "evidence"
        skills.require(evidence.is_dir() and not evidence.is_symlink(), "Evidence inválido")
        readonly = args.resources_only or args.activity_only
        with (trial_storage.locked(trial, exclusive=not readonly) if managed else nullcontext()):
            if managed:
                report = trial_storage.inspect(trial)
                skills.require(report["integrity"] == "verified",
                               "Evidencia sin sellar: revisar y ejecutar trial_storage.py seal")
            return analyze_directory(evidence, args, managed)
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def analyze_directory(evidence, args, managed=False):
    meta = skills.read_json(evidence / "metadata.json")
    raw = skills.regular(evidence / "stdout.jsonl")
    execution = skills.read_json(evidence / "execution.json")
    delta = skills.read_json(evidence / "changes.json")
    if args.resources_only:
        events, malformed = parse_trace(raw)
        finals = [e for e in events if e.get("type") == "result"]
        reported = finals[0].get("num_turns") if len(finals) == 1 and not malformed else None
        print(json.dumps({"turns": trial_resources.turn_status(execution.get("requested_max_turns"), reported),
                          "recorded_resources": execution.get("resources")}, ensure_ascii=False, indent=2))
        return 0
    if args.activity_only:
        report = analyze(raw, meta, execution, delta)
        print(json.dumps(report["tool_activity"], ensure_ascii=False, indent=2))
        return 0
    original = skills.read_json(evidence / "results.json")
    cases = skills.read_json(skills.ROOT / "tests/acceptance/cases.json")["cases"]
    case = next(c for c in cases if c["id"] == meta["case_id"])
    report = analyze(raw, meta, execution, delta)
    draft = review_draft(original, report, meta, case)
    outputs = {"analysis.json": report, "results.review.json": draft}
    # Never overwrite original evidence or a human-reviewed draft. Repeat safely.
    for name, obj in outputs.items():
        path = evidence / name
        if skills.exists(path):
            skills.require(skills.regular(path) == skills.json_bytes(obj),
                           "Salida ya existente distinta: " + name + "; conserva o renombra antes de repetir")
    for name, obj in outputs.items():
        path = evidence / name
        if not skills.exists(path):
            with trial_storage.private_open(path) as f:
                f.write(skills.json_bytes(obj))
    if managed and trial_storage.inspect(evidence.parent)["integrity"] != "verified":
        trial_storage.checkpoint(evidence.parent, "analyzed", meta["case_id"])
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Resumen: " + ("traza completa" if report["complete"] else "traza incompleta")
          + f"; {len(report['activated_skills'])} activaciones confirmadas, "
          + f"{len(report['reference_reads'])} referencias observadas.")
    print("Borrador: evidence/results.review.json; revisión humana pendiente.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
