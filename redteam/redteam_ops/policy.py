"""Strict engagement configuration and target scope validation."""

import datetime as dt
import ipaddress
import json
import re
import socket
from pathlib import Path

MODULES = ("tcp", "http", "tls", "sqli", "xss")
NETWORKS = ("loopback", "private", "public")
IDENT = re.compile(r"[a-z][a-z0-9_-]{0,31}")
HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


class Refusal(ValueError):
    pass


def require(condition, code="invalid_request"):
    if not condition:
        raise Refusal(code)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate_field")
    return result


def integer(value, low, high, code="invalid_limit"):
    require(type(value) is int and low <= value <= high, code)
    return value


def identifier(value):
    require(isinstance(value, str) and IDENT.fullmatch(value), "invalid_engagement")
    return value


def valid_host(value):
    if not isinstance(value, str) or not value or len(value) > 253:
        return False
    try:
        ipaddress.ip_address(value)
        return "%" not in value
    except ValueError:
        pass
    value = value.rstrip(".").lower()
    if not value or ".." in value:
        return False
    try:
        labels = value.encode("idna").decode("ascii").split(".")
    except UnicodeError:
        return False
    return all(HOST.fullmatch(label) for label in labels)


def valid_path(value):
    require(isinstance(value, str) and 1 <= len(value) <= 1024, "invalid_path")
    require(value.startswith("/") and not any(c in value for c in ("#", "@", "\\", "\r", "\n", "\x00")), "invalid_path")
    require(".." not in value.split("/") and not value.startswith("//"), "invalid_path")
    return value


def parse_time(value):
    require(isinstance(value, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value)), "invalid_expiry")
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        raise Refusal("invalid_expiry") from None


def load(data, engagement):
    identifier(engagement)
    source = Path(data) / "settings.json"
    require(source.is_file() and source.resolve() == source and source.stat().st_size <= 131072, "not_configured")
    config = json.loads(source.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    require(config.keys() == {"version", "engagements"} and config["version"] == 1, "invalid_settings")
    engagements = config["engagements"]
    require(isinstance(engagements, dict) and 0 < len(engagements) <= 16 and engagement in engagements, "unknown_engagement")
    raw = engagements[engagement]
    required = {
        "network", "authorized", "authorization_ref", "not_after", "targets", "ports",
        "paths", "modules", "parameters", "rate_per_second", "max_requests", "timeout",
        "max_body_bytes",
    }
    optional = {"description", "auto_probe", "tls_verify"}
    require(isinstance(raw, dict) and required <= raw.keys() and not raw.keys() - required - optional, "invalid_settings")
    require(raw["network"] in NETWORKS, "invalid_network")
    require(type(raw["authorized"]) is bool, "invalid_authorization")
    require(isinstance(raw["authorization_ref"], str) and 3 <= len(raw["authorization_ref"]) <= 128, "invalid_authorization")
    parse_time(raw["not_after"])
    for key, limit in (("targets", 16), ("ports", 32), ("paths", 16), ("modules", len(MODULES)), ("parameters", 16)):
        require(isinstance(raw[key], list) and 0 < len(raw[key]) <= limit, "invalid_scope")
    require(all(valid_host(value) for value in raw["targets"]), "invalid_target")
    require(all(integer(value, 1, 65535, "invalid_port") for value in raw["ports"]), "invalid_port")
    require(all(valid_path(value) for value in raw["paths"]), "invalid_path")
    require(all(isinstance(value, str) for value in raw["modules"]) and set(raw["modules"]) <= set(MODULES), "invalid_module")
    require(all(isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", value) for value in raw["parameters"]), "invalid_parameter")
    for key in ("targets", "ports", "paths", "modules", "parameters"):
        require(len(set(raw[key])) == len(raw[key]), "duplicate_scope")
    integer(raw["rate_per_second"], 1, 10)
    integer(raw["max_requests"], 1, 64)
    integer(raw["timeout"], 1, 10)
    integer(raw["max_body_bytes"], 512, 65536)
    require(type(raw.get("auto_probe", False)) is bool and type(raw.get("tls_verify", True)) is bool, "invalid_settings")
    require(not raw.get("auto_probe", False) or raw["network"] == "loopback", "auto_probe_loopback_only")
    require(isinstance(raw.get("description", ""), str) and len(raw.get("description", "")) <= 256, "invalid_settings")
    return dict(raw)


def authorize(policy, now=None):
    require(policy["authorized"] is True, "not_authorized")
    current = now or dt.datetime.now(dt.timezone.utc)
    expiry = parse_time(policy["not_after"])
    require(current < expiry <= current + dt.timedelta(days=31), "expired_or_excessive_authorization")


def allowed_ip(address, network):
    if address.is_loopback:
        return network in ("loopback", "private")
    if address.is_private and not address.is_link_local:
        return network == "private"
    if address.is_global:
        return network == "public"
    return False


def resolve(target, port, policy):
    require(target in policy["targets"], "target_out_of_scope")
    integer(port, 1, 65535, "invalid_port")
    require(port in policy["ports"], "port_out_of_scope")
    require(valid_host(target), "invalid_target")
    try:
        addresses = {ipaddress.ip_address(target)}
    except ValueError:
        try:
            infos = socket.getaddrinfo(target, port, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
            addresses = {ipaddress.ip_address(info[4][0]) for info in infos}
        except (OSError, ValueError):
            raise Refusal("target_resolution_failed") from None
    normalized = set()
    for address in addresses:
        if address.version == 6 and address.ipv4_mapped:
            address = address.ipv4_mapped
        normalized.add(address)
    require(normalized and all(allowed_ip(address, policy["network"]) for address in normalized), "resolved_target_out_of_scope")
    return sorted(normalized, key=lambda value: (value.version, int(value)))


def request_scope(policy, module, target, port, path):
    require(module in policy["modules"], "module_out_of_scope")
    addresses = resolve(target, port, policy)
    if module in ("http", "sqli", "xss"):
        valid_path(path)
        require(path in policy["paths"], "path_out_of_scope")
    return addresses
