# Troubleshooting

Start with `hermes --version`, `hermes config path` and the [existing-install checks](INSTALL.md). Keep raw output local. Stop at the first unexpected profile, path, version or permission. Do not turn off protections or reset databases to clear an error.

| Symptom | First checks | Safe next step |
| --- | --- | --- |
| `STOP` / exit 2 or `Unrehearsed` | Compare Agent stable banner, registered Desktop package and managed Python with [versions.json](../windows/versions.json). | A version warning can accompany exit 0. `start` requires an exact match. Rehearse the new host and get approval before changing any pins. Never edit WindowsApps. |
| Windows access denied | Identify whether the failed executable is inside the MSIX payload. | Use the WindowsApps launcher alias and the documented managed Python, not the protected payload binary. A stale folder is not proof of registration. |
| Stage refuses a target or fingerprint | Existing directory, extra file, filesystem link, text conversion or incomplete extraction. | Verify trusted source and SHA-256. Extract again in a new local directory. Do not merge, force or silently rehash unknown content. |
| Plugin enabled but tool or slash command missing | Verify profile, toolsets on the target platform, all four plugin doctors, exact session root and local operator identity. | Start a fresh session; coordinate a requested gateway restart. CLI and Desktop are separate surfaces. Never clear worker markers or enable overrides to bypass denial. |
| `augmentor-playbook skill missing` on `start` | The launcher requires the playbook in the selected profile's `skills/augmentor-playbook/SKILL.md`. | Install or refresh it from the checkout with `python -IB -X utf8 tools/install_skill.py --profile-home <profile-home>` (use `--replace` after reviewing a changed copy), then start a new session. |
| Search empty, stale or denied | Check board, root, slot, selected files, `metadata_only`, native mode, task ID and workspace. | Re-index approved content with the owner CLI. Confirm the response actually says `ok:true`. An empty hit list is not proof of absence. |
| Checkpoint conflict or storage error | Read the current head and revision. Check disk space, locks, schema and store identity. | Reconcile before writing. Do not drop the DB, copy only its main file during writes, or replay a non-idempotent save. See [API errors](../flow/upstream/API.md). |
| No jobs run or work stops | Review brief, audit, board parents, held jobs, profile route, limits and gateway status. Check if work was only parked or paused. | A human must release a wave. Do not bypass Flow with raw board changes. For a lost reply reconcile exact card IDs and directories first. |
| Done but not accepted; stale digest or token | Compare current draft or output to the inspected revision. | Inspect the new output and check evidence independently. Do not accept a changed, failed or unexplained output. |
| A test cannot start a process (`0xC0000142`) | Inspect available memory, simultaneous workers and whether a bare `hermes --version` starts. | Stop competing test invocations, not the gateway. Retry once on an idle machine and retain the original failure. |
| Isolated diagnostics say gateway unavailable | Check `hermes gateway status` on the intended profile. The disposable home may not be served, even when the default one is healthy. | Record the exact scope as blocked or failed. Never reconfigure a working gateway or weaken the gate for a test. |
| Codex exit 3 or missing files | The external binary and CLI authentication are separate from the Hermes model provider. | Keep the optional lane disabled. Never share login stores or enter credentials in a chat. |

## Before reporting

Record OS and version numbers, component, first failing operation, sanitized error code and whether it reproduces with synthetic files. Exclude real project names, command output containing paths or secrets, boards, conversation histories and snapshots. For security issues see [private reporting](../SECURITY.md). For rollback see [Lifecycle](../windows/LIFECYCLE.md).
