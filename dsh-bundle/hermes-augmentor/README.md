# @local/hermes-augmentor

Hermes Augmentor orchestration bundle for DeepSeek Harness (`^0.3.0-rc.4`).

## Included Capabilities

1. **Scoped Project Context (`augmentor_context`)** — allowlisted file indexing with SHA-256 staleness detection, byte-budgeted snippet + journal search, secret filtering, and compare-and-set task checkpoints (`configure`, `index`, `search`, `save`, `checkpoint`, `resume`, `inspect`).
2. **Human-Gated Multi-Agent DAG Flow (`augmentor_flow` + `/pflow`)** — topological task graph drafting with disjoint write sets and a single final QA sink; human operator controls `review`, `approve <DIGEST>`, `advance`, `inspect <KEY>`, `accept <KEY> <TOKEN>`, `pause`, `resume`, `retry`, `cancel`, `new`, and `audit`.
3. **Operating Modes & Fact Ledger (`augmentor_mode`, `augmentor_facts` + `/mode`)** — deterministic prompt classification (`moa`, `swe`, `shannon`) tuned to your DSH `gemini` + `subagent_codex` model catalog, with a quantified fact ledger (`xurcroh_state`-inspired).
4. **Bundled Skills** — `augmentor-playbook`, `augmentor-flow`, `augmentor-modes`, `augmentor-cua-browser`.
5. **Playwright MCP Server (`playwright`)** — on-demand `@playwright/mcp@latest --browser chrome` stdio MCP server managed by `dsh-mcp-manager`.
6. **Composer Dock Indicator** — subtle theme-token pill below the composer showing Augmentor and its slash commands (`/mode`, `/pflow`).

## State & Trust Boundaries

- Local state is stored as atomic JSON files under `$DSH_PROFILE_DIR/.hermes-augmentor/`.
- Delegated subagents cannot draft top-level flows or reclassify root session mode.
- Sensitive strings (API keys, bearer tokens, private keys) are rejected on write.
- No automatic merge, publish, or external send occurs without explicit operator approval.
