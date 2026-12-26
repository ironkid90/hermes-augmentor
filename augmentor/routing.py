"""Gemini / Antigravity Tools routing guard for Hermes Augmentor.

Stdlib only. Values returned are URLs, paths and hashes -- never secrets.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .evidence import redact
from .resilience import pid_alive

AGY_HOSTS = {"127.0.0.1", "localhost", "::1"}
AGY_PORT = 8045
CANONICAL_AGY_BASE = "http://127.0.0.1:8045/v1"

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# --------------------------------------------------------------------------- URLs


def is_agy_url(url: str | None) -> bool:
    """True when *url* points at the local Antigravity Tools proxy port."""
    try:
        parts = urlsplit((url or "").strip())
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False
    return host in AGY_HOSTS and port == AGY_PORT


def canonicalize(url: str | None) -> str:
    """Return *url* with exactly one trailing ``/v1`` for the Antigravity proxy.

    Non-proxy URLs keep their path (only a trailing slash is stripped).
    """
    u = (url or "").strip()
    if not u:
        return ""
    if not is_agy_url(u):
        return u.rstrip("/")
    u = u.rstrip("/")
    while u.endswith("/v1/v1"):
        u = u[: -len("/v1")]
    if not u.endswith("/v1"):
        u += "/v1"
    # one canonical spelling for the loopback proxy host
    u = re.sub(r"^(https?://)(localhost|\[::1\])(?=[:/])", r"\g<1>127.0.0.1", u, flags=re.IGNORECASE)
    return u


def join_endpoint(base_url: str, path: str) -> str:
    """Join an OpenAI-compatible *path* onto *base_url* without duplicating ``/v1``."""
    base = canonicalize(base_url) if is_agy_url(base_url) else (base_url or "").strip().rstrip("/")
    p = "/" + (path or "").lstrip("/")
    if p.startswith("/v1/"):
        p = p[len("/v1"):]
    return base if p == "/" else base + p


# --------------------------------------------------------------------------- audit


def _read_env_map(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _model_base_url_from_yaml(text: str):
    """Return (value, line_number_1based) for model.base_url in a config.yaml text."""
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text) or {}
        model = data.get("model") if isinstance(data, dict) else None
        value = str(model.get("base_url") or "").strip() if isinstance(model, dict) else ""
    except Exception:
        value = ""
    lines = text.splitlines()
    line_no = 0
    in_model = False
    for i, line in enumerate(lines, 1):
        if re.match(r"^model:\s*$", line):
            in_model = True
            continue
        if in_model:
            if re.match(r"^\S", line):
                break
            m = re.match(r"^\s+base_url:\s*(.+?)\s*$", line)
            if m:
                line_no = i
                if not value:
                    value = m.group(1).strip().strip('"').strip("'")
                break
    return value, line_no


GEMINI_PROVIDERS = {"gemini", "google", "google-gemini", "google-ai-studio"}


def _model_provider_from_yaml(text: str) -> str:
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text) or {}
        model = data.get("model") if isinstance(data, dict) else None
        return str(model.get("provider") or "").strip().lower() if isinstance(model, dict) else ""
    except Exception:
        pass
    lines = text.splitlines()
    in_model = False
    for line in lines:
        if re.match(r"^model:\s*$", line):
            in_model = True
            continue
        if in_model:
            if re.match(r"^\S", line):
                break
            m = re.match(r"^\s+provider:\s*(.+?)\s*$", line)
            if m:
                return m.group(1).strip().strip('"').strip("'").lower()
    return ""


def audit_profile(profile_dir: str | os.PathLike) -> dict:
    """Read the three URL sources of a Hermes profile and report consistency.

    Profiles that do not use the Gemini/Antigravity route are reported as not applicable
    instead of failing: the guard only binds profiles that actually route through the proxy.
    """
    p = Path(profile_dir)
    sources: dict[str, dict] = {}

    cfg_path = p / "config.yaml"
    cfg_text = cfg_path.read_text(encoding="utf-8", errors="replace") if cfg_path.exists() else ""
    cfg_val, cfg_line = "", 0
    if cfg_path.exists():
        cfg_val, cfg_line = _model_base_url_from_yaml(cfg_text)
    provider = _model_provider_from_yaml(cfg_text)
    sources["config.yaml"] = {
        "file": str(cfg_path),
        "key": "model.base_url",
        "values": [cfg_val] if cfg_val else [],
        "line": cfg_line,
        "present": bool(cfg_val),
        "mtime": cfg_path.stat().st_mtime if cfg_path.exists() else None,
    }

    env_path = p / ".env"
    env = _read_env_map(env_path)
    env_val = env.get("GEMINI_BASE_URL", "")
    sources[".env"] = {
        "file": str(env_path),
        "key": "GEMINI_BASE_URL",
        "values": [env_val] if env_val else [],
        "present": bool(env_val),
        "mtime": env_path.stat().st_mtime if env_path.exists() else None,
    }

    auth_path = p / "auth.json"
    auth_vals: list[str] = []
    if auth_path.exists():
        try:
            auth = json.loads(auth_path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            auth = {}
        pool = auth.get("credential_pool") if isinstance(auth, dict) else None
        rows = pool.get("gemini") if isinstance(pool, dict) else None
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get("base_url"):
                    auth_vals.append(str(row["base_url"]).strip())
    sources["auth.json"] = {
        "file": str(auth_path),
        "key": "credential_pool.gemini[*].base_url",
        "values": auth_vals,
        "present": bool(auth_vals),
        "mtime": auth_path.stat().st_mtime if auth_path.exists() else None,
    }

    issues: list[str] = []
    for name, src in sources.items():
        for url in src["values"]:
            if is_agy_url(url) and canonicalize(url) != url:
                issues.append(f"{name}: {src['key']} is not canonical ({url!r})")

    raw_agy = [u for s in sources.values() for u in s["values"] if is_agy_url(u)]
    applicable = provider in GEMINI_PROVIDERS or bool(raw_agy)
    consistent = (bool(raw_agy) and all(u == CANONICAL_AGY_BASE for u in raw_agy)) if applicable else True
    if applicable and raw_agy and not consistent:
        issues.append("sources disagree on the Antigravity proxy base URL")
    if applicable and not sources["config.yaml"]["present"]:
        issues.append("config.yaml: model.base_url is missing")

    return {
        "profile": str(p),
        "expected": CANONICAL_AGY_BASE,
        "provider": provider,
        "applicable": applicable,
        "sources": sources,
        "consistent": consistent,
        "issues": issues,
    }


def format_audit(audit: dict) -> str:
    rows = [f"profile: {audit['profile']}", f"expected: {audit['expected']}"]
    for name, src in audit["sources"].items():
        val = ", ".join(src["values"]) if src["values"] else "<absent>"
        rows.append(f"  {name:11s} {src['key']:32s} = {val}")
    rows.append(f"consistent: {audit['consistent']}")
    for issue in audit["issues"]:
        rows.append(f"  issue: {issue}")
    return "\n".join(rows)


# --------------------------------------------------------------------------- fix


def _backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    n = 1
    while dest.exists():
        dest = path.with_name(f"{path.name}.bak-{stamp}-{n}")
        n += 1
    shutil.copy2(path, dest)
    return dest


def _unified(before: str, after: str, name: str) -> str:
    diff = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=f"{name} (before)", tofile=f"{name} (after)",
    )
    return "".join(diff)


def apply_fix(profile_dir: str | os.PathLike, dry_run: bool = False) -> list[dict]:
    """Rewrite every Antigravity URL in the three sources to the canonical /v1 form.

    Each changed file is backed up first. Returns change records with a diff.
    """
    p = Path(profile_dir)
    changes: list[dict] = []

    # config.yaml -- line-level edit under the model: block
    cfg_path = p / "config.yaml"
    if cfg_path.exists():
        text = cfg_path.read_text(encoding="utf-8", errors="replace")
        value, line_no = _model_base_url_from_yaml(text)
        if value and is_agy_url(value) and canonicalize(value) != value:
            lines = text.splitlines(keepends=True)
            old_line = lines[line_no - 1]
            new_line = re.sub(r"(base_url:\s*)(\S+?)\s*$", lambda m: m.group(1) + canonicalize(value), old_line, count=1)
            if not new_line.endswith("\n") and old_line.endswith("\n"):
                new_line += "\n"
            lines[line_no - 1] = new_line
            after = "".join(lines)
            change = {
                "file": str(cfg_path), "old": value, "new": canonicalize(value),
                "backup": None, "diff": redact(_unified(text, after, "config.yaml")),
            }
            if not dry_run:
                change["backup"] = str(_backup(cfg_path))
                cfg_path.write_text(after, encoding="utf-8")
            changes.append(change)

    # .env -- GEMINI_BASE_URL line
    env_path = p / ".env"
    if env_path.exists():
        text = env_path.read_text(encoding="utf-8", errors="replace")
        env = _read_env_map(env_path)
        value = env.get("GEMINI_BASE_URL", "")
        if value and is_agy_url(value) and canonicalize(value) != value:
            new_text = re.sub(
                r"(?m)^(GEMINI_BASE_URL\s*=\s*)(\S+?)\s*$",
                lambda m: m.group(1) + canonicalize(value),
                text, count=1,
            )
            change = {
                "file": str(env_path), "old": value, "new": canonicalize(value),
                "backup": None, "diff": redact(_unified(text, new_text, ".env")),
            }
            if not dry_run:
                change["backup"] = str(_backup(env_path))
                env_path.write_text(new_text, encoding="utf-8")
            changes.append(change)

    # auth.json -- credential_pool URL fields, done as a targeted text replace
    auth_path = p / "auth.json"
    if auth_path.exists():
        text = auth_path.read_text(encoding="utf-8", errors="replace")
        new_text = text
        replaced: list[tuple[str, str]] = []
        try:
            auth = json.loads(text)
        except Exception:
            auth = {}
        pool = auth.get("credential_pool") if isinstance(auth, dict) else None
        rows = pool.get("gemini") if isinstance(pool, dict) else None
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                old = str(row.get("base_url") or "").strip()
                if old and is_agy_url(old) and canonicalize(old) != old:
                    new = canonicalize(old)
                    needle = f'"base_url": "{old}"'
                    if needle in new_text:
                        new_text = new_text.replace(needle, f'"base_url": "{new}"')
                        replaced.append((old, new))
        if replaced:
            try:
                json.loads(new_text)  # parses before we accept the edit
            except Exception:
                new_text = text
                replaced = []
        if replaced:
            change = {
                "file": str(auth_path), "old": replaced[0][0], "new": replaced[0][1],
                "backup": None, "diff": redact(_unified(text, new_text, "auth.json")),
            }
            if not dry_run:
                change["backup"] = str(_backup(auth_path))
                auth_path.write_text(new_text, encoding="utf-8")
            changes.append(change)

    return changes


# --------------------------------------------------------------------------- gateway


def _parse_start_time(value) -> float | None:
    """gateway.lock start_time is unix seconds scaled by 100 on this host; accept others."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    for div in (1_000_000.0, 1_000.0, 100.0, 1.0):
        t = v / div
        if 1.0e9 < t < 4.0e9:  # 2001-09 .. 2096
            return t
    return None


