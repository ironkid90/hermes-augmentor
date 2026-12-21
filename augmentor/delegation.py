"""Delegation guardrails: worker briefs, DAG validation and bounded retries (stdlib only)."""

from __future__ import annotations

import fnmatch


def validate_brief(brief: dict) -> list[str]:
    """Return a list of problems; empty means the brief is dispatchable."""
    errors: list[str] = []
    if not isinstance(brief, dict):
        return ["brief is not an object"]
    if not str(brief.get("objective") or "").strip():
        errors.append("objective is required")
    acceptance = brief.get("acceptance")
    if not isinstance(acceptance, list) or not [a for a in acceptance if str(a).strip()]:
        errors.append("acceptance criteria must be a non-empty list")
    scope = brief.get("scope")
    if not isinstance(scope, list) or not [s for s in scope if str(s).strip()]:
        errors.append("scope (file paths/globs) must be a non-empty list")
    if not str(brief.get("owner") or "").strip():
        errors.append("owner (profile/worker name) is required")
    return errors


def render_brief(brief: dict) -> str:
    lines = [
        f"# Worker brief: {brief.get('title') or brief.get('objective', '')[:60]}",
        "",
        f"Owner: {brief.get('owner', '?')}",
        f"Route: {brief.get('route', 'default')}",
        "",
        "## Objective",
        str(brief.get("objective", "")),
        "",
        "## Acceptance criteria",
    ]
    lines += [f"- [ ] {a}" for a in (brief.get("acceptance") or [])] or ["- (none)"]
    lines += ["", "## Scope (single-writer files)"]
    lines += [f"- `{s}`" for s in (brief.get("scope") or [])] or ["- (none)"]
    if brief.get("non_goals"):
        lines += ["", "## Non-goals"] + [f"- {n}" for n in brief["non_goals"]]
    lines += ["", "## Authority limits",
              "- Do not edit outside scope; do not restart gateways;",
              "- Report evidence (command + exit code) with every claim."]
    return "\n".join(lines)


def _overlap(a: str, b: str) -> bool:
    return a == b or fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a)


def _cyclic(edges: dict[int, list[int]]) -> bool:
    state: dict[int, int] = {}

    def visit(node: int) -> bool:
        if state.get(node) == 1:
            return True
        if state.get(node) == 2:
            return False
        state[node] = 1
        for nxt in edges.get(node, []):
            if visit(nxt):
                return True
        state[node] = 2
        return False

    return any(visit(n) for n in list(edges))


def validate_plan(steps: list) -> list[str]:
    """Validate a step list: unique titles, resolvable needs, acyclic, disjoint scopes."""
    errors: list[str] = []
    if not isinstance(steps, list) or not steps:
        return ["plan has no steps"]
    titles: list[str] = []
    for i, step in enumerate(steps, 1):
        title = str((step or {}).get("title") or "").strip()
        if not title:
            errors.append(f"step {i}: missing title")
        elif title in titles:
            errors.append(f"step {i}: duplicate title {title!r}")
        titles.append(title)
        scope = (step or {}).get("scope")
        if scope is not None and not isinstance(scope, list):
            errors.append(f"step {i}: scope must be a list")

    edges: dict[int, list[int]] = {}
    for i, step in enumerate(steps, 1):
        needs = (step or {}).get("needs") or []
        resolved: list[int] = []
        for need in needs:
            if isinstance(need, int):
                if not (1 <= need < i):
                    errors.append(f"step {i}: need {need} must be an earlier step")
                else:
                    resolved.append(need)
            else:
                if need not in titles[: i - 1]:
                    errors.append(f"step {i}: need {need!r} is not an earlier step")
                else:
                    resolved.append(titles.index(need) + 1)
        edges[i] = resolved
    if _cyclic(edges):
        errors.append("plan contains a dependency cycle")

    for i in range(len(steps)):
        for j in range(i + 1, len(steps)):
            for a in (steps[i].get("scope") or []):
                for b in (steps[j].get("scope") or []):
                    if _overlap(str(a), str(b)):
                        errors.append(f"scope conflict: {a!r} (step {i + 1}) overlaps {b!r} (step {j + 1})")
    return errors


def retry_verdict(attempts: int, max_attempts: int = 2, transient: bool = True) -> str:
    """Bounded retries: retry only while attempts remain, otherwise escalate."""
    if not transient:
        return "escalate"
    return "retry" if int(attempts) < int(max_attempts) else "escalate"
