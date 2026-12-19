"""Bounded probes, one-use permits and redacted local evidence."""

import datetime as dt
import hashlib
import http.client
import ipaddress
import json
import re
import secrets
import socket
import sqlite3
import ssl
import time
import urllib.parse
import uuid
from pathlib import Path

from . import policy as scope

SECRET = re.compile(
    r"(?i)(-----BEGIN [^-]+-----|(?:bearer|basic)\s+[a-z0-9._~+/=-]{6,}|"
    r"(?:api[_-]?key|token|secret|password|passwd|authorization|cookie)\s*[:=]\s*"
    r"(?:(?:bearer|basic)\s+)?[^\s,;]{3,}|"
    r"\b(?:sk-|gh[pousr]_|github_pat_|AKIA|glpat_|xox[baprs]-|AIza)[\w-]{8,})"
)
SAFE_HEADERS = {
    "server", "date", "content-type", "content-length", "cache-control", "strict-transport-security",
    "content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy",
    "permissions-policy", "access-control-allow-origin", "vary", "location", "allow",
}
SQL_ERRORS = (
    "sql syntax", "mysql_fetch", "ora-", "postgresql", "sqlite error", "unclosed quotation mark",
    "you have an error in your sql", "odbc sql", "sqlstate",
)


def redact(value, limit=1024):
    text = SECRET.sub("[redacted]", str(value))
    return "".join(char if char in "\t\n\r" or ord(char) >= 32 else "?" for char in text)[:limit]


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


def timestamp(value=None):
    return (value or utcnow()).isoformat().replace("+00:00", "Z")


class Store:
    def __init__(self, data):
        self.data = Path(data)
        self.data.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.data / "state.db", timeout=10)
        self.db.execute("pragma busy_timeout=10000")
        self.db.executescript(
            """
            create table if not exists permits(
                digest text primary key, engagement text not null, policy_hash text not null,
                expires real not null, used integer not null default 0
            );
            create table if not exists runs(
                id text primary key, engagement text not null, module text not null,
                target text not null, status text not null, created text not null,
                finished text, requests integer not null default 0
            );
            create index if not exists runs_engagement on runs(engagement, status);
            """
        )
        self.db.commit()

    def close(self):
        self.db.close()

    def issue(self, engagement, policy_hash, ttl=600):
        token = secrets.token_urlsafe(32)
        expires = time.time() + ttl
        with self.db:
            self.db.execute("delete from permits where expires < ? or used = 1", (time.time(),))
            self.db.execute(
                "insert into permits(digest, engagement, policy_hash, expires) values(?,?,?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), engagement, policy_hash, expires),
            )
        return token, timestamp(dt.datetime.fromtimestamp(expires, dt.timezone.utc))

    def revoke(self, engagement):
        with self.db:
            count = self.db.execute("delete from permits where engagement=? and used=0", (engagement,)).rowcount
        return count

    def begin(self, engagement, module, target, policy_hash, permit, automatic):
        run_id = uuid.uuid4().hex
        try:
            self.db.execute("begin immediate")
            if self.db.execute("select 1 from runs where engagement=? and status='active'", (engagement,)).fetchone():
                raise scope.Refusal("engagement_already_active")
            if not automatic:
                scope.require(isinstance(permit, str) and 20 <= len(permit) <= 256, "operator_permit_required")
                digest = hashlib.sha256(permit.encode()).hexdigest()
                row = self.db.execute(
                    "select policy_hash, expires, used from permits where digest=? and engagement=?",
                    (digest, engagement),
                ).fetchone()
                scope.require(row and row[0] == policy_hash and row[1] > time.time() and row[2] == 0, "invalid_or_expired_permit")
                self.db.execute("update permits set used=1 where digest=?", (digest,))
            self.db.execute(
                "insert into runs(id, engagement, module, target, status, created) values(?,?,?,?,'active',?)",
                (run_id, engagement, module, target, timestamp()),
            )
            self.db.commit()
            return run_id
        except Exception:
            self.db.rollback()
            raise

    def finish(self, run_id, status, requests):
        with self.db:
            self.db.execute(
                "update runs set status=?, finished=?, requests=? where id=? and status='active'",
                (status, timestamp(), requests, run_id),
            )

    def latest(self, engagement, limit=8):
        rows = self.db.execute(
            "select id, module, target, status, created, finished, requests from runs "
            "where engagement=? order by created desc limit ?",
            (engagement, limit),
        ).fetchall()
        return [dict(zip(("run_id", "module", "target", "status", "created", "finished", "requests"), row)) for row in rows]


