# Project Context · architecture decisions

Scope: project evidence and resumable task context, not dispatch, approval or another memory provider.

```text
Desktop chat / Agent / Kanban worker        trusted local operator
          | two native tools                     | CLI or run(data, request)
          v                                      v
 native.py: profile, cwd, pins  ------------> config.py + core.py
                                             |          |
                                   store.py + journal   index.py + retrieval.py
                                             |          |
                                   private SQLite    approved files (read only)
```

`project_context/__init__.py` exports `register(ctx)` and trusted `run`. Only `native.py` imports Hermes. Keep policy checks there and in `config.py`, not in prompts. `errors.py` defines public denials; `safety.py` filters inputs. No hook rewrites the prompt or scans conversations. `kanban_show` and normal lifecycle tools remain the authority. The plugin cannot advance a card.

## Why this shape

1. **Native tools, no patch.** A profile plugin uses the shared agent surface without an Electron bridge. The manifest declares two tools, no overrides, no hooks and no Python dependencies. `ctx.register_tool`, `plugins.plugin_storage.plugin_data_dir` and `agent.runtime_cwd.resolve_agent_cwd` are public surfaces. Resolve on each call, not from process cwd or a cached profile. `check_fn` probes the helpers. Missing imports or incompatible registration leave tools unavailable/inert. Additional handler keywords are tolerated but are not grants. A version string alone is not proof of capability.
2. **Local bounded storage.** Use the stdlib and one SQLite file per profile/slot/project; verify board, project and normalized root-path digest inside the DB. A root or board change requires a fresh slot or restoring the matching configuration. Replacing a checkout at the same path does not change identity: rotate the slot or ID. Use the documented data directory rather than a host database wrapper so transaction semantics and migrations work identically offline. Never force WAL or open vendor databases. Local disk only. One writer at a time, including searches that prune stale data; avoid overlapping long requests.
3. **Explicit recall instead of global injection.** Start with verifiable paths, symbols and lexical retrieval. Keep Hindsight and Hermes compression unchanged. No second model, network call, compiler or external executable in the plugin. This avoids the discovered WindowsApps subprocess restrictions and requires no standalone Codex, GitHub login, Docker or WSL.
4. **Checkpoints record evidence, not permission.** No automatic promotion of task records to project facts. Agent writes append except the single compare-and-swap head per task. Corrections/deletion are operator actions. The durable board, not a phase string, decides dispatch, cancellation, approval and review. Revalidate the card, checkout and artifacts after restart. A memory checkpoint is not a filesystem snapshot or a replayable transaction over external tools.

## Reuse decisions and attribution

Links pin the reviewed revisions.

