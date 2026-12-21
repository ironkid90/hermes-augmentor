# Augmentor v2 readiness record

## Confirmed root causes addressed

- Hosted-room failures were recorded as five consecutive stale provider attempts. A
  successful HTTP 200 with no visible assistant content now fails the tool guard and
  cannot silently consume a fallback slot.
- Hindsight local-daemon startup timed out repeatedly. `dot-staging` now uses the
  local memory boundary and project ledger, so its user-facing turns do not depend on
  the external daemon. `default`/`hermes` and `agent2` retain their Hindsight policy,
  with Augmentor-owned writes constrained to the owning profile.
- Root fallback configuration used retired Orca `deepseek-v4.1-flash-free` and
  retired NVIDIA `z-ai/glm-5.3`. The active root fallback was corrected to the
  current Orca 1214 free route and the retired NVIDIA fallback was removed.
- `agent2` was using Orca as its primary despite verified successful TokenRouter
  output. Its primary now uses TokenRouter `deepseek-v4.1-flash-1214-free`.
- Root Gemini URL sources were inconsistent. `.env` and the credential-pool URL are
  now canonical `http://127.0.0.1:8045/v1` values.

## V2 implementation

`plugin_installer.py`, `context_mgr.py`, `memory_guard.py`, `tool_guard.py`, and
`resilience.py` add profile-scoped atomic lifecycle operations, context budgets and
handoffs, Option-A memory boundaries, schema/model checks, quarantine and rollback,
bounded transient retries, stale-PID reporting, and fail-closed approval timeouts.

## Verification

```text
python -B -m unittest discover -s tests
Ran 50 tests ... OK
python -B -m augmentor.hygiene --root %LOCALAPPDATA%\hermes
RESULT: OK
python -B -m augmentor.doctor --profile ...\profiles\dot-staging --live --json
models/chat/stream/tools: PASS, result OK
```

The three profile configs, SOUL contracts, and plugin trees were intentionally
updated under the approved scope, with timestamped backups and install receipts.
The shared gateway was not restarted. Its current process is alive and the doctor
reports only expected config drift until the next coordinated restart. No restart
was attempted during this hardening pass.
