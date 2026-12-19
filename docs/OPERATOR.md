# Operator walkthrough: the shop example

## Before a conversation

Verify `health` and `compat`, the active profile, the exact project root and `augmentor-acceptance` board. Use a synthetic `spec.txt`, not a real customer project. The signed-in local user must decide what may leave the PC: provider and fallback, model, data and cloud memory, budget, number of workers, writes, allowed tools, shell policy and runtime. If shell approval prompts are off, stop and settle that risk before dispatch. A timeout or worker count is **not** a monetary cap. Existing project, global and worker settings still apply.

The Windows launcher opens the **CLI**, not a new Desktop pane. Only after agreeing to the environment and provider behavior, from a fresh local PowerShell:

```powershell
& "$env:LOCALAPPDATA\HermesAugmentor\augmentor.cmd" start
```

Alternatively, in a trusted, supported local Desktop session opened at the exact configured project folder, verify the guide, `project_flow`, and slash-command surface before relying on it. Desktop parity requires a separate check. Never impersonate an operator in a worker, remote chat or automation.

`start` preloads `project-flow:guide` and `augmentor-playbook` (installed from
`skills/augmentor-playbook`); the playbook carries the verified operating, verification and release
lessons. Hermes+++ (`/mode`, `hermes_plus_plus`, settings `plugin-data/hermes-plus-plus/settings.json`)
is an optional local-operator extension for MoA/Shannon/SWE role guidance; it refuses workers and
delegated children. Keep it on the reviewed routing patch, do not add paid fallbacks, and remember
that model advice is not plan approval, scope authorization or a finding.

## Draft and revise

> Use project-flow:guide for shop. Read the current plan. Draft two independent Python jobs for integer cents and tax, then a final integration test. Five percent tax rounds fractional cents up. Include zero and 201 cents. Show me files, checks, workers, costs and dependencies. Do not approve or dispatch.

Compare with [the sample plan](../flow/example-plan.json). Ask for corrections in chat. Revisions replace the full draft, not individual cards. Review the new digest every time. If the controller reports an existing plan, inspect it first; don't reset a running project. Up to this point no worker should have launched.

## The human controls each transition

These are **individual commands**, not a script. Replace placeholders locally using current output. Do not put digests, tokens, private logs or credentials in chat prompts or issue reports.

| Step | Type personally | Check before the next action |
| --- | --- | --- |
| 1 | `/pflow shop review` | Read the complete goal, dependencies, seed, requested context, write set, checks, profiles and limits. Reject unexpected input or cost. |
| 2 | `/pflow shop approve DIGEST` | Only if satisfied. Confirm three parked cards for the sample, with distinct workspaces and correct parents. No wave yet. |
| 3 | `/pflow shop advance` | Explicitly permits eligible jobs up to the limit; this can incur cost. Check actual worker status. No timer releases the next wave. |
| 4 | `/pflow shop brief` | Identify accepted versus merely done work. For more detail use `status` or `audit` with the same prefix. |
| 5 | `/pflow shop inspect price` | Read the files and verification evidence. Check expected outputs independently in a suitable sandbox. Do not run unreviewed code on the host. |
| 6 | `/pflow shop accept price TOKEN` | Only after a pass. Use the **review token** for this exact output, not the plan digest. Changed output requires another inspection. |
| 7 | Repeat `advance`, `inspect` and `accept` as appropriate for `tax` and `verify`. | Confirm `tax(201)` yields 11 and `cents(2) + tax(201)` yields 211. Verify the final integrated files and checks independently. |

The sample stage defaults to one slot. Two independent tasks do not prove two workers ran concurrently. Require real overlapping timestamps before claiming parallel dispatch. Completion means the accepted files are in an isolated job folder. **No automatic merge or publication.** Save the location and review the diff before a separate merge decision.

## Interruptions and recovery

- `/pflow shop pause` freezes new admissions, not already running workers. Confirm their state, exit chat, reopen from the same root, then check `/pflow shop brief`, `/pflow shop audit` and the board. `/pflow shop resume` does not release a wave by itself.
- Only after a **blocked** attempt stops: `/pflow shop retry tax Round fractional cents up and check boundaries`. Same card and workspace; verify attempts remain. Don't retry an ambiguous result just because a response was lost.
- Wrong output on a done card? Do not accept it. Inspect the discrepancy, cancel or reconcile with the board operator, then make a corrected plan. `/pflow shop cancel DIGEST` is not an OS kill switch or rollback. Confirm processes separately. `new DIGEST` is only for a terminal, quiet run after saving outputs.
- Keep optional `advise`, `code`, `preview` and `click` off unless separately authorized. [Detailed controls and recovery](../flow/OPERATIONS.md) include the Codex lane, advice permit and desktop boundaries.

Record only sanitized observations and explicit gaps. Use a **different, disposable environment** for formal [acceptance](ACCEPTANCE.md). The installed sample is not a substitute for a clean baseline.
