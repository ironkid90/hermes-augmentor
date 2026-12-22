# Hermes Augmentor DAG Flow Guide

Use `augmentor_flow` together with `/pflow` for human-gated multi-agent project execution.

## Workflow

1. **Inspect current state:** call `augmentor_flow({ op: "plan", project })` to get the exact current `revision`, existing tasks, and valid role routes (`architect-lead`, `manager-planner`, `research-spec`, `senior-reviewer`, `worker-a`, `worker-b`, `codex-proposal`).
2. **Draft a topological DAG:** call `augmentor_flow({ op: "draft", project, revision, goal, tasks })`:
   - Every task needs `key` (lowercase ASCII id), `goal`, `needs` (earlier keys only), `writes` (disjoint relative paths across the whole graph), `check` (verifiable command/assertion), and `route`.
   - End with **exactly one** final QA/integration sink task that depends (directly or transitively) on every leaf task.
   - Present the plan clearly (goals, routes, write sets, checks, risks) and ask the human to run:
     - `/pflow <project> review`
     - `/pflow <project> approve <DIGEST>`
     - `/pflow <project> advance`
3. **Execute only released tasks:** call `augmentor_flow({ op: "status", project })`. Dispatch subagents (`subagent` or `subagent_codex`) only for tasks in `released` status, passing their exact `writes` scope, `check`, and `augmentor_context` excerpts.
4. **Submit verified output:** after running the task's `check`, call `augmentor_flow({ op: "submit_output", project, key, status: "done" | "blocked", output_summary, verification, artifacts })`.
5. **Human acceptance gate:** tell the operator to run `/pflow <project> inspect <key>` and `/pflow <project> accept <key> <TOKEN>`. Never auto-accept or auto-merge. After acceptance, the operator runs `/pflow <project> advance` for the next wave.
6. **Recovery:** on pause/restart, check `status` and `/pflow <project> audit`. Only retry `blocked` tasks after verifying prior work stopped.
