# Architecture

Project Context and Project Flow share project identity, not a database. Red-team Ops uses separate engagement policy, permits, run records and evidence under its own plugin-data directory. Hermes+++ (`hermes-plus-plus`) uses its own `plugin-data/hermes-plus-plus/settings.json` and SQLite state for local-operator mode routing, MoA panels, Shannon director briefs and SWE role rosters; it never runs in worker or delegated contexts. Hermes owns authentication, the chat session, tool policy, the dispatcher and board. The optional Windows helper checks the active or explicitly selected profile; it is not a plugin. No plugin needs a background process.

```text
selected project files --> owner index --> Context SQLite (private)
                                                |
trusted local chat -- project_context_read -----+--- bounded evidence
       |                                            |
       +-- project_flow: plan / draft <-------------+
       |          |
       |          +-- Project Flow SQLite: draft, revision, job map, reviews
       |                            |
       +-- human /pflow review -> approve -> parked native Kanban cards
                                             |
                                      human advance
                                             |
                         existing dispatcher -> separate job directories
                                             |
                           inspect -> human accept -> next eligible wave
                                             |
                               reviewed outputs, no automatic merge
```

## Where to look in the source

| Question | Module | Boundary |
| --- | --- | --- |
| Can a caller read or append? | Context `native.py`, `config.py` | Configured identity, exact root or task workspace and tool mode; the owner API is privileged. |
| What can be retrieved? | `index.py`, `retrieval.py`, `safety.py` | Allowlisted text, stale-file checks, ranked excerpts or metadata. Retrieved text is untrusted. |
| Where is progress saved? | `store.py`, `journal.py`, `core.py` | Local SQLite, scoped records, revision checks and checkpoint head IDs. No board transitions. |
| Who can act on a draft? | Flow `native.py`, `control.py`, `engine.py` | The model proposes. The operator command handles approval and control; worker hooks are defense in depth. |
| How are jobs released? | `board.py`, `work.py`, `guard.py`, `views.py` | Hermes tools, separate staged directories, review of output and explicit release. No direct board writes from the plugin outside the host API. |
| Is there a separate inference engine? | `codex.py` | Optional proposal path only. Ordinary routes use the configured Hermes runtime. |
| Who may run security probes? | Red-team Ops `native.py`, `policy.py`, `engine.py` | Local-operator-only tool; exact scope, expiry, rate/request caps, serialized runs, one-use permits for non-loopback targets, redacted evidence. |
| Who chooses model roles or MoA advice? | Hermes+++ `native.py`, `router.py`, `client.py`, `state.py` | Local-operator-only tool and `/mode` command; worker/delegated/cron/messaging refusal, bounded timeout/retries, explicit fallback chains, role facts in a local store. Model output is advice, not approval. |
| Who checks installed files? | `windows/augmentor_lifecycle.py` | Desktop-active or explicit profile, CLI profile identity, local plugin data, release fingerprints, approvals, playbook skill presence and version checks. Board idleness is a best-effort local observation, not a lock. |
| How does the DeepSeek Harness port work? | `dsh-bundle/hermes-augmentor/` (`index.js`, `client.js`, `src/*.js`) | Native DSH bundle (`^0.3.0-rc.4`) storing atomic JSON state under `$DSH_PROFILE_DIR/.hermes-augmentor/`. Enforces human `/pflow` approval/acceptance gates, `ctx.sessions` delegated-subagent guards, secret filters, and on-demand Playwright MCP via `dsh-mcp-manager`. See [DSH Plugin](DSH-PLUGIN.md). |

## Failure and recovery model

A project has one current plan. A draft revision, approval digest, output review token and Context checkpoint head are **different identifiers**. A plan digest authorizes parking the reviewed revision, not execution or acceptance. Changes to files or state can invalidate an inspection. A completed card alone does not entitle a dependent job to consume its outputs.

The local database, board and filesystem cannot commit together. A lost provider reply or interrupted command might have already changed one of them. Inspect the board, audit and staged files before retrying. Stop admission on mismatches; never create replacement cards automatically. Pause does not kill processes. Preserve the project inputs, staging directory, both data directories and board together for recovery. Never restore one side and blindly resume the other.

The working directories separate inputs and outputs, **not Windows accounts or privileges**. Independent jobs can still share a provider, host and filesystem access. An actual sandbox requires host enforcement. See [Security](../SECURITY.md), [Context internals](../flow/upstream/ARCHITECTURE.md), [Flow operations](../flow/OPERATIONS.md) and [Lifecycle](../windows/LIFECYCLE.md).