def gateway_status(profile_dir: str | os.PathLike) -> dict:
    """Report the gateway recorded in gateway.lock and whether config changed after it started."""
    p = Path(profile_dir)
    lock = p / "gateway.lock"
    out: dict = {
        "lock": str(lock), "exists": lock.exists(), "pid": None, "kind": None,
        "started_at": None, "drift": False, "newer_files": [], "pid_alive": None, "stale": False,
    }
    if not lock.exists():
        return out
    try:
        data = json.loads(lock.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        out["detail"] = "unreadable lock"
        return out
    out["pid"] = data.get("pid")
    out["pid_alive"] = pid_alive(data.get("pid"))
    out["stale"] = out["pid_alive"] is False
    out["kind"] = data.get("kind")
    out["hermes_home"] = data.get("hermes_home")
    start = _parse_start_time(data.get("start_time"))
    if start is None:
        out["detail"] = "unrecognised start_time"
        return out
    out["started_at"] = datetime.fromtimestamp(start).astimezone().isoformat(timespec="seconds")
    # auth.json is rewritten by credential-pool bookkeeping on every request (request_count etc.),
    # so it cannot signal config drift; only the two static config files can.
    for name in ("config.yaml", ".env"):
        f = p / name
        if f.exists() and f.stat().st_mtime > start:
            out["newer_files"].append(name)
    out["drift"] = bool(out["newer_files"])
    return out


# --------------------------------------------------------------------------- live probe


def _http(method: str, url: str, payload=None, headers: dict | None = None, timeout: float = 30):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read()
        except Exception:
            return exc.code, b""
        finally:
            exc.close()
    except Exception as exc:  # connection refused, timeout, ...
        return 0, str(exc).encode("utf-8", "replace")


def _http_retry(method: str, url: str, payload=None, headers: dict | None = None, timeout: float = 30,
                retries: int = 2, backoff: float = 0.25):
    """Retry only transient proxy/upstream outcomes, never auth or route errors."""
    last = (0, b"")
    for attempt in range(max(0, int(retries)) + 1):
        last = _http(method, url, payload, headers=headers, timeout=timeout)
        if last[0] not in (0, 429, 502, 503, 504) or attempt >= retries:
            return last
        time.sleep(max(0.0, float(backoff)) * (2 ** attempt))
    return last


def model_matches(requested: str, returned: str | None) -> bool:
    """True when *returned* is the requested model, tolerating an effort suffix.

    Antigravity Tools answers for ``gemini-4-neon`` with ``model: gemini-4-neon-high``.
    """
    req = (requested or "").strip().lower().split("/")[-1]
    got = (returned or "").strip().lower().split("/")[-1]
    if not req or not got:
        return False
    return got == req or got.startswith(req + "-") or req.startswith(got + "-")


def _short(text: bytes, limit: int = 160) -> str:
    s = text.decode("utf-8", "replace") if isinstance(text, (bytes, bytearray)) else str(text)
    s = " ".join(s.split())
    return s if len(s) <= limit else s[:limit] + "..."


def _visible_content(data: dict) -> str:
    """Extract usable assistant text. Reasoning-only 200s remain empty."""
    try:
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        return str(message.get("content") or "")
    except (AttributeError, IndexError, TypeError):
        return ""


def probe(base_url: str, model: str = "gemini-4-neon", api_key: str | None = None,
          timeout: float = 30, max_tokens: int = 32, run_tools: bool = True,
          retries: int = 2, retry_backoff: float = 0.25) -> dict:
    """Live end-to-end probe of an OpenAI-compatible endpoint. Never returns a key."""
    base = canonicalize(base_url)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    checks: dict[str, dict] = {}

    # 1. model catalogue
    status, body = _http_retry("GET", base + "/models", headers=headers, timeout=timeout,
                               retries=retries, backoff=retry_backoff)
    ids: list[str] = []
    if status == 200:
        try:
            ids = [str(m.get("id")) for m in json.loads(body).get("data", []) if isinstance(m, dict)]
        except Exception:
            ids = []
    checks["models"] = {
        "ok": status == 200 and model in ids,
        "status": status,
        "model_listed": model in ids,
        "detail": f"{len(ids)} models" if status == 200 else _short(body),
    }

    # 2. non-stream chat completion + model echo check (detects silent fallback)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with the single word: pong"}],
        "max_tokens": max_tokens,
        "stream": False,
    }
    status, body = _http_retry("POST", base + "/chat/completions", payload, headers=headers, timeout=timeout,
                               retries=retries, backoff=retry_backoff)
    returned, content, chat_ok = "", "", False
    if status == 200:
        try:
            data = json.loads(body)
            returned = str(data.get("model") or "")
            choice = (data.get("choices") or [{}])[0]
            content = _visible_content(data)
            chat_ok = bool(content.strip())
        except Exception:
            chat_ok = False
    matches = model_matches(model, returned) if status == 200 else False
    checks["chat"] = {
        "ok": status == 200 and chat_ok and matches,
        "status": status,
        "returned_model": returned,
        "matches": matches,
        "content": content[:80],
        "detail": ("ok" if (status == 200 and matches and chat_ok) else
                   ("empty response" if status == 200 and not chat_ok else
                   ("model echo mismatch" if status == 200 else _short(body)))),
    }

    # 3. SSE streaming
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with the single word: pong"}],
        "max_tokens": max_tokens,
        "stream": True,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + "/chat/completions", data=data, method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    chunks, done, sse_status, stream_err = 0, False, 0, ""
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            sse_status = resp.status
            for raw_line in resp:
                line = raw_line.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                body_part = line[5:].strip()
                if body_part == "[DONE]":
                    done = True
                    continue
                try:
                    obj = json.loads(body_part)
                except Exception:
                    continue
                if obj.get("choices"):
                    chunks += 1
    except urllib.error.HTTPError as exc:
        try:
            sse_status = exc.code
            stream_err = _short(exc.read())
        finally:
            exc.close()
    except Exception as exc:
        stream_err = str(exc)
    checks["stream"] = {
        "ok": sse_status == 200 and chunks >= 1 and done,
        "status": sse_status,
        "chunks": chunks,
        "done": done,
        "detail": stream_err or f"{chunks} chunks, done={done}",
    }

    # 4. tool calling round trip
    if run_tools:
        tool_payload = {
            "model": model,
            "messages": [{"role": "user", "content": "What time is it in Beirut? Use the get_time tool."}],
            "max_tokens": 64,
            "tools": [{
                "type": "function",
                "function": {
                    "name": "get_time",
                    "description": "Return the current time for an IANA timezone",
                    "parameters": {
                        "type": "object",
                        "properties": {"tz": {"type": "string"}},
                        "required": ["tz"],
                    },
                },
            }],
            "tool_choice": "auto",
        }
        status, body = _http_retry("POST", base + "/chat/completions", tool_payload, headers=headers, timeout=timeout,
                                   retries=retries, backoff=retry_backoff)
        calls: list[str] = []
        if status == 200:
            try:
                msg = ((json.loads(body).get("choices") or [{}])[0].get("message") or {})
                for call in msg.get("tool_calls") or []:
                    fn = (call or {}).get("function") or {}
                    if fn.get("name"):
                        calls.append(str(fn["name"]))
            except Exception:
                calls = []
        checks["tools"] = {
            "ok": status == 200 and "get_time" in calls,
            "status": status,
            "tool_calls": calls,
            "detail": ("ok" if "get_time" in calls else
                       ("no tool_calls in response" if status == 200 else _short(body))),
        }

    required = ["models", "chat", "stream"] + (["tools"] if run_tools else [])
    return {
        "base_url": base,
        "endpoint": base + "/chat/completions",
        "model": model,
        "checks": checks,
        "ok": all(checks[k]["ok"] for k in required),
    }
