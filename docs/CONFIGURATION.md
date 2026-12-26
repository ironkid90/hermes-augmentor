# Configuration reference

Each Hermes profile owns its installed plugin data. Resolve the intended profile with `hermes config path` or `hermes -p PROFILE config path`; below, `<home>` means that profile's directory, **not** the repository. Keep per-machine files private. Use JSON with UTF-8 encoding, unique keys, no comments and absolute native paths such as `C:/Work/shop`. Make backups with writers stopped before changing configuration. Do not rename or relocate a project in an active run.

| Under `<home>` | Purpose |
| --- | --- |
| `plugins/project-context/` and `plugins/project-flow/` | Trusted release code only. No project secrets, global configuration or test suite here. |
| `plugin-data/project-context/settings.json` | Context file selection, store identity, task mappings and permissions. |
| `plugin-data/project-flow/settings.json` | Plan policy, routes, workspace staging, optional integrations and limits. |
| `plugin-data/redteam-ops/settings.json` | Explicit engagements: exact targets, ports, paths, parameters, modules, expiry, authorization reference, rate/request caps and loopback-only `auto_probe`. |
| `plugin-data/hermes-plus-plus/settings.json` | Local-operator Hermes+++ routing: provider base URLs and key **environment-variable names** (never keys), MoA panel/fallbacks, Shannon director and SWE roles. Refuses worker/delegated/cron/messaging contexts. |
| `skills/<name>/SKILL.md` | Auto-discovered Hermes skills. The repository ships `augmentor-playbook` (offered with the Augmentor toolsets and preloaded by `start`) and `augmentor-launcher-selftests`; install/update with `tools/install_skill.py` or the staged copy step. |
| `plugin-data/…` | Private SQLite state, permits, redacted security evidence and sidecars. Not distributable. Even some status calls can initialize a database or perform retention. |
| `config.yaml` | Managed by Hermes. Inspect plugin registration and toolsets through the CLI. No replacement config is shipped. |

## The generated shop example

[Stage](../tools/stage.py) creates **examples for the current Windows user**, not for the location of the stage. Both files use `version: 1`, `projects.shop`, board `augmentor-acceptance` and root `%USERPROFILE%\augmentor-acceptance\shop` (expanded in JSON). Its sibling `shop-staging` is distinct from installation staging. The board must already exist before use. Never put another repository, instructions or credentials in job staging.

| Setting | Generated value | Reason |
| --- | --- | --- |
| Context `slot`, `retention_days`, `budget` | `local`, `90`, `4096` | Private store selection, retention policy and maximum response budget in bytes. Changing slot changes stores, not just the label. |
| `files`, `tools`, `tasks`, `metadata_only` | `["spec.txt"]`, `read`, `{}`, `false` | Only the sample spec is indexed. Bounded text excerpts are possible. No worker mappings or native appends. |
| Flow `seed`, `context` | `["spec.txt"]`, `true` | Explicit input copy; optional project query retrieves up to two results within a 1536-byte request. An excerpt can enter a plan and job handoff. |
| `routes` | `build` and `verify` use `hermes` / `default` | Check that both routes exist and are authorized. Two labels do not imply two independent reviewers. |
| `parallel`, `tries`, `seconds` | `1`, `2`, `900` | One admission slot, at most two controller admissions per job including the first, 900 seconds per native run. Not provider spending limits. |
| `advice`, `controls` | `false`, `{}` | No optional advice or desktop controls. No Codex route. |

The standalone templates use **different** defaults: [Context](../flow/upstream/settings.example.json) starts at `tools: off`; [Flow](../flow/settings.example.json) uses board `default`, `context: false` and 600 seconds. Do not paste either into an existing paired setup. Staging does not upgrade a current installation.

### Red-team engagement settings

