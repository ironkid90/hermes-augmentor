"""Native Hermes host integration using a disposable home and loopback provider."""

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
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        model = payload.get("model", "")
        if "shannon" in model:
            text = "VERDICT from shannon-3.5: keep the lab test loopback-only and record the missing fact."
        else:
            text = f"ADVICE from {model}: verify assumptions and test the design."
        body = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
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
                HERMES_HOME=str(home), HERMES_KANBAN_HOME=str(home), HERMES_OFFLINE="1",
                HERMES_DISABLE_LAZY_INSTALLS="1", ORCAROUTER_API_KEY="host-orca-dummy",
                HERMES_PROVIDER_TOKENROUTER_F043DF95_API_KEY="host-token-dummy", SHANNON_API_KEY="host-shannon-dummy",
                NVIDIA_API_KEY="host-nvidia-dummy",
            )
            from hermes_constants import get_hermes_home

            assert get_hermes_home().resolve() == home.resolve()
            from hermes_cli.plugins import PluginManager
            from hermes_cli.plugins_context import PluginContext
            from hermes_cli.plugins_manifest import PluginManifest

            manager = PluginManager(str(home), home)
            manager._cli_ref = SimpleNamespace(agent=None)
            ctx = PluginContext(PluginManifest(name="hermes-plus-plus"), manager)
            import hermes_plus_plus

            assert hermes_plus_plus.register(ctx) is True
            assert {"framework_mode", "xurcroh_state", "shannon_director"} <= manager._plugin_tool_names
            assert "mode" in manager._plugin_commands
            assert "hermes-plus-plus:guide" in manager._plugin_skills
            assert manager._hooks.get("pre_llm_call"), manager._hooks
            data = home / "plugin-data" / "hermes-plus-plus"
            data.mkdir(parents=True, exist_ok=True)
            settings = json.loads((Path(__file__).resolve().parents[1] / "settings.example.json").read_text(encoding="utf-8"))
            port = server.server_address[1]
            for name, provider in settings["providers"].items():
                provider["base_url"] = f"http://127.0.0.1:{port}/{name}/v1"
            (data / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
            hook = manager._hooks["pre_llm_call"][0]
            moa = hook(
                session_id="host-session", turn_id="host-1", platform="cli", conversation_history=[],
                user_message="Compare two durable job queue designs and recommend the safer architecture for our service.",
            )
            assert "MOA PANEL RESPONSES" in moa["context"] and "ADVICE from shannon" not in moa["context"], moa
            shannon = hook(
                session_id="host-session", turn_id="host-2", platform="cli", conversation_history=[],
                user_message="Perform an authorized penetration test of the local lab web service for XSS risks.",
            )
            assert "SHANNON" in shannon["context"] and "VERDICT from shannon-3.5" in shannon["context"], shannon
            swe = hook(
                session_id="host-session", turn_id="host-3", platform="cli", conversation_history=[],
                user_message=(
                    "Build a full-stack game platform from scratch. Plan architecture, implement the backend API, frontend "
                    "components, database schema and test suite, refactor the codebase and debug issues over multiple weeks."
                ),
            )
            assert "SWE TEAM" in swe["context"] and "astra-ceo" in swe["context"] and "ds-worker-1" in swe["context"], swe
            command = manager._plugin_commands["mode"]["handler"]
            assert "override" in command("status", session_key="host-session").lower()
            assert "shannon" in command("shannon", session_key="host-session").lower()
            forced = hook(session_id="host-session", turn_id="host-4", platform="cli", conversation_history=[],
                          user_message="Review the next step")
            assert "SHANNON" in forced["context"], forced
            command("auto", session_key="host-session")
            status = json.loads(ctx.dispatch_tool("framework_mode", {"op": "status"}, session_id="host-session"))
            assert status["ok"] and status["shannon_director"]["model"] == "shannon-3.5", status
            fact = json.loads(ctx.dispatch_tool("xurcroh_state", {
                "op": "record_fact", "key": "response_ms", "value": 42, "unit": "ms", "source": "loopback test"
            }, session_id="host-session"))
            assert fact["ok"] and fact["fact"]["value"] == 42, fact
            verdict = json.loads(ctx.dispatch_tool("shannon_director", {
                "question": "Is the authorized lab check ready to report?", "phase": "final",
                "facts": [{"key": "response_ms", "value": 42, "unit": "ms"}]
            }, session_id="host-session"))
            assert verdict["ok"] and "VERDICT from shannon-3.5" in verdict["verdict"], verdict
            desktop_id = "local-" + "b" * 64
            desktop_key = f"agent:dot-staging:local:dm:{desktop_id}"
            assert "shannon" in command("shannon", session_key=desktop_key, session_id=desktop_id,
                                        platform="desktop").lower()
            desktop_forced = hook(session_id=desktop_key, turn_id="host-d1", platform="gui",
                                  conversation_history=[], user_message="Review the next step")
            assert "SHANNON" in desktop_forced["context"], desktop_forced
            command("auto", session_key=desktop_key, session_id=desktop_id, platform="desktop")
            desktop_status = json.loads(ctx.dispatch_tool("framework_mode", {"op": "status"}, session_id=desktop_id))
            assert desktop_status["ok"] and desktop_status["session"]["override_mode"] == "auto", desktop_status
            print("Native Hermes+++ hook, /mode command, MOA panel, Shannon 3.5 director, Xurcroh facts and SWE roles OK")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
