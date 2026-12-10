"""Compose optional routing and policy instructions in a disposable trial."""
from pathlib import Path
import skills

ROUTING_NAME = "skill-selection"
SOURCE = "routing/skill-selection.md"
SEPARATOR = b"\n---\n\n"


def render(root, name):
    skills.require(name == ROUTING_NAME, "Enrutamiento desconocido")
    data = skills.regular(skills.safe_join(root, SOURCE))
    body = data.decode("utf-8")
    skills.require(body.strip() and "\x00" not in body, "Regla vacía o inválida")
    payload = (body.rstrip() + "\n").encode("utf-8")
    return payload, {"name": name, "source_hashes": {SOURCE: skills.sha(data)},
                     "rendered_sha256": skills.sha(payload),
                     "renderer_sha256": skills.sha(skills.regular(Path(__file__))),
                     "path": "CLAUDE.md", "loaded_by_agent_verified": False}


def compose(root, policy, routing, policy_adapter):
    parts = []
    policy_info = routing_info = None
    if policy is not None:
        payload, policy_info = policy_adapter.render(root, policy)
        parts.append(payload)
    if routing is not None:
        payload, routing_info = render(root, routing)
        parts.append(payload)
    data = SEPARATOR.join(parts) if parts else None
    context = {"path": "CLAUDE.md", "rendered_sha256": skills.sha(data),
               "composer_sha256": skills.sha(skills.regular(Path(__file__))),
               "loaded_by_agent_verified": False} if data is not None else None
    if policy_info is not None and routing_info is not None:
        context["policy_bytes"] = len(parts[0])
    return data, {"policy": policy_info, "routing": routing_info, "instruction_context": context}


def install(run, root, policy, routing, policy_adapter):
    skills.require(not run.is_symlink() and run.is_dir()
                   and run.name.startswith("des-trial-")
                   and not run.resolve().is_relative_to(root.resolve()),
                   "Directorio de ensayo inválido")
    project, evidence = run / "atlas", run / "evidence"
    skills.require(all(p.is_dir() and not p.is_symlink() for p in (project, evidence)),
                   "Layout de ensayo inválido")
    target = project / "CLAUDE.md"
    skills.require(not skills.exists(target), "CLAUDE.md existente: no sobrescribir")
    data, info = compose(root, policy, routing, policy_adapter)
    if data is not None:
        with target.open("xb") as f:
            f.write(data)
    return info


def verify(project, meta, policy_adapter):
    # Old trials retain their historical policy-only verification.
    if "instruction_context" not in meta:
        policy_adapter.verify(project, meta.get("policy"))
        return
    context = meta["instruction_context"]
    policy, routing = meta.get("policy"), meta.get("routing")
    target = project / "CLAUDE.md"
    skills.require(project.is_dir() and not project.is_symlink(), "Proyecto de ensayo inválido")
    if context is None:
        skills.require(policy is None and routing is None and not skills.exists(target),
                       "Instrucciones inesperadas en grupo de control")
        return
    skills.require(context["path"] == "CLAUDE.md" and (policy is not None or routing is not None),
                   "Metadatos de instrucciones incoherentes")
    data = skills.regular(target)
    skills.require(skills.sha(data) == context["rendered_sha256"], "Instrucciones del ensayo alteradas")
    # Verify both component hashes against exact bytes, without re-reading mutable sources.
    if policy is not None and routing is not None:
        # Split using the policy byte length recorded at composition; separator may occur inside sources.
        size = context["policy_bytes"]
        skills.require(type(size) is int and 0 < size < len(data)
                       and data[size:size + len(SEPARATOR)] == SEPARATOR,
                       "Composición de instrucciones inválida")
        pieces = ((policy, data[:size]), (routing, data[size + len(SEPARATOR):]))
    else:
        pieces = ((policy if policy is not None else routing, data),)
    for info, payload in pieces:
        skills.require(info["path"] == "CLAUDE.md" and skills.sha(payload) == info["rendered_sha256"],
                       "Componente de instrucciones alterado")
