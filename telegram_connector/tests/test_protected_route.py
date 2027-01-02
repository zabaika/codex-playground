from contextlib import nullcontext
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
from telegram_connector import telegram_bridge as bridge


@pytest.mark.parametrize("kind", ["message", "edited_message"])
@pytest.mark.parametrize("topic", [None, 9])
def test_reply_after_checkpoint(tmp_path, monkeypatch, kind, topic):
    message = {"chat": {"id": -10}}
    if topic is not None:
        message["message_thread_id"] = topic
    update = {"update_id": 12, kind: message}
    route = bridge.ProtectedRoute(55, -10, lambda _: "accepted")
    args = SimpleNamespace(run_commands=True, echo=False, from_scratch=False,
                           timeout=1, once=True)
    config = {"bridge": {"allowed_chat_ids": "-20", "allowed_user_ids": "7"}}
    monkeypatch.setattr(bridge, "OFFSET_FILE", tmp_path / "offset")
    monkeypatch.setattr(bridge, "load_runtime_config", lambda: config)
    monkeypatch.setattr(bridge, "resolve_bridge_secrets",
                        lambda _: {"TELEGRAM_BOT_TOKEN": "55:fixture"})
    monkeypatch.setattr(bridge, "create_bridge_supervisor", lambda *_: nullcontext())
    monkeypatch.setattr(bridge, "fetch_updates", lambda *a, **kw: [update])
    sent = []

    def capture(token, method, payload):
        sent.append((bridge.load_offset(), method, payload))

    monkeypatch.setattr(bridge, "api_call", capture)
    assert bridge.cmd_listen(args, protected=route) == 0
    expected = {"chat_id": -10, "text": "accepted"}
    if topic is not None:
        expected["message_thread_id"] = topic
    assert sent == [(13, "sendMessage", expected)]


@pytest.mark.parametrize("fields", [
    {"is_topic_message": True}, {"message_thread_id": False}, {"message_thread_id": 0},
])
def test_invalid_topic_cannot_fall_back_to_chat(monkeypatch, fields):
    sent = []
    monkeypatch.setattr(bridge, "api_call", lambda *args: sent.append(args))
    route = bridge.ProtectedRoute(55, -10, lambda _: "accepted")
    message = {"chat": {"id": -10}, **fields}
    bridge.notify_update("55:fixture", {"message": message}, route, "accepted")
    assert not sent


@pytest.mark.parametrize("target", ["missing", "valid", "directory"])
def test_invalid_marker_stops_before_binding(tmp_path, monkeypatch, target):
    monkeypatch.setattr(bridge, "OFFSET_FILE", tmp_path / "offset")
    marker = tmp_path / "protected-route.local.json"
    if target == "directory":
        marker.mkdir()
    else:
        marker.symlink_to(tmp_path / "binding")
        if target == "valid":
            (tmp_path / "binding").write_text('{"bot":55,"chat":-10}')
    args = SimpleNamespace(run_commands=True, echo=False, from_scratch=False)
    for route in (None, bridge.ProtectedRoute(55, -10, lambda _: None)):
        with pytest.raises((ValueError, OSError)):
            bridge.prepare_route(args, "55:fixture", {"chats": {"-20"}}, route)
    assert marker.is_dir() if target == "directory" else marker.is_symlink()


def test_standard_installer_refuses_broken_marker(tmp_path):
    marker = tmp_path / "telegram_connector_service/data/protected-route.local.json"
    marker.parent.mkdir(parents=True)
    marker.symlink_to(tmp_path / "missing")
    installer = Path(bridge.__file__).parent / "scripts/install_launch_agent.sh"
    result = subprocess.run(["bash", installer, "--staging-root", tmp_path],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 1
    assert "Protected receiver requires its trusted launcher" in result.stderr
    assert marker.is_symlink()
    assert not (tmp_path / "LaunchAgents").exists()


def test_binding_survives_disable(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "OFFSET_FILE", tmp_path/"offset")
    args = SimpleNamespace(run_commands=True, echo=False, from_scratch=False)
    access = {"chats": {"-20"}}
    token = "55:fixture"
    route = bridge.ProtectedRoute(55, -10, lambda _: None)
    bridge.prepare_route(args, token, access, None)
    assert not list(tmp_path.iterdir())
    bridge.prepare_route(args, token, access, route)
    for wrong in (None, bridge.ProtectedRoute(55, -11, route.handle),
                  bridge.ProtectedRoute(55, -10, None)):
        with pytest.raises(ValueError):
            bridge.prepare_route(args, token, access, wrong)
    for option in ("run_commands", "echo", "from_scratch"):
        with monkeypatch.context() as m:
            m.setattr(args, option, option != "run_commands")
            with pytest.raises(ValueError):
                bridge.prepare_route(args, token, access, route)
    with pytest.raises(ValueError):
        bridge.prepare_route(args, token, {"chats":{"-10"}}, route)
    with pytest.raises(ValueError):
        bridge.prepare_route(args, "56:other", access, route)