[Red-team settings](../redteam/settings.example.json) contain `local-lab` (loopback only, `auto_probe: true`, expires 15 January 2027) and `external-example-disabled` (`authorized: false`). For a real external engagement, create a new ID and record the authorization reference, exact hostnames or IPs (no CIDR/wildcards), narrow ports/paths/parameters/modules, `network` as `private` or `public`, expiry at most 31 days ahead, `auto_probe: false`, and `rate_per_second`/`max_requests` caps. Configure the target service's actual loopback port locally before probing it. Non-loopback runs require a fresh `/redteam ENGAGEMENT authorize` permit. Do not weaken scope to pass a test.

When the Desktop active profile is `agent2`, configure `agent2` explicitly; the launcher checks that profile's plugin data, toolsets and approvals. If more than one profile is used, prefer a dedicated route profile in each Flow `settings.json` rather than assuming the default worker profile.

### Hermes+++ routing settings

[`modes/settings.example.json`](../modes/settings.example.json) is the reviewed starting point for
`plugin-data/hermes-plus-plus/settings.json`. It keeps provider key **names** (for example
`TOKENROUTER`/`NVIDIA` environment variables) rather than secret values, removes the retired Orca
free aliases and re-homes `ds-worker-2` to the TokenRouter pair. The plugin refuses worker, delegated,
cron and messaging sessions; its `/mode` command is operator-only. It works on Hermes Desktop and CLI:
local-operator surfaces are `cli`, `tui`, `desktop`, `gui`, `local` and empty, Desktop gateway keys
(`agent:<profile>:local:dm:local-…`) and `local-…` ids share one session row, and the `gui` source maps
to the `desktop` entry in `network.allowed_platforms`. Auto mode is the default; `/mode <mode>` sets a
sticky override and `/mode auto` resumes automatic classification. Live routing changes belong in a
reviewed patch after backup, idle checks and operator approval — never a blind copy from a worker.
Hermes+++ `settings.json` is validated by the launcher before health, compatibility or start.

## Adapting a project

1. Choose a new ID, an existing dedicated board, a real project root and a different empty local job directory. Keep them outside the profile and separate from other projects. Use the **same** ID, board and root in both settings files. The supplied Windows `start` targets only the generated `shop` layout. For another project use the supported local chat surface at that exact root.
2. Start with minimal, plain UTF-8 files and no secrets, traversal, links or device names. `files` governs indexing; `seed` governs copying. They need not be identical, and both are disclosure decisions. Re-index when inputs change and redraft if reviewed content is stale.
3. Context mode `off` denies native access, `read` permits scoped reads, and `append` permits authorized task records. A task needs its actual board ID and exact workspace binding. For a separate approved worker experiment only, inspect the [worker template](../flow/upstream/settings.worker.example.json) and [API](../flow/upstream/API.md). Never invent task IDs or give a worker the owner CLI. No bindings are automatic.
4. Select existing, least-privileged worker profiles. To pin a model, specify the approved provider and model together. Flow ranges: `parallel` 1–4, `tries` 1–3 and `seconds` 30–3600. Set dispatcher and provider limits independently. For advice, Codex and computer use, read the [full policy](../flow/OPERATIONS.md) and obtain separate authorization first.
5. Revalidate, inspect toolset selection on the intended platform, start a fresh session, verify a known citation and test denied access in isolation. Freeze settings until work has stopped and outputs have been archived.

## DeepSeek Harness (DSH) bundle configuration

When running `@local/hermes-augmentor` in DeepSeek Harness (`dsh-bundle/hermes-augmentor/`), bundle defaults live in `dsh-bundle/hermes-augmentor/cordis.patch.yml` (`defaultMode`, `minPanelChars`, `maxContextBudgetBytes`, `maxParallelJobs`, and the `mcp-server-playwright` server row). Override them in your DSH profile's `cordis.patch.yml`; runtime state is written atomically to `$DSH_PROFILE_DIR/.hermes-augmentor/`. See [DSH Plugin](DSH-PLUGIN.md).
