# Red-team Ops 1.0.0

An optional Hermes plugin for **authorized, bounded and non-destructive** security testing. It registers the `redteam_ops` model tool, the `/redteam` local-operator command and the `redteam-ops:guide` skill. Python standard library only; no shell, external scanner, credential attack or persistence mechanism is invoked.

## Default post-install state

`settings.json` under `<profile>/plugin-data/redteam-ops/` ships with:

- `local-lab`: authorized loopback targets only (`127.0.0.1`, `::1`, `localhost`), expiring `2027-01-15T23:59:59Z`, at most 16 requests, 2 requests/second, 3-second timeout, 16 KiB body cap. `auto_probe` is true only because the engagement is loopback-only.
- `external-example-disabled`: `authorized: false`; a template and a refusal path, not permission to test `example.com`.

The loopback port list is `80, 443, 8000, 8080`; adjust it locally for the service under test. The functional default is intentionally inert against remote hosts.

## Modules

| Module | What it checks | Boundary |
| --- | --- | --- |
| `tcp` | TCP connect and a short banner excerpt | Exact target; configured ports only; one run per engagement |
| `http` | Status, allowlisted headers, missing security headers, cookie flags and a redacted body excerpt | GET only; configured path; no redirects followed |
| `tls` | Protocol, cipher and certificate summary | Configured target/port; verification policy is explicit |
| `sqli` | Harmless quote/error indication on one configured parameter | Two GET payloads; a lead, never proof or data extraction |
| `xss` | Harmless marker reflection on one configured parameter | Marker only; no script or browser execution |

A finding is **untrusted evidence**, not an exploit. Review all `review_required` results manually. The evidence store is private local JSON under `<profile>/plugin-data/redteam-ops/evidence/`; common credential patterns and cookie values are redacted or omitted.

## Commands and permits

From a local CLI, TUI or Desktop operator session:

```text
/redteam local-lab status
/redteam local-lab authorize
/redteam local-lab revoke
```

`authorize` creates a single-use, 600-second permit bound to the engagement and its exact policy digest. It prints the token once. Non-loopback runs without `auto_probe` require that permit in `redteam_ops(op="run", engagement=..., permit=...)`. Consuming a permit is atomic; replay, policy drift, expiry, active-run overlap and missing permits are refused. The model cannot call `authorize` or `revoke`, cannot run from delegated children, messaging surfaces or Kanban workers, and cannot broaden the exact host list.

For a new external engagement, copy the disabled template to a new ID, set `authorized: true` only after recording the real authorization reference, use an expiry no more than 31 days ahead, and set `network` to `private` or `public` as applicable. `loopback` rejects resolved non-loopback addresses; `private` rejects global addresses; `public` rejects private or loopback resolution. CIDR ranges and wildcard domains are not accepted. Choose the narrowest ports, paths, parameters and modules.

## Verification

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ..\tools\test-windows.ps1 -IncludeNative
```

Or run only this plugin's checks from the repository root:

```powershell
python -I -B -X utf8 -W error -m unittest discover -s redteam\tests -v
```

Tests use a temporary Hermes home and ephemeral loopback HTTP server. They do not contact an external target. The native suite confirms registration, operator permit flow, loopback TCP/HTTP/SQLi/XSS probes, replay refusal, worker/delegation denial and evidence redaction.

This plugin is not an OS sandbox. It restricts only calls made through its own tool and command; another shell or same-account process is outside its control. Keep Hermes `approvals.mode` at `manual` or `smart`.
