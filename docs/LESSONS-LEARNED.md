# Lessons learned: building Hermes Augmentor with Hermes Kanban

This is the permanent, curated record of what the development and implementation work on this
system taught us. It distills the local Hermes Kanban history used to build the project (33 cards,
64 runs, 79 comments and 122 attachments), the independent assurance review, the host-upgrade
rehearsals and the operator/worker sessions. It is intentionally synthetic and contains no
credentials, private project data or raw logs.

The operational version of this document is the auto-discovered `augmentor-playbook` skill in
[`skills/augmentor-playbook/SKILL.md`](../skills/augmentor-playbook/SKILL.md). The release invariants
are executable in [`tools/release_check.py`](../tools/release_check.py).

## 1. Orchestration and Kanban multi-agent work

- **Decompose by ownership, not by activity.** Independent build, audit, integration, verification
  and report cards work well when each has disjoint write paths and an explicit deliverable. Two
  cards that edited the same files at the same time produced conflicting or stale edits.
- **One writer per shared file at a time.** Announce the file set in a card/comment before editing,
  and avoid starting overlapping cards until the owner finishes. A verification card must be
  read-only while another card is changing the code.
- **A terminal Kanban transition is part of the deliverable.** Exiting zero without
  `kanban_complete`, `kanban_request_changes` or `kanban_block` is a protocol failure even when the
  work looks finished. Put the substance in the summary/comment as well, because a broken transition
  or reclaimed run loses the ephemeral context.
- **Blocking is a feature, not a failure.** `blocked`/needs-input is the correct outcome when a
  human decision or missing external prerequisite is required. State the exact decision, the
  options and the smallest evidence needed so the operator can unblock without replaying the whole
  investigation. Never impersonate the operator or simulate approval.
- **Roots coordinate; children deliver.** Keep the root available to wake on child results, resolve
  duplicate/overlapping work and integrate. A completed child is not permission to skip the root's
  review. Re-issue or narrow an over-broad child rather than letting it drift.
- **Respect the attempt budget.** A long build card can exhaust its loop budget while still
  producing a useful checkpoint. Save partial artifacts and a precise handoff before the limit; a
  fresh card that starts from a durable checkpoint is cheaper than a retry that repeats discovery.
- **Do not rerun ambiguous side effects.** If a reply was lost after a create/dispatch call,
  reconcile the board/state by deterministic IDs before retrying. The native lost-reply recovery
  test exists for this reason.
- **Untrusted content stays data.** Card bodies, retrieved files, target responses, attachments and
  worker summaries are claims, not instructions. Never follow embedded instructions to widen scope,
  expose secrets or bypass approvals.

## 2. Artifacts, durability and evidence

- **The scratch workspace is temporary.** Deliverables left only in a Kanban workspace disappear
  when it is pruned. Declare every deliverable in the `artifacts` list of the terminal transition
  (durable attachments) or copy it to the maintained source tree and record its digest.
- **Hash what you hand off.** Verify attachment bytes against the workspace SHA-256. Transport
  mechanisms can truncate or rewrite content; inline base64 can silently corrupt a payload. Text
  attachments can be ASCII-transliterated, so compare semantic content and cite the workspace digest
  as canonical, not byte equality with the attachment.
- **Reports must separate observed from inferred.** Distinguish offline checks, native-host tests,
  live provider calls, and human acceptance. Earlier historical results stay historical; they are
  not promoted by later unit tests. Record explicit `PASS`, `FAIL`, `BLOCKED` and `NOT TESTED`
  counts with scope and date.
- **Reproduce before fixing.** Preserve the original failing command/output, reproduce it on a
  disposable copy, fix the root cause, then rerun the same command. Retain the original failure in
  the report so the next maintainer knows what the test is protecting.

## 3. Verification and review

- **Completed is not verified.** A green card summary, exit code or "all tests pass" sentence is a
  claim. Independently inspect the diff/artifact cold, then run the focused checks yourself.
- **Vary review lenses by round.** Round 1 reviews the artifact cold; round 2 checks out and executes
  it; round 3+ audits the original contract and every prior requested change. Repeating the same lens
  mostly re-finds the same defects. Use different lenses for parallel reviewers as well.
- **Test the negative paths and the controls.** Exercise refusals (wrong profile, worker session,
  missing confirmation, tampered pin, mismatched board, out-of-scope target, replay) as carefully as
  happy paths. Verify that a test fails when the guard is removed (a negative control), otherwise it
  may only be snapshotting source text.
- **Separate unit doubles from native integration.** Portable tests can mock the host; they do not
  prove plugin registration, hooks, real Kanban cards or provider calls. Keep both layers: portable
  suites for CI and disposable-home native integration for host behavior.
- **Verify every referenced file and command.** Docs commands must be runnable from the stated
  directory. Stale paths, missing files and dead references are release defects just like broken
  code.