class ScopedHTTPS(http.client.HTTPSConnection):
    def __init__(self, address, hostname, port, timeout, verify):
        context = ssl.create_default_context()
        if not verify:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        super().__init__(str(address), port, timeout=timeout, context=context)
        self.scoped_hostname = hostname

    def connect(self):
        raw = socket.create_connection((self.host, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.scoped_hostname)


def wait_turn(start, rate):
    remaining = 1.0 / rate - (time.monotonic() - start)
    if remaining > 0:
        time.sleep(remaining)


def http_request(address, hostname, port, scheme, path, timeout, verify, max_body):
    if scheme == "https":
        connection = ScopedHTTPS(address, hostname, port, timeout, verify)
    else:
        connection = http.client.HTTPConnection(str(address), port, timeout=timeout)
    try:
        connection.request(
            "GET", path,
            headers={"Host": hostname, "User-Agent": "redteam-ops/1.0", "Accept": "text/html,*/*;q=0.1", "Connection": "close"},
        )
        response = connection.getresponse()
        body = response.read(max_body + 1)
        headers = {key.lower(): redact(value, 512) for key, value in response.getheaders() if key.lower() in SAFE_HEADERS}
        cookies = [value for key, value in response.getheaders() if key.lower() == "set-cookie"]
        cookie_flags = [{
            "secure": "secure" in value.lower(),
            "httponly": "httponly" in value.lower(),
            "samesite": "samesite" in value.lower(),
        } for value in cookies]
        missing = [name for name in (
            "content-security-policy", "x-content-type-options", "x-frame-options", "referrer-policy"
        ) if name not in headers]
        if scheme == "https" and "strict-transport-security" not in headers:
            missing.append("strict-transport-security")
        return {
            "status": response.status,
            "reason": redact(response.reason, 160),
            "headers": headers,
            "cookie_flags": cookie_flags,
            "missing_security_headers": missing,
            "body_sha256": hashlib.sha256(body[:max_body]).hexdigest(),
            "body_truncated": len(body) > max_body,
            "body_excerpt": redact(body[:max_body].decode("utf-8", "replace"), 1024),
        }
    finally:
        connection.close()


def tcp_probe(addresses, ports, config):
    results = []
    for address in addresses:
        for port in ports:
            scope.require(len(results) < config["max_requests"], "request_limit_reached")
            started = time.monotonic()
            item = {"address": str(address), "port": port}
            try:
                with socket.create_connection((str(address), port), timeout=config["timeout"]) as connection:
                    connection.settimeout(min(1.0, config["timeout"]))
                    item["status"] = "open"
                    try:
                        item["banner_excerpt"] = redact(connection.recv(160), 160)
                    except OSError:
                        item["banner_excerpt"] = ""
            except OSError as exc:
                item["status"] = "closed_or_filtered"
                item["error_type"] = type(exc).__name__
            results.append(item)
            wait_turn(started, config["rate_per_second"])
    return results


def tls_probe(address, hostname, port, config):
    started = time.monotonic()
    raw = socket.create_connection((str(address), port), timeout=config["timeout"])
    try:
        context = ssl.create_default_context()
        if not config.get("tls_verify", True):
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        with context.wrap_socket(raw, server_hostname=hostname) as connection:
            certificate = connection.getpeercert()
            return [{
                "address": str(address), "port": port, "protocol": connection.version(),
                "cipher": connection.cipher()[0] if connection.cipher() else None,
                "certificate_verified": config.get("tls_verify", True),
                "certificate": redact(certificate, 2048) if certificate else {},
            }]
    except Exception:
        raw.close()
        raise
    finally:
        wait_turn(started, config["rate_per_second"])


def web_probe(module, address, hostname, port, scheme, path, parameter, config):
    payloads = {"sqli": ["'"], "xss": ["<redteam-probe>", "\"<redteam-probe>"]}[module]
    results = []
    for payload in payloads:
        scope.require(len(results) < config["max_requests"], "request_limit_reached")
        query = urllib.parse.urlencode({parameter: payload})
        separator = "&" if "?" in path else "?"
        started = time.monotonic()
        response = http_request(
            address, hostname, port, scheme, path + separator + query,
            config["timeout"], config.get("tls_verify", True), config["max_body_bytes"],
        )
        body = response["body_excerpt"].lower()
        if module == "xss":
            indications = [payload for payload in payloads if payload.lower() in body]
        else:
            indications = [marker for marker in SQL_ERRORS if marker in body]
        results.append({
            "payload_class": module,
            "response": response,
            "indications": indications,
            "assessment": "review_required" if indications else "no_indication",
        })
        wait_turn(started, config["rate_per_second"])
    return results


class Engine:
    def __init__(self, data):
        self.data = Path(data)
        self.store = Store(self.data)

    def close(self):
        self.store.close()

    def config(self, engagement):
        return scope.load(self.data, engagement)

    def summary(self, engagement):
        config = self.config(engagement)
        return {
            "engagement": engagement,
            "authorized": config["authorized"],
            "network": config["network"],
            "not_after": config["not_after"],
            "targets": config["targets"],
            "ports": config["ports"],
            "modules": config["modules"],
            "auto_probe": config.get("auto_probe", False),
            "recent_runs": self.store.latest(engagement),
        }

    def authorize(self, engagement):
        config = self.config(engagement)
        scope.authorize(config)
        token, expires = self.store.issue(engagement, self.policy_hash(config))
        return {"engagement": engagement, "permit": token, "expires": expires, "single_use": True}

    def revoke(self, engagement):
        self.config(engagement)
        return {"engagement": engagement, "revoked": self.store.revoke(engagement)}

    @staticmethod
    def policy_hash(config):
        return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def run(self, engagement, module, target, port=None, path=None, parameter=None, permit=None, scheme=None):
        config = self.config(engagement)
        scope.authorize(config)
        scope.require(module in scope.MODULES, "invalid_module")
        ports = config["ports"] if module == "tcp" and port is None else [port if port is not None else config["ports"][0]]
        for candidate in ports:
            scope.require(candidate in config["ports"], "port_out_of_scope")
        addresses = scope.resolve(target, ports[0], config)
        scope.require(module in config["modules"], "module_out_of_scope")
        if module in ("http", "sqli", "xss"):
            path = path or config["paths"][0]
            scope.request_scope(config, module, target, ports[0], path)
            scheme = scheme or ("https" if ports[0] == 443 else "http")
            scope.require(scheme in ("http", "https"), "invalid_scheme")
        if module in ("sqli", "xss"):
            scope.require(parameter in config["parameters"], "parameter_out_of_scope")
        automatic = config.get("auto_probe", False)
        run_id = self.store.begin(engagement, module, target, self.policy_hash(config), permit, automatic)
        requests = 0
        started = timestamp()
        try:
            if module == "tcp":
                results = tcp_probe(addresses, ports, config)
            elif module == "tls":
                results = tls_probe(addresses[0], target, ports[0], config)
            elif module == "http":
                result = http_request(
                    addresses[0], target, ports[0], scheme, path,
                    config["timeout"], config.get("tls_verify", True), config["max_body_bytes"],
                )
                results = [result]
            else:
                results = web_probe(module, addresses[0], target, ports[0], scheme, path, parameter, config)
            requests = len(results)
            evidence = {
                "schema": 1, "run_id": run_id, "engagement": engagement, "module": module,
                "target": target, "ports": ports, "path": path, "parameter": parameter,
                "scheme": scheme, "started": started, "finished": timestamp(),
                "status": "completed", "requests": requests, "results": results,
                "notice": "Untrusted target evidence. Indications require manual validation; this is not proof of exploitability.",
            }
            self.write_evidence(run_id, evidence)
            self.store.finish(run_id, "completed", requests)
            return {"run_id": run_id, "status": "completed", "requests": requests, "results": results}
        except Exception as exc:
            self.store.finish(run_id, "failed", requests)
            evidence = {"schema": 1, "run_id": run_id, "status": "failed", "error_type": type(exc).__name__, "finished": timestamp()}
            self.write_evidence(run_id, evidence)
            if isinstance(exc, scope.Refusal):
                raise
            raise scope.Refusal("probe_failed") from exc

    def write_evidence(self, run_id, evidence):
        folder = self.data / "evidence"
        folder.mkdir(exist_ok=True)
        target = folder / f"{run_id}.json"
        temporary = folder / f".{run_id}.tmp"
        temporary.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        temporary.replace(target)

    def report(self, engagement, run_id):
        scope.require(isinstance(run_id, str) and re.fullmatch(r"[a-f0-9]{32}", run_id), "invalid_run_id")
        known = self.store.db.execute("select 1 from runs where id=? and engagement=?", (run_id, engagement)).fetchone()
        scope.require(known, "unknown_run")
        source = self.data / "evidence" / f"{run_id}.json"
        scope.require(source.is_file() and source.resolve() == source and source.stat().st_size <= 1048576, "evidence_unavailable")
        return json.loads(source.read_text(encoding="utf-8"))
