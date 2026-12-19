"""Native host integration on an ephemeral Hermes home and loopback server."""

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

if not __debug__:
    raise RuntimeError("Requires assertions")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/search"):
            body = b"SQL syntax error; reflected <redteam-probe>; password=hostsecret123"
        else:
            body = b"healthy"
        self.send_response(200)
        self.send_header("Server", "HostIntegrationTest")
        self.send_header("Content-Type", "text/plain")
        self.send_header("Set-Cookie", "session=hostcookie123; Secure; HttpOnly")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            home = Path(tmp).resolve() / "profile"
            home.mkdir()
            for key in list(os.environ):
                if key.startswith(("HERMES_", "KANBAN_")) and key != "HERMES_HOME":
                    del os.environ[key]
            os.environ.update(
                HERMES_HOME=str(home), HERMES_KANBAN_HOME=str(home),
                HERMES_OFFLINE="1", HERMES_DISABLE_LAZY_INSTALLS="1",
            )
            from hermes_constants import get_hermes_home

            assert get_hermes_home().resolve() == home.resolve()
            from hermes_cli.plugins import PluginManager
            from hermes_cli.plugins_context import PluginContext
            from hermes_cli.plugins_manifest import PluginManifest

            manager = PluginManager(str(home), home)
            manager._cli_ref = SimpleNamespace(agent=None)
            ctx = PluginContext(PluginManifest(name="redteam-ops"), manager)
            import redteam_ops

            assert redteam_ops.register(ctx) is True
            assert "redteam_ops" in manager._plugin_tool_names
            assert "redteam" in manager._plugin_commands
            assert "redteam-ops:guide" in manager._plugin_skills
            data = home / "plugin-data" / "redteam-ops"
            data.mkdir(parents=True, exist_ok=True)
            port = server.server_address[1]
            policy = {
                "network": "loopback", "authorized": True, "authorization_ref": "host-integration-owned-loopback",
                "not_after": "2027-01-15T23:59:59Z", "targets": ["127.0.0.1"], "ports": [port],
                "paths": ["/", "/search"], "modules": ["tcp", "http", "sqli", "xss"],
                "parameters": ["q"], "rate_per_second": 10, "max_requests": 12,
                "timeout": 3, "max_body_bytes": 4096, "auto_probe": True, "tls_verify": False,
            }
            document = {"version": 1, "engagements": {"local-lab": policy}}
            (data / "settings.json").write_text(json.dumps(document), encoding="utf-8")

            def tool(payload):
                return json.loads(ctx.dispatch_tool("redteam_ops", payload))

            def command(raw):
                return json.loads(manager._plugin_commands["redteam"]["handler"](raw, session_id="disposable"))

            status = tool({"op": "status", "engagement": "local-lab"})
            assert status["ok"] and status["auto_probe"] is True, status
            tcp = tool({"op": "run", "engagement": "local-lab", "module": "tcp", "target": "127.0.0.1"})
            assert tcp["ok"] and tcp["results"][0]["status"] == "open", tcp
            http = tool({"op": "run", "engagement": "local-lab", "module": "http", "target": "127.0.0.1", "port": port, "path": "/"})
            assert http["ok"] and http["results"][0]["status"] == 200, http
            web = tool({"op": "run", "engagement": "local-lab", "module": "sqli", "target": "127.0.0.1", "port": port, "path": "/search", "parameter": "q"})
            assert web["ok"] and web["results"][0]["assessment"] == "review_required", web
            report = tool({"op": "report", "engagement": "local-lab", "run_id": web["run_id"]})
            assert report["ok"] and "hostsecret123" not in json.dumps(report) and "hostcookie123" not in json.dumps(report), report
            policy["auto_probe"] = False
            (data / "settings.json").write_text(json.dumps(document), encoding="utf-8")
            denied = tool({"op": "run", "engagement": "local-lab", "module": "http", "target": "127.0.0.1", "port": port, "path": "/"})
            assert not denied["ok"] and denied["error"] == "operator_permit_required", denied
            issued = command("local-lab authorize")
            assert issued["ok"] and issued["permit"], issued
            permitted = tool({"op": "run", "engagement": "local-lab", "module": "http", "target": "127.0.0.1", "port": port, "path": "/", "permit": issued["permit"]})
            assert permitted["ok"] and permitted["status"] == "completed", permitted
            replay = tool({"op": "run", "engagement": "local-lab", "module": "http", "target": "127.0.0.1", "port": port, "path": "/", "permit": issued["permit"]})
            assert not replay["ok"] and replay["error"] == "invalid_or_expired_permit", replay
            print("Native redteam_ops tool, /redteam command, skill, loopback probes, one-use permit and redacted evidence OK")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