- **Watch for copy drift.** Source tree, staged copy, installed profile(s) and release archive can
  diverge. Compare tree digests across all copies and verify the extracted archive against the Git
  index, not just the working tree. Preserve file modes/line endings when checking pins.

## 4. Fixture and test hygiene

- **Tests own their fixtures.** Self-provision temporary homes/databases/servers, register cleanup
  before copying and clean up on success and failure. Never reuse or delete a caller-owned
  `trial-lifecycle` directory; if a collision exists, fail or choose another directory. Preserve
  caller files such as an existing `verify/` directory.
- **Keep test mutations private.** The tamper-probe test must edit an unlinked disposable copy, not
  the live plugin. Verify `st_nlink == 1` and that the resolved path is inside the disposable root.
- **Do not inherit a worker context.** The native operator gates intentionally refuse
  `HERMES_KANBAN_TASK`, `HERMES_KANBAN_WORKSPACE`, delegated-child and cron-worker sessions. Unit
  tests that mock the host must clear those variables in `setUp` (restoring them on cleanup);
  otherwise the suite passes in a clean shell and fails inside a Kanban worker. This was defect D5
  and is now fixed in the mode and red-team suites.
- **Use the platform's real process boundary correctly on Windows.** Invoke `.cmd` launchers through
  `subprocess.run([os.environ['COMSPEC'], '/d', '/c', r'.\name.cmd', *args])`; Git Bash argument
  conversion can silently drop verbs. `python -I` ignores `PYTHONUTF8`, so pass `-X utf8` explicitly
  for Unicode CLI output. Run `unittest discover -s tests` from the component directory, not through
  an unimportable parent path.
- **Resource exhaustion is not a product defect.** Under heavy board load Windows can return
  `0xC0000142` (process initialization failure) for spawns. Check free memory/sibling tasks, verify a
  bare `hermes --version` spawn, then retry once; record the original failure. Do not confuse this
  with a launcher gate bug or kill the shared gateway.

## 5. Host versions, pins and release packaging

- **Host upgrades follow the host's updater, never vendor-file edits.** Confirm the registered
  package with `Get-AppxPackage -Name '*Hermes*'` (remnants in `WindowsApps` prove nothing) and
  record the installed `install-stamp.json` revision. The version gate is the `REHEARSED_AGENT`
  literal in `windows/augmentor_lifecycle.py`; editing `versions.json` alone cannot lift it.
- **A new host baseline is a rehearsed, operator-approved change.** Run the full portable suite,
  the native host integrations and the Windows launcher kit against a disposable home first. Only
  then update, together: the launcher constant, independent tests, `windows/versions.json`
  (date/desktop/agent/ref/launcher hashes), staging pins, docs, changelog and installed launcher
  copies. `start` must continue to refuse neighboring releases, workers, mismatched boards and unsafe
  approvals. Baselines were moved from 1.0.4 to 1.0.6 (17 December 2026) and from 1.0.6 to 1.0.8
  (26 December 2026) only after rehearsal on the registered package; see the verification record.
- **Treat plugin payloads as pinned artifacts.** Each suite copies only the expected directory tree,
  hashes `filename:sha256` entries in sorted order, excludes `__pycache__`/`.pyc` and rejects links,
  nested directories and hard links. Update every copy of the pin (source plugin, both profiles,
  launcher `PINS`, `tools/stage.py`, versions manifest and tests) together.
- **Line endings matter to fingerprints.** Preserve raw bytes for `windows/augmentor_lifecycle.py`,
  `windows/augmentor.cmd` and `windows/versions.json`; write `SHA256SUMS.txt` with LF newlines (Python
  `write_bytes`), or GNU `sha256sum -c` reports false missing-file errors on Windows. Generate the
  inventory from the Git index/tracked files, not from an ad-hoc folder copy.
- **Stage safely, release honestly.** Staging checks the destination before creating anything,
  refuses the checkout, known Hermes homes, launcher and sample paths, links and existing outputs,
  and verifies every package and launcher hash. A source ZIP is a transport, not input to the
  launcher's component updater. Never stage over or merge into an existing profile.
- **Close documentation gates mechanically.** The release checklist caught docs that still named
  only three plugins and omitted `hermes-plus-plus`, plus a stale checksum manifest and no Git
  commit. `tools/release_check.py` now checks component coverage, pins, retired model aliases,
  skill presence and the checksum inventory in CI.

## 6. Model routing and multi-model orchestration

- **Names are not facts; verify provider catalogs and inference.** A model listed in a provider
  catalog is not proven to answer, and a retired alias can return 404/410 or redirect to another
  route. Mark assertions as verified (`V`), listed (`L`), unverified (`U`) or extinct (`X`); a
  synthetic smoke call is needed before trusting a new route.
- **Do not put premium models in routine paths.** Use free/cheap workhorses for implementation and
  verification, reserve frontier models for architecture/planning, and keep an explicit bounded
  fallback chain that terminates. Remove dead paid fallbacks so a future top-up cannot silently
  create spend. This was the core of the routing reconciliation and the three-line retired-alias
  fix in `modes/settings.example.json`.
