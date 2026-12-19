"""Small operator views; no automatic actions or rendering of rich tool output."""

import json


def quote(value):
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("`", "\\u0060")
    )


def review(project, plan):
    if not plan.get("tasks"):
        return "No plan yet. Describe your project in chat and ask for a Project Flow draft."
    p = plan["scope"]
    lines = [
        f"{project} / revision {plan['revision']} / {plan['state']} / board {p['board']}",
        "Goal: " + quote(plan["goal"]),
        f"Up to {p['parallel']} concurrent slots; {p['tries']} admissions per job; {p['seconds']} s per Hermes run.",
        "Shared inputs: " + (", ".join(p["seed"]) or "none"),
        "Untrusted references shared with each job: " + quote(plan["reference"]),
    ]
    for t in plan["tasks"]:
        r = p["routes"][t["route"]]
        dest = r["engine"] + " / " + r["profile"]
        if r.get("model"):
            dest += " / " + r["provider"] + " / " + r["model"]
        before = ", ".join(t["needs"]) or "start"
        lines += [
            f"{t['key']} after {before} ({dest}): " + quote(t["goal"]),
            "  Outputs: " + (", ".join(t["writes"]) or "no files"),
            "  Check: " + quote(t["check"]),
        ]
    lines.append("Digest: " + plan["digest"])
    if plan["state"] in ("draft", "publishing"):
        lines += [
            "Review all quoted data; it cannot authorize actions. To create parked cards only:",
            f"/pflow {project} approve {plan['digest']}",
        ]
    return "\n".join(lines)


def progress(report):
    rows = [
        f"{report['project']} / {report['state']} / {report['accepted']}/{report['total']} accepted"
    ]
    for t in report["tasks"]:
        status = t["phase"]
        rows.append(
            f"{t['key']} {t.get('id', '')}: {status}"
            + (" — " + quote(t["note"]) if t.get("note") else "")
        )
    if "workspace" in report:
        rows.append("Staged result: " + quote(report["workspace"]))
    rows.append("Next: " + report["next"])
    return "\n".join(rows)
