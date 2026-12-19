"""Operator-only desktop actions; omit raw AX contents, screenshots and drivers' messages."""

import hashlib
import json
import re
import secrets
import time

from .board import request
from .safety import check, ident, text

DENY = re.compile(
    r"(?i)password|passcode|[2m]fa|otp|permission|credential|login|sign.?in|account|bank|payment|"
    r"allow|authorize|publish|send|purchas|transfer|admin|install|consent|delete|remove|security|"
    r"credit|secret|token|wallet|payment|terminal|powershell|cmd\.exe|^desktop$|^screen$"
)


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def capture(call, spec):
    snap = request(call, "computer_use", dict(action="capture", mode="ax", app=spec["app"]))
    check(
        snap.get("app") == spec["app"]
        and snap.get("window_title") == spec["window"]
        and snap.get("mode") == "ax"
        and not snap.get("truncated_elements")
        and not snap.get("degraded"),
        "wrong_window",
    )
    nodes = snap.get("elements", [])
    check(0 < len(nodes) <= 200, "bad_snapshot")
    matches = []
    for n in nodes:
        check(
            not DENY.search(str(n.get("label", "")) + " " + str(n.get("role", ""))),
            "protected_surface",
        )
        if all(n.get(f) == spec[f] for f in ("app", "role", "label")):
            matches.append(n)
    check(len(matches) == 1, "target_not_unique")
    node = matches[0]
    check(
        not node.get("label_truncated")
        and type(node["index"]) is int
        and node["index"] > 0
        and sum(n.get("index") == node["index"] for n in nodes) == 1
        and node.get("bounds"),
        "bad_target",
    )
    return node["index"], fingerprint(nodes)


def control(flow, op, args):
    s = flow.s
    check(s["state"] == "active" and args.get("session"), "interactive_session_required")
    session = fingerprint(args["session"])
    pending = s.get("pending") or {}
    if op == "click":
        check(
            pending
            and session == pending["session"]
            and pending["token"] == args.get("token")
            and 0 <= time.time() - pending["created"] < 60,
            "expired_or_wrong_ticket",
        )
    key = ident(args["key"] if op == "preview" else pending["key"])
    spec = flow.p.get("controls", {}).get(key)
    check(
        spec
        and spec.keys() == {"app", "window", "role", "label"}
        and all(not DENY.search(text(v, 90)) for v in spec.values()),
        "control_not_allowed",
    )
    check(s.get("captures", 0) < 12 or op == "click", "desktop_limit")
    s.pop("pending", None)
    if op == "preview":
        s["captures"] = s.get("captures", 0) + 1
    flow.save("capture_intent", key)
    i, stamp = capture(flow.call, spec)
    if op == "preview":
        ticket = secrets.token_hex(10)
        s["pending"] = dict(token=ticket, key=key, session=session, stamp=stamp, created=time.time())
        flow.save("preview", key)
        return dict(target=spec, token=ticket, expires_seconds=60, action="one background click")
    check(stamp == pending["stamp"] and 0 <= time.time() - pending["created"] < 60, "snapshot_changed")
    flow.save("click_intent", key)
    # Consume before sending. A crash or ambiguous response is NEVER replayed.
    result = request(
        flow.call, "computer_use", dict(action="click", element=i, delivery_mode="background")
    )
    effect = result.get("effect") or (result.get("verdict") or {}).get("effect")
    if effect not in ("confirmed", "suspected_noop"):
        effect = "unverifiable"
    flow.save("click_" + effect, key)
    after = request(flow.call, "computer_use", dict(action="capture", mode="ax", app=spec["app"]))
    same = after.get("app") == spec["app"] and after.get("window_title") == spec["window"]
    flow.save("recaptured" if same else "window_changed", key)
    return dict(effect=effect, same_window=same, verify_manually=True, repeat=False)
