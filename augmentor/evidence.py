"""Evidence gate + redaction for Hermes Augmentor (stdlib only)."""

from __future__ import annotations

import hashlib
import json
import re
import time

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_KEY = re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,}|AQ\.[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{20,}|ghp_[A-Za-z0-9]{20,})\b")
_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{10,}")
_ASSIGN = re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[=:]\s*)(\S{4,})")
_HEX = re.compile(r"\b[0-9a-f]{32,}\b", re.I)


def redact(text: str) -> str:
    """Mask e-mails, API keys, bearer tokens and inline secret assignments."""
    s = str(text or "")
    s = _EMAIL.sub("<email>", s)
    s = _KEY.sub("<key>", s)
    s = _BEARER.sub(r"\1<token>", s)
    s = _ASSIGN.sub(r"\1<redacted>", s)
    return s


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def new_record(kind: str, command: str, exit_code: int, output: str = "", artifacts: list | None = None) -> dict:
    """Build one verifiable evidence record (output is stored as hash + redacted excerpt)."""
    out = redact(output)
    return {
        "id": _sha(f"{time.time_ns()}:{command}"),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "kind": str(kind),
        "command": str(command),
        "exit_code": int(exit_code),
        "output_sha256": _sha(str(output)),
        "output_excerpt": out if len(out) <= 400 else out[:400] + "...",
        "artifacts": [str(a) for a in (artifacts or [])],
    }


def verify_records(records: list, *, allow_failure: bool = False) -> tuple[bool, list[str]]:
    """Each record must carry a command and a zero exit code (unless *allow_failure*)."""
    reasons: list[str] = []
    if not isinstance(records, list) or not records:
        return False, ["no evidence records"]
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            reasons.append(f"record {i}: not an object")
            continue
        if not str(rec.get("command") or "").strip():
            reasons.append(f"record {i}: missing command")
        try:
            code = int(rec.get("exit_code"))
        except (TypeError, ValueError):
            reasons.append(f"record {i}: exit_code is not an integer")
            continue
        if code != 0 and not allow_failure:
            reasons.append(f"record {i}: command failed (exit {code})")
        if not str(rec.get("kind") or "").strip():
            reasons.append(f"record {i}: missing kind")
    return (not reasons), reasons


def verify_claim(claim: dict) -> tuple[bool, list[str]]:
    """A 'done' claim needs a summary and at least one passing evidence record."""
    if not isinstance(claim, dict):
        return False, ["claim is not an object"]
    reasons: list[str] = []
    if not str(claim.get("summary") or "").strip():
        reasons.append("claim has no summary")
    ok, more = verify_records(claim.get("evidence") or [])
    reasons.extend(more)
    return (not reasons and ok), reasons


def gate_status(records: list) -> str:
    ok, reasons = verify_records(records)
    if ok:
        return "verified"
    return "unverified: " + "; ".join(reasons[:3])
