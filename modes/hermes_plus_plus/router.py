"""Deterministic request classification for Hermes+++ operating modes."""

import re

MODES = ("moa", "shannon", "swe")
OVERRIDES = ("auto",) + MODES

CYBER_PATTERNS = (
    (r"\bpentest(?:ing)?\b", 3), (r"\bpenetration[- ]test(?:ing)?\b", 3),
    (r"\bred[- ]?team(?:ing|ed)?\b", 3), (r"\boffensive security\b", 3),
    (r"\bsecurity (?:audit|assessment|research|testing|review)\b", 2),
    (r"\bvulnerabilit(?:y|ies)\b", 2), (r"\bexploit(?:s|ed|ing|ation)?\b", 2),
    (r"\bcve-\d{4}-\d{3,7}\b", 3), (r"\bowasp\b", 3), (r"\bctf\b", 3),
    (r"\bmalware\b", 3), (r"\bransomware\b", 3), (r"\brootkit\b", 3),
    (r"\breverse[- ]engineer(?:ing)?\b", 3), (r"\bdigital forensics\b", 3),
    (r"\bsql injection\b", 3), (r"\bsqli\b", 3), (r"\bxss\b", 3), (r"\bcsrf\b", 3),
    (r"\bssrf\b", 3), (r"\brce\b", 3), (r"\blfi\b", 3), (r"\bxxe\b", 3),
    (r"\b(?:privilege|privesc|local) escalation\b", 3), (r"\bauth(?:entication)? bypass\b", 3),
    (r"\battack surface\b", 2), (r"\bthreat model(?:ing)?\b", 2),
    (r"\bport scan(?:ning)?\b", 2), (r"\bnmap\b", 3), (r"\bburp(?:suite| suite)?\b", 3),
    (r"\bmetasploit\b", 3), (r"\bwireshark\b", 2), (r"\bpacket capture\b", 2),
    (r"\bpassword spray(?:ing)?\b", 3), (r"\bbrute[- ]?forc(?:e|ing)\b", 3),
    (r"\bhashcat\b", 3), (r"\bcredential dump(?:ing)?\b", 3),
    (r"\bphishing\b", 2), (r"\bred[- ]team\b", 3), (r"\bcyber(?:security)?\b", 2),
    (r"\bsecurity headers?\b", 1), (r"\bredteam_ops\b", 3), (r"\bengagement policy\b", 2),
    (r"\bshannon\b", 2),
)

SWE_PATTERNS = (
    (r"\bswe team\b", 6), (r"\bfull (?:swe|engineering|development) team\b", 6),
    (r"\blong[- ]horizon\b", 4), (r"\bmulti[- ](?:file|module|service|week)\b", 3),
    (r"\bcodebase\b", 2), (r"\bmonorepo\b", 3), (r"\brefactor(?:ing)?\b", 2),
    (r"\barchitect(?:ure|ing)?\b", 2), (r"\bfull[- ]stack\b", 3),
    (r"\bsoftware (?:project|platform|product|system|application)\b", 3),
    (r"\b(?:build|create|develop|ship|implement) (?:a |an |me a )?(?:game|app|application|platform|framework|website|service|engine|saas|tool)\b", 3),
    (r"\bgame (?:engine|development|project)\b", 3), (r"\bfrom scratch\b", 2),
    (r"\bpull request\b", 2), (r"\bfeature branch\b", 2), (r"\btest suite\b", 2),
    (r"\bmigrat(?:e|ion|ing)\b", 2), (r"\bdebug(?:ging)?\b", 2),
    (r"\bimplement(?:ation|ing)?\b", 2), (r"\bdevelop(?:ment|ing)?\b", 2),
    (r"\bbackend\b", 1), (r"\bfrontend\b", 1), (r"\bapi\b", 1),
    (r"\bdatabase (?:schema|migration|design)\b", 2), (r"\bunit tests?\b", 1),
    (r"\bintegration tests?\b", 1), (r"\bend[- ]to[- ]end\b", 1),
    (r"\bpython\b", 1), (r"\bjavascript\b", 1), (r"\btypescript\b", 1),
    (r"\brust\b", 1), (r"\bgolang\b", 1), (r"\bc\+\+\b", 1), (r"\bc#\b", 1),
    (r"\bcode\b", 1), (r"\bcoding\b", 1), (r"\bmodule\b", 1), (r"\bfunction\b", 1),
    (r"\bcomponent\b", 1), (r"\brepository\b", 1), (r"\brepo\b", 1),
    (r"\bclass\b", 1), (r"\bscript\b", 1), (r"\bbug\b", 1), (r"\bfix\b", 1),
)

CONTINUATION = re.compile(
    r"^\s*(?:continue|proceed|go on|keep going|carry on|next(?: step)?|do it|fix it|retry|"
    r"try again|what next|resume|status|yes,? (?:proceed|continue|do it))\b", re.I,
)

RESET = re.compile(
    r"\b(?:back to (?:normal|default)|exit (?:shannon|swe) mode|that'?s all|all done|we are done|"
    r"we'?re done|task (?:is )?complete|wrap (?:it )?up)\b", re.I,
)


def text_content(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return str(value or "")


def _score(text, patterns):
    score, hits = 0, []
    for pattern, weight in patterns:
        if re.search(pattern, text, re.I):
            score += weight
            hits.append(pattern)
    return score, hits


def classify(text, previous="moa", override="auto", min_chars=40):
    text = text_content(text).strip()
    if override in MODES:
        return {"mode": override, "reason": "explicit_override", "explicit": True,
                "cyber_score": 0, "swe_score": 0, "hits": []}
    if not text or text.startswith("/"):
        return {"mode": "moa", "reason": "command_or_empty", "explicit": False,
                "cyber_score": 0, "swe_score": 0, "hits": []}
    if previous in MODES and RESET.search(text):
        return {"mode": "moa", "reason": "reset_to_default", "explicit": False,
                "cyber_score": 0, "swe_score": 0, "hits": []}
    cyber, cyber_hits = _score(text, CYBER_PATTERNS)
    if cyber >= 2:
        return {"mode": "shannon", "reason": "cybersecurity_signal", "explicit": False,
                "cyber_score": cyber, "swe_score": 0, "hits": cyber_hits[:8]}
    swe, swe_hits = _score(text, SWE_PATTERNS)
    explicit_swe = bool(re.search(r"\b(?:swe team|full (?:swe|engineering|development) team|use the team|team mode)\b", text, re.I))
    if previous in ("shannon", "swe") and len(text) <= 100 and CONTINUATION.search(text):
        return {"mode": previous, "reason": "continuation", "explicit": False,
                "cyber_score": cyber, "swe_score": swe, "hits": swe_hits[:8]}
    long_horizon = explicit_swe or (len(text) >= 180 and swe >= 3) or swe >= 5
    if long_horizon and len(text) >= 60:
        return {"mode": "swe", "reason": "long_horizon_development_signal", "explicit": explicit_swe,
                "cyber_score": cyber, "swe_score": swe, "hits": swe_hits[:8]}
    if len(text) < max(1, int(min_chars)):
        return {"mode": "moa", "reason": "short_request_default", "explicit": False,
                "cyber_score": cyber, "swe_score": swe, "hits": []}
    return {"mode": "moa", "reason": "default_multi_model_review", "explicit": False,
            "cyber_score": cyber, "swe_score": swe, "hits": swe_hits[:8]}


def should_run_panel(text, min_chars=40):
    content = text_content(text).strip()
    return len(content) >= int(min_chars) or "?" in content
