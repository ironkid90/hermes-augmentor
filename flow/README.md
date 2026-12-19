# Project Flow 1.0.0

An operator-controlled Hermes Agent plugin for the local Desktop, TUI or CLI conversation. The existing Hermes model turns a brief into a plan using `project-flow:guide` and `project_flow`. The operator can revise the plan in chat. The model **cannot grant itself approval through this tool**. The user types `/pflow` commands for consequential transitions. Kanban runs the Hermes jobs; Project Flow controls admission and independent acceptance. No substitute board, gateway patch, new provider, automatic merge, or service.

For a matched pair of plugins start with the [Windows setup](../docs/INSTALL.md). [Verification](FLOW-VERIFICATION.md) describes how the host integration is tested. [Operations](OPERATIONS.md) covers configuration, permissions, failure modes, optional providers, and removal. The unmodified Project Context 1.0.0 plugin with its tests and documentation is in `upstream/` for the integration test and separate deployment. It is not loaded implicitly by this plugin.

## First conversation

After approved setup, open a new local session at the exact configured `shop` root. Use a disposable project with a non-sensitive `spec.txt` first.

> Use Project Flow for shop. Build a Python library that converts whole dollars to cents and calculates five percent tax in cents. Have pricing and tax developed independently, then add an integrated check. Show me the stages, files, costs and assumptions before starting. Don't publish or change my checkout.

> Change the tax rule: round any fractional cent up. Include zero, exact and just-over-boundary checks. Revise the draft, not the board.

The assistant calls `project_flow` with `op=plan` for revision and policy, then `op=draft` with the **full** revised plan. [example-plan.json](example-plan.json) is a valid initial tool call. No cards or workers yet. If configuration is missing or the skill, model tool or slash command is unavailable, stop and fix setup, not by sending raw board commands.

| Operator action | Effect |
|---|---|
| `/pflow shop review` | Show the proposed goal, jobs, prerequisites, profiles, files, checks, limits, shared context and approval digest. Check the quoted text as data. |
| `/pflow shop approve DIGEST` | Create **parked** cards. Replace DIGEST with the exact current digest. Nothing released yet. |
| `/pflow shop advance` | Release eligible Hermes jobs into independent folders up to the configured cap. The gateway must be running. No timer automatically opens the next wave. |
| `/pflow shop brief` | Show board state, blockers, accepted count and next action. Or ask in chat: “What changed, what failed, what needs my decision?” |
| `/pflow shop pause` then `/pflow shop resume` | Freeze new admissions, then reopen the controller. Already released workers may continue. `resume` does not launch anything. |
| `/pflow shop retry tax Round fractional cents up; rerun boundary tests` | After a **blocked**, stopped Hermes attempt, record the correction as a board comment and release that same card if within budget. |
| `/pflow shop inspect price` | Show the isolated directory, checks, untrusted evidence and file hashes. Independently review the outputs and test them in a suitable sandbox. Do not run unfamiliar code in a privileged environment. |
| `/pflow shop accept price TOKEN` | Accept precisely the inspected snapshot, **only after a pass**. The review token is not the plan digest. If anything changed, inspect again. |
| `/pflow shop cancel DIGEST` | Make this run terminal locally and request a board stop for ready/running jobs. Check processes independently. No automatic deletion. |

Repeat `advance`, verify and accept the other jobs. The example settings use one slot; choose `parallel: 2` **before drafting** only when both slots and their cost are approved. A job depends on actual parent IDs, not just prose. Even if Kanban says a parent is done, the controller does not release a successor until the parent is separately accepted.

After closing the chat or restarting, open a new session in the same root:

> Resume shop. Use Project Flow status, compare the board to the checkpoints and tell me which actions need my approval. Don't retry ambiguous work.

> Consolidate the result. Include job IDs, evidence, retries and the final directory. What still needs human review before integration?

The final job sees the approved inputs plus all accepted ancestors' declared outputs. Its reviewed directory is the **staged deliverable**. The checkout remains untouched. Review and merge separately with version control. The status endpoint checks the final file set again; keep inputs and staging unchanged until archived.

## Verify before installing

Run these commands from `flow/`, not the repository root, with Python 3.11+ and SQLite. No pip packages are required:

```bash
python -B -W error -m unittest discover -s tests -v
bash check-host.sh
```

The first command runs portable tests including explicit doubles for unavailable services. The second needs the Hermes CLI on PATH and validates the plugin in a temporary home. Doctor executes plugin code: run only on trusted copies.

For the **real offline Kanban integration** use a matching test interpreter and Hermes modules. On the verified Windows layout in Git Bash:

```bash
payload=$(cd "$(dirname "$(command -v hermes)")/.." && pwd -W)
export FLOW_AGENT_SRC="$payload/hermes-agent"
export FLOW_AGENT_SITE="$payload/venv/Lib/site-packages"
bash run-host.sh
```

If the installed layout differs, set those two paths explicitly in the native path syntax for Python. This is a test-only import path, not a runtime setting. No login, live model, gateway restart or real desktop interaction is required. The fixture uses real registered tools, programmatic operator inputs and deterministic Python worker processes; it does not launch the gateway dispatcher. An unexpected SQLite connection outside the disposable test tree is refused. See [verification](FLOW-VERIFICATION.md) for the distinction between this test and deployment.
