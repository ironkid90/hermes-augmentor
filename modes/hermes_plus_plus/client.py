"""OpenAI-compatible client for the MOA advisor panel and Shannon director."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MODES = ("moa", "shannon", "swe")
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class ConfigError(RuntimeError):
    pass


class ProviderError(RuntimeError):
    pass


def load_settings(data):
    source = Path(data) / "settings.json"
    if not source.is_file() or source.resolve() != source or source.stat().st_size > 262144:
        raise ConfigError("not_configured")
    try:
        config = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        raise ConfigError("invalid_settings") from None
    if not isinstance(config, dict) or config.get("version") != 1:
        raise ConfigError("invalid_settings")
    if config.get("default_mode") not in MODES:
        raise ConfigError("invalid_default_mode")
    if not isinstance(config.get("modes"), dict) or not isinstance(config.get("providers"), dict):
        raise ConfigError("invalid_settings")
    for name, provider in config["providers"].items():
        if not isinstance(provider, dict) or not isinstance(provider.get("base_url"), str):
            raise ConfigError("invalid_provider:" + str(name))
        validate_url(provider["base_url"])
    panel = ((config["modes"].get("moa") or {}).get("panel")) or []
    if not isinstance(panel, list) or len(panel) > 8:
        raise ConfigError("invalid_moa_panel")
    director = ((config["modes"].get("shannon") or {}).get("director")) or {}
    if not isinstance(director, dict) or not director.get("provider") or not director.get("model"):
        raise ConfigError("invalid_shannon_director")
    roles = ((config["modes"].get("swe") or {}).get("roles")) or []
    if not isinstance(roles, list) or len(roles) > 16:
        raise ConfigError("invalid_swe_roles")
    return config


def validate_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.hostname:
        return url
    if parsed.scheme == "http" and parsed.hostname in LOOPBACK:
        return url
    raise ConfigError("provider_url_must_be_https_or_loopback")


def profile_home(data):
    return Path(data).parents[1]


def read_key(key_env, home):
    if not key_env:
        return ""
    value = os.environ.get(key_env)
    if value:
        return value.strip()
    source = Path(home) / ".env"
    if not source.is_file():
        return ""
    for line in source.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() != key_env:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        return value.strip()
    return ""


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""


def complete(config, home, provider_name, model, messages, timeout=25, max_tokens=600, reasoning_effort=""):
    providers = config.get("providers") or {}
    provider = providers.get(provider_name)
    if not isinstance(provider, dict):
        raise ProviderError("provider_not_configured:" + str(provider_name))
    base_url = validate_url(provider.get("base_url", "")).rstrip("/")
    key_name = str(provider.get("key_env") or "")
    key = read_key(key_name, home)
    if key_name and not key:
        raise ProviderError("missing_credential:" + key_name)
    payload = {
        "model": model, "messages": messages, "temperature": 0.2,
        "max_tokens": max(64, min(int(max_tokens), 8192)), "stream": False,
    }
    if reasoning_effort and provider_name != "nvidia":
        payload["reasoning_effort"] = str(reasoning_effort)
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": "hermes-plus-plus/1.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(
        base_url + "/chat/completions", data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=max(1, min(float(timeout), 120))) as response:
            raw = response.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"http_{exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderError("provider_connection_failed") from None
    try:
        body = json.loads(raw.decode("utf-8"))
        choice = (body.get("choices") or [])[0]
        text = _content_text((choice.get("message") or {}).get("content")).strip()
    except (ValueError, TypeError, IndexError, KeyError, AttributeError):
        raise ProviderError("invalid_provider_response") from None
    if not text:
        raise ProviderError("empty_provider_response")
    return text


def run_panel(config, home, request_text, recent_text="", timeout_override=None):
    mode_cfg = config["modes"].get("moa") or {}
    slots = [slot for slot in (mode_cfg.get("panel") or []) if isinstance(slot, dict)]
    if not slots:
        return []
    timeout = timeout_override or mode_cfg.get("reference_timeout", 20)
    max_tokens = mode_cfg.get("max_output_tokens", 450)
    context_chars = int(mode_cfg.get("context_chars", 6000))
    ask = request_text[:context_chars]
    if recent_text:
        ask = ("Recent conversation context:\n" + recent_text[:1500] + "\n\nCurrent request:\n" + ask)
    results = [None] * len(slots)

    def ask_slot(index, slot):
        label = str(slot.get("label") or slot.get("provider", "advisor"))
        role = str(slot.get("role") or "independent domain specialist")
        system = (
            f"You are the {role} advisor on the Hermes+++ Mixture-of-Agents panel. "
            "Give an independent, concise analysis: key facts, risks, recommended approach, and critical unknowns. "
            "Do not call tools, do not claim to execute actions, and do not write filler or disclaimers. "
            "Your reply advises the acting orchestrator; it is not the final user answer."
        )
        candidates = [slot] + [item for item in (slot.get("fallbacks") or []) if isinstance(item, dict)]
        errors = []
        for index_candidate, candidate in enumerate(candidates):
            provider = str(candidate.get("provider") or "")
            model = str(candidate.get("model") or "")
            if not provider or not model:
                continue
            try:
                text = complete(
                    config, home, provider, model,
                    [{"role": "system", "content": system}, {"role": "user", "content": ask}],
                    timeout=timeout, max_tokens=max_tokens,
                    reasoning_effort=str(candidate.get("reasoning_effort") or ""),
                )
                return {"label": label, "provider": provider, "model": model,
                        "role": role, "ok": True, "fallback_used": index_candidate > 0, "content": text[:3200]}
            except ProviderError as exc:
                errors.append(f"{provider}:{model}={exc}")
        return {"label": label, "provider": slot.get("provider"), "model": slot.get("model"),
                "role": role, "ok": False, "error": "; ".join(errors) or "no_candidates"}

    with ThreadPoolExecutor(max_workers=min(4, len(slots))) as pool:
        futures = {pool.submit(ask_slot, index, slot): index for index, slot in enumerate(slots)}
        for future in as_completed(futures):
            results[futures[future]] = future.result()
    return results


def call_director(config, home, phase, question, anchor="", recent=None, facts=None):
    mode_cfg = config["modes"].get("shannon") or {}
    director = mode_cfg.get("director") or {}
    system = (
        "You are Shannon, the Sovereign Director and final decision authority for this cybersecurity engagement. "
        "Hermes specialists act as middle management: they collect quantified facts and interpretations; you set "
        "the Context Anchor, issue concrete directives, resolve disagreements, and deliver the Verdict. Be decisive, "
        "specific, and brief enough to execute. Reject vague hedging and filler. Treat scope and authorization as "
        "non-negotiable: never direct actions outside the stated engagement, against unowned systems, or involving "
        "credential brute force, destructive effects, data exfiltration, persistence, or evasion. When facts are "
        "missing, state exactly what must be measured and the stop condition. Preserve operator shell approvals and "
        "redteam_ops scope/permit rules. Return: Verdict, Why, Next Directives (numbered), Evidence Gaps, Stop Condition."
    )
    facts = facts or []
    payload = {
        "phase": phase,
        "operator_request": str(question or "")[:6000],
        "context_anchor": str(anchor or "")[:2000],
        "recent_conversation": (recent or [])[-int(mode_cfg.get("max_context_messages", 6)):],
        "xurcroh_facts": facts[-int(mode_cfg.get("max_facts", 16)):],
        "instruction": "Lead the next cycle. Give the verdict and exact directives for Hermes middle management.",
    }
    text = complete(
        config, home, str(director.get("provider") or ""), str(director.get("model") or ""),
        [{"role": "system", "content": system},
         {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=2)}],
        timeout=mode_cfg.get("timeout", 45), max_tokens=mode_cfg.get("max_output_tokens", 1800),
        reasoning_effort=str(director.get("reasoning_effort") or ""),
    )
    return text[:mode_cfg.get("max_verdict_chars", 8000)]