| Input | Implemented here | Excluded or constrained |
|---|---|---|
| [codex-orch-unified](https://github.com/ironkid90/codex-orch-unified/tree/834ffa9d203ad059e69dfccacd8c45ef2536ed5e) | Adapted JSON metadata access from `code-index-mcp/src/code_index_mcp/indexing/sqlite_store.py` and ported `lib/swarm/parse.ts`'s `compressForContext` head/tail policy to escaped-byte limits. Both MIT texts reproduced in `project_context/NOTICE`. | No full server, watcher, sandbox bypass, Qdrant or board bridge. The root notice names Microsoft, not the fork owner. Preserve the notices and review provenance before wider redistribution. |
| [db-context-enrichment](https://github.com/ironkid90/db-context-enrichment/tree/d404106ae4d4d4fba446af4c5501b98ec2dddc1d) · Apache-2.0 | Re-expressed the resumable phase/checklist idea as `phase`, `text`, `source`, `next_step` plus the human and board check in the handoff protocol. | No source or skill text copied. GCP credentials, infrastructure, database-specific enrichment and evaluation pipeline are unnecessary here. |
| [Neighbourhood](https://github.com/ironkid90/Neighbourhood/tree/c81e59d5a2c449721649570750482d7d6a536c4b) · GPL-3.0 | Independently implemented the handoff idea with scoped progress evidence and review-before-promotion. Retain Kanban's dependency gating rather than duplicate a file board. | No GPL code or assets incorporated. No courier service, router, status database or dashboard in this layer. |

## Data path and limits

- `load` parses the complete settings object on every request. One invalid project disables the configuration rather than widening access. The model never supplies paths. `index` alone populates the file index. Check allowlist, path components, extension, file type, links, size, strict UTF-8 and sensitive content before ingestion. Skip unreadable or rejected files without disclosing content. Exclude text over 256 KiB per file or 4,096 characters per line. Aggregate limits: 16 MiB accepted input, 20,000 chunks and 5,000 journal rows per store. Capacity failures roll back.
- `files` stores relative path, SHA-256 and last verified indexing time. `chunks` holds 32-line ranges, heuristic symbols and normalized terms, **not a secret-safe hash index**. Repeat indexing refreshes unchanged rows by digest. Changing allowlists or index mode revokes derived data on next successful access. Search reopens candidates and verifies their digest; stale matches are dropped and removed, not refreshed. Reindex for new or changed terms. Nonmatching stale rows may remain until reindex or expiry.
- First scope the journal to the project and requested task, excluding checkpoints. Match normalized words with camel/snake splitting. Rank by distinct query terms, symbol hits, path hits and task specificity, then optional weighted BM25 over matching candidates. Durable terms, **temporary in-memory FTS5 per search**, not a permanent global full-text store. Operational FTS failure falls back to lexical ordering. Return at most one chunk per path; probe up to 80 distinct files. Excerpts keep both ends when feasible. Budget compact ASCII JSON including escapes; transport, tool definitions and model framing are extra.
- `store.transaction` checks for unsafe links, opens a fresh connection (2 s lock timeout), enables foreign keys, secure deletion, untrusted schema mode where supported and memory temp storage. `BEGIN IMMEDIATE` covers schema, retention, data changes and checkpoint size checks. Empty DB → v1 (`metadata`, `journal`, identity) → v2 (revision, files, cascading chunks). No implicit script commits. Unknown schemas are not reset. A failed transaction rolls back; death before commit keeps the old head. Future migrations must be sequential, transactional and tested with populated prior stores and newer unsupported versions. No automatic downgrade.

## Trust, compatibility and deferred work

- Operator-owned settings, data directory, local account and host are trusted. Profile/cwd matching prevents accidental mixing through **these tools**, not hostile users, shell access, tampered databases or malicious filesystem races. Project scope is shared by authorized tasks. Use distinct IDs and directories per tenant; never recycle a binding. A matching workspace is itself a grant when dispatcher pins are absent. Use OS isolation for mutually untrusted users.
- Filters detect common assignments, long opaque strings, private keys, tokens, credential URLs, email-like strings and controls. They can reject ordinary code or miss split, short, encoded or unusual secrets. No at-rest encryption is added. Treat notes, paths, derived terms and backups as sensitive. `secure_delete` is not forensic erasure. Keep raw transcripts, credentials and regulated data out. Logs and provider retention are independent. Retrieved content and next steps are untrusted, not instructions.
- Local checks used CLI validation/doctor, a temporary lifecycle and handler calls with actual host helpers. No live Desktop turn, real dispatched plugin worker, gateway restart, remote path, cross-profile service or full upgrade matrix was tested. A terminal child need not inherit worker pins. If the session cwd does not match, deny access; do not substitute process cwd. Retest public APIs and tool selection after host updates.
- No Desktop pane, automatic hook, MCP transport, file watcher or onboarding daemon: these add permission and compatibility surfaces. No AST parser, embeddings, synonyms, semantic recall or large-repo performance claim. Measure top-k symbol/path recall, paraphrase misses, stale returns, isolation, peak memory and tail latency on representative approved data before changing the search model. No background expiry, cross-profile sync or audit trail retaining deleted text.
- Orchestration, optional Codex and computer controls are separate Project Flow responsibilities. Keep board operations on supported `kanban_*` tools, not HTTP shortcuts. Do not switch the default runtime.

## Upstream references

[Plugin lifecycle](https://hermes-agent.nousresearch.com/docs/user-guide/features/plugins) · [Developer guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins) · [Public imports](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins/public-api) · [Kanban scoping](https://hermes-agent.nousresearch.com/docs/user-guide/features/kanban) · [Pinned storage helper](https://github.com/NousResearch/hermes-agent/blob/750c82d8c6ea29fe0d431cd71d4baef86692eb64/plugins/plugin_storage.py).