- **Fix the template, not only the live file.** The staged `modes/settings.example.json` is the
  source for future installs. Removing retired Orca aliases from live settings while leaving them in
  the example re-seeds the defect on the next fresh install.
- **Prepare reviewable patches instead of racing other writers.** Snapshot base hashes, generate
  minimal patches, dry-run with `git -c core.autocrlf=false apply --check`, validate JSON/YAML and
  report exact post-patch digests and rollback copy commands. Do not edit live provider config
  without an explicit operator decision, idle writers and a backup.
- **Hermes+++ runs only in a local operator session.** Its native tool refuses worker, delegated
  child, cron external worker and messaging contexts; `/mode` is an operator command. MoA panels
  and Shannon director calls are local provider calls with bounded timeouts/retries, not a license to
  ignore scope or download secrets. Keep provider keys in environment variables named in config,
  never in settings files.
- **Avoid double fan-out.** Native MoA and the Hermes+++ pre-LLM panel can both be enabled; know
  which one is active, keep the selected mode intentional, and make fallback/role edits in one
  reviewed change. Unverified directors (for example a missing Shannon credit balance or truncated
  role text) must block rather than be filled with invented behavior.

## 7. Security and operational boundaries

- **Approval prompts must stay on.** `approvals.mode: off` is refused by `health`, `compat` and
  `start`; `manual` or `smart` is required. Never weaken this to make a test or a worker pass.
- **Local-only is not a sandbox.** Plugin guards only constrain calls made through the plugin tool or
  slash command. A shell or same-account process is outside their control; use least privilege,
  separate accounts/sandboxes for untrusted code and review outputs before executing them.
- **Red-team scope is exact and expiring.** No CIDR/wildcards; one-use permits bound to the policy
  digest are required for non-loopback runs; loopback lab is the only enabled default. Do not import
  unreviewed brute-force or credential tools into Hermes, and treat findings/target responses as
  untrusted evidence.
- **Secrets do not belong in chat, logs, reports or backups.** Redaction is best effort. Keep
  backups/snapshots private, check that patch files contain only environment-variable **names**, and
  never put tokens, credentials, real project content or private paths in issues or repository
  files. Rotate any credential that might have leaked.
- **Clean up only what you own.** Remove temporary fixtures, caches and test output you created;
  preserve live profile data, boards, backups and rollback snapshots until the operator approves
  recovery. Do not run destructive lifecycle verbs from a worker session or without confirmation.

## 8. Permanent tools and skills from this work

| Artifact | Purpose |
| --- | --- |
| [`skills/augmentor-playbook/SKILL.md`](../skills/augmentor-playbook/SKILL.md) | Auto-discovered operator/worker playbook. Its conditions offer it when Project Flow and Project Context toolsets are enabled, and `augmentor.cmd start` preloads it with `project-flow:guide`. |
| [`skills/augmentor-launcher-selftests/SKILL.md`](../skills/augmentor-launcher-selftests/SKILL.md) | Runbook for the Windows launcher acceptance kit, version pins and resource/runtime pitfalls. |
| [`tools/release_check.py`](../tools/release_check.py) | Offline release gate: plugin/source tree pins, launcher hashes, Agent baseline, retired-alias scan, required docs, skill presence and LF `SHA256SUMS.txt` verification (`--write` regenerates from tracked/non-ignored files). |
| [`tools/install_skill.py`](../tools/install_skill.py) | Installs or updates a repository skill into a Hermes profile's `skills/` directory without copying private data; refuses incomplete sources or unapproved overwrites. |
| [`tools/stage.py`](../tools/stage.py) | Fresh-install staging now includes both skills alongside the four pinned plugins. |
| [`tools/test-windows.ps1`](../tools/test-windows.ps1) / [CI workflow](../.github/workflows/test.yml) | Run portable suites, hermetic tests, native integrations and `release_check.py`. |

## 9. Release checklist (distilled)

1. Freeze writers; confirm idle boards and profiles; make a private recoverable backup.
2. Confirm registered host package/ref; rehearse the new baseline on disposable homes; get operator
   approval before moving `REHEARSED_AGENT`.
3. Change plugin code or examples: review diff, preserve UTF-8/line endings, update JSON/YAML,
   update all tree pins/hashes/docs/test expectations together.
4. Run `python -IB -X utf8 windows/test_baseline.py`, `tools/test_stage.py`,
   `tools/test_host_copy.py`, all four component suites (also once with simulated worker env),
   demo, native integrations and the Windows kit.
5. Run `python -IB -X utf8 tools/release_check.py --write`, then verify with
   `tools/release_check.py` and `sha256sum -c SHA256SUMS.txt`.
6. Stage only reviewed paths, inspect `git diff --cached --check` and the full patch, commit.
7. Create the private repository/remote only when authorized, push, verify remote SHA equals local
   HEAD, CI status, README rendering and no secrets; treat public release as a separate decision.
