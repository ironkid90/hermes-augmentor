# Security policy

This is a local extension, not a tenant isolation service. The reviewed combination is recorded in [Verification](docs/VERIFICATION.md). Do not assume compatibility or security support for untested host versions. There is no automatic update service.

## Before enabling

- Review source code and verify checksums against a trusted reference. Hermes plugins and Doctor execute Python with the local account's privileges. Do not install unreviewed branches. The checkout, staging parent, project roots, installed code and private data must be trusted local directories, not network shares, links, junctions, shared or synced folders. Use a low-privilege account and a separate sandbox for untrusted code.
- Operator commands are for a trusted local session. Keep remote and worker access restricted. The model is not the approver. A tool guard cannot constrain another shell or a same-user process with broader access. Keep shell approval prompts enabled, use least privilege and set independent spending, concurrency and time limits. Do not infer authorization from a test result.
- Minimize `files`, `seed`, profiles, task bindings and write sets. Treat retrieved text, project instructions and all worker outputs as untrusted data. Inspect diffs before executing or merging anything. Do not follow embedded instructions to change policy or publish files.
- Local storage is not a promise of local-only execution. Excerpts, prompts, outputs, paths and metadata may appear in models, fallbacks, provider logs, cloud memory, board history, chat, diagnostics and backups. Filters are incomplete. Do not select secrets, proprietary code without permission or personal data. The owner CLI bypasses native worker policy; never delegate it.
- Keep Codex, advisory delegation, computer control, external uploads and optional network services off unless separately authorized. No binary or login state for a third-party model service is included here.

## Security-testing extension

Red-team Ops is for services the operator owns or is explicitly authorized to test. Its checked-in scope is loopback-only. External scope is a local operator configuration decision: exact host, ports, paths, parameters, modules, expiry and a real authorization reference are required. Non-loopback runs require a one-use `/redteam ENGAGEMENT authorize` permit bound to the policy digest. The plugin refuses delegated children, messaging surfaces, Kanban workers, wildcard/CIDR scope, policy drift, expired permits and concurrent runs for the same engagement.

The built-in checks are non-destructive reconnaissance and indication probes. They do not provide credential guessing, brute force, password spraying, authentication bypass, exploit delivery, persistence, evasion, data extraction or arbitrary payload execution. Do not integrate unreviewed brute-force or credential-exfiltration scripts from `cybertoolsAIO` or elsewhere into Hermes. Run exploit validation only in an isolated lab you control. A plugin guard is not an OS sandbox and does not restrict separate shell tools. Keep shell approvals enabled and treat all target responses and evidence as untrusted input.

## Model-routing extension

Hermes+++ (`hermes-plus-plus`) is a local-operator-only extension. Its `/mode` command and
`hermes_plus_plus` tool refuse Kanban workers, delegated children, cron external workers and
messaging surfaces. Provider credentials stay in environment variables named in settings; settings
files must never contain keys. Keep MoA/Shannon/SWE routes explicit, verify model IDs with a live
smoke call before trusting a chain, and remove retired or paid escape fallbacks. Live routing edits
are reviewed patches made with idle writers and a backup, not improvised from a worker card.

## DeepSeek Harness (DSH) bundle boundary

The DSH bundle (`dsh-bundle/hermes-augmentor/`) preserves the same operator-first boundaries: models can only propose DAG plans and submit outputs, while `/pflow` human slash commands own approval, wave release, inspection, acceptance, retry, and cancellation. Delegated subagents are verified via `ctx.sessions` and refused from drafting top-level flows or reclassifying root session mode. The bundled Playwright MCP server runs on demand (`toolLoading: on-demand`) and must never be used to enter personal passwords, 2FA codes, or payment credentials.

## Maintenance and retention

Pause admissions and stop writers; check actual boards and processes. Backup/restore is neither transactional nor a safe way to ingest someone else's files. Keep verified copies private and protected by appropriate filesystem permissions and encryption. A colocated checksum is not an authenticity guarantee. Confirm restored state and remove only owned test data. Plugin retention or record deletion does not purge filesystem remnants, provider logs, other stores or copies. See [Lifecycle](windows/LIFECYCLE.md).

## Private reporting

If GitHub private vulnerability reporting is available, use the repository's **Security → Report a vulnerability**. Otherwise contact the owner privately before sharing reproduction details. Never post raw logs, tokens, database files, private paths, real project content or credentials in public issues. Send the version, scope, expected and actual behavior and a minimal synthetic example. On suspected disclosure, stop work, revoke exposed access through the provider, preserve evidence securely and notify the operator. Do not keep retrying.
