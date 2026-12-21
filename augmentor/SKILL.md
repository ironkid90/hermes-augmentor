---
name: augmentor-guide
description: "Use the unified Augmentor plugin: routing doctor, evidence-gated ledger and delegation briefs."
---

# Hermes Augmentor (unified)

One plugin with lifecycle, context, memory, tool, routing, health, and evidence guards reachable through the `augmentor` tool or the CLI.

## Ops

| op | purpose |
|----|---------|
| `audit` | Show the three Gemini base-URL sources (`config.yaml model.base_url`, `.env GEMINI_BASE_URL`, `auth.json credential_pool.gemini[*].base_url`) and whether they agree on `http://127.0.0.1:8045/v1`. |
| `doctor` | Audit + gateway drift + (with `live: true`) `/v1/models`, `/v1/chat/completions`, SSE streaming, tool calling for the requested model. Fails when the model echo shows another model answered. |
| `probe` | Live end-to-end probe of one model (`gemini-4-neon` default) and record its health. |
| `health` | Per-model breaker state (closed / open / half_open). |
| `plan` | Create a durable ledger project from `goal` + dependency-ordered `steps` (`title`, `scope`, `needs`). Rejects scope conflicts and cycles. |
| `next` / `start` / `complete` / `fail` | Drive the ledger. `complete` needs evidence records with `kind`, `command`, `exit_code` (0). Failures are retried at most once, then the step blocks. |
| `snapshot` | Ledger counts, remaining steps, next ready step. |
| `brief` | Validate + render a worker brief (objective, acceptance, scope, owner). |
| `context_compact` / `context_checkpoint` | Enforce a token budget and write rollback-safe context or handoff checkpoints. |
| `memory_status` / `memory_write` | Inspect profile ownership and write only inside the owning profile or ledger, with redaction. |
| `tool_preflight` / `tool_assert` | Validate tool availability and arguments, then reject empty or wrong-model provider responses. |
| `plugin_doctor` / `plugin_install` | Check or repair the profile-scoped Desktop/CLI installation atomically. |

## Operational CLI (operator only — the model cannot rewrite config)

```bash
python -m augmentor.doctor --profile "$HERMES_HOME" --live      # full check
python -m augmentor.doctor --profile "$HERMES_HOME" --fix       # backup + canonicalise URLs
python -m augmentor.install --home "$HERMES_HOME"               # install/enable this plugin
python -m augmentor.install --home "$HERMES_HOME" --repair      # repair + clean known stale caches
```

## Rules

- Never claim a step done without a recorded command and its exit code.
- A `200` from a fallback provider is not success: check the model echoed in the response (`doctor` does).
- A `200` with no visible assistant content is an empty response and must advance to a classified fallback.
- Retry only transient 429/502/503/504 or connection failures. Credentials, malformed requests, and route errors fail fast.
- Checkpoint files and ledgers are written atomically. Corrupt JSON/SQLite is quarantined before recovery.
- `dot-staging` writes local memory and ledger state only. Cross-profile memory writes are rejected.
- 404 `/chat/completions` or `/v1/v1/...` = local routing bug. 502/503 = upstream model/account problem.
- After changing any URL source, an isolated probe first, then a coordinated gateway restart.
