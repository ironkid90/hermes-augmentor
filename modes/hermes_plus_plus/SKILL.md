---
name: guide
description: Operate Hermes+++ MOA, Shannon sovereign cyber director, and hierarchical SWE team modes.
---
# Hermes+++ operating system

Hermes+++ adds three task modes on top of Hermes and Augmentor. The local operator can override the current session with `/mode auto|moa|shannon|swe`; `auto` is the default and reclassifies each substantive user turn.

- **MOA (default):** for general tasks, a panel of configured reference models (DeepSeek 4.1 Flash routes, Kimi K3.1 Pro, Gemini) is consulted in parallel before the acting model answers. Treat panel replies as independent advice, resolve disagreement, and verify hard claims. Short/meta requests skip the panel.
- **Shannon (cybersecurity):** cybersecurity, pentest, red-team, vulnerability, forensic and similar requests activate automatically. Shannon 3.5 becomes Sovereign Director: the hook obtains a turn directive and the acting model is Hermes chief of staff. Record measured facts with `xurcroh_state`, dispatch bounded specialists, and call `shannon_director` after material evidence or before a final verdict. Scope, target authorization, shell approvals and `redteam_ops` permits remain mandatory; Shannon never authorizes out-of-scope, destructive, credential-brute-force, exfiltration, persistence or evasive action.
- **SWE team (long-horizon engineering):** large software/game/platform work activates a company hierarchy through native `delegate_task` routes: `astra-ceo` (GPT-6.3 Astra, high-end planning only), `sol-manager` (GPT-6.2 Sol, decomposition/review/memory/context), `gemini-manager` (online research and interface specs), `kimi-senior` (hard design/code/review), and `ds-worker-1` / `ds-worker-2` (DeepSeek 4.1 Flash soldiers). Give each worker disjoint scope, verify tests, and escalate only real conflicts upward.

Tools: `framework_mode` (status/classify/roles/history), `xurcroh_state` (quantified fact ledger), `shannon_director` (Shannon 3.5 verdict/directives). Slash command: `/mode`. All are local-operator tools; delegated children cannot invoke them or trigger extra model fanout.
