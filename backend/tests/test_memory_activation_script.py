import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "memory_activation",
    REPO / "scripts" / "memory_activation.py",
)
activation = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(activation)

CREDENTIALS = {
    "passwords": {name: f"segreta-{name}" for name in activation.MONGO_USERS},
}


def test_env_change_touches_only_the_requested_variable():
    text = 'JWT="a=b"\n\nMONGO_URL="mongodb://localhost:27017"\n# nota\nDB_NAME=x\n'

    assert activation.replace_env_value(text, "MONGO_URL", "nuovo") == (
        'JWT="a=b"\n\nMONGO_URL=nuovo\n# nota\nDB_NAME=x\n'
    )


@pytest.mark.parametrize("text", ["DB_NAME=x\n", "MONGO_URL=a\nMONGO_URL=b\n"])
def test_env_change_stops_when_the_variable_is_missing_or_repeated(text):
    with pytest.raises(activation.Stop):
        activation.replace_env_value(text, "MONGO_URL", "nuovo")


def test_mongod_conf_gets_the_password_once():
    conf = "net:\n  bindIp: 127.0.0.1\n#security:\n"
    changed = activation.conf_with_auth(conf)

    assert changed == conf + "\nsecurity:\n  authorization: enabled\n"
    with pytest.raises(activation.Stop):
        activation.conf_with_auth(changed)


def test_mongod_conf_loses_only_the_lines_added_for_the_password():
    conf = "net:\n  bindIp: 127.0.0.1\n"
    later = activation.conf_with_auth(conf) + "\noperationProfiling:\n  mode: off\n"

    assert activation.conf_without_auth(activation.conf_with_auth(conf)) == conf
    assert activation.conf_without_auth(later) == conf + "\noperationProfiling:\n  mode: off\n"
    assert activation.conf_without_auth(conf) == conf


@pytest.mark.parametrize(
    "security",
    [
        "\nsecurity:\n  authorization: enabled\n  keyFile: /etc/chiave\n",
        "\nsecurity:\n  keyFile: /etc/chiave\n  authorization: enabled\n",
    ],
)
def test_mongod_conf_changed_by_hand_is_not_guessed(security):
    with pytest.raises(activation.Stop):
        activation.conf_without_auth("net:\n  port: 27017\n" + security)


@pytest.fixture
def server_files(tmp_path, monkeypatch):
    """Server finto dopo 'password', con impostazioni cambiate nei giorni dopo."""
    backup = tmp_path / "backup"
    backup.mkdir()
    old_env = 'JWT_SECRET=a\nMONGO_URL="mongodb://localhost:27017"\nSMTP_HOST=\n'
    old_conf = "net:\n  bindIp: 127.0.0.1\n"
    (backup / "backend.env").write_text(old_env, newline="")
    (backup / "mongod.conf").write_text(old_conf, newline="")
    env, conf = tmp_path / ".env", tmp_path / "mongod.conf"
    with_password = activation.replace_env_value(old_env, "MONGO_URL", "mongodb://u:p@x")
    env.write_text(
        with_password.replace("SMTP_HOST=", "SMTP_HOST=posta.example.com") + "NUOVA=1\n",
        newline="",
    )
    conf.write_text(activation.conf_with_auth(old_conf), newline="")
    commands = []
    monkeypatch.setattr(activation, "BACKEND_ENV", env)
    monkeypatch.setattr(activation, "MONGOD_CONF", conf)
    monkeypatch.setattr(activation, "SYSTEMD_DIR", tmp_path)
    monkeypatch.setattr(activation, "load_credentials", lambda: {"backup": str(backup)})
    monkeypatch.setattr(activation, "run", lambda *args, **_: commands.append(args) or "")
    monkeypatch.setattr(activation, "wait_mongo", lambda: None)
    monkeypatch.setattr(activation, "restart_backend_and_check", lambda: None)
    monkeypatch.setattr(
        activation, "write_private",
        lambda path, text, **_: path.write_text(text, newline=""),
    )
    (tmp_path / activation.MEMORY_SERVICE).write_text("")
    return env, conf, commands


def test_undo_keeps_settings_changed_after_the_password(server_files):
    env, conf, commands = server_files

    activation.step_undo(confirm=lambda _: "SI")

    assert env.read_text() == (
        'JWT_SECRET=a\nMONGO_URL="mongodb://localhost:27017"\n'
        "SMTP_HOST=posta.example.com\nNUOVA=1\n"
    )
    assert conf.read_text() == "net:\n  bindIp: 127.0.0.1\n"
    assert commands == [
        ("systemctl", "disable", "--now", activation.MEMORY_SERVICE),
        ("systemctl", "restart", activation.MONGO_SERVICE),
    ]


def test_undo_stops_before_touching_anything_it_does_not_recognise(server_files):
    env, conf, commands = server_files
    conf.write_text(conf.read_text() + "  keyFile: /etc/chiave\n", newline="")
    before = env.read_text(), conf.read_text()

    with pytest.raises(activation.Stop):
        activation.step_undo(confirm=lambda _: "SI")

    assert (env.read_text(), conf.read_text()) == before
    assert commands == []


@pytest.mark.parametrize(
    ("hour", "minute", "allowed"),
    [
        (13, 0, False),
        (22, 14, False),
        (22, 15, True),
        (23, 39, True),
        (23, 40, False),
        (0, 0, False),
        (0, 19, False),
        (0, 20, True),
        (7, 59, True),
        (8, 0, False),
    ],
)
def test_restart_only_when_closed_and_away_from_midnight(hour, minute, allowed):
    now = datetime(2026, 12, 22, hour, minute, tzinfo=activation.ROME_TZ)

    assert activation.restart_allowed(now) is allowed


def test_each_user_has_only_the_role_it_needs():
    roles = {name: value[2:] for name, value in activation.MONGO_USERS.items()}

    assert roles["app"] == ("readWrite", "pastasciutta")
    assert roles["memory_source"] == ("read", "pastasciutta")
    assert roles["memory_store"] == ("readWrite", "pastasciutta_memory")


def test_memory_env_starts_off_and_turns_on_with_the_chosen_start(monkeypatch):
    monkeypatch.setattr(activation, "REPO", REPO)
    off = activation.memory_env_text(CREDENTIALS, active=False)
    on = activation.memory_env_text(CREDENTIALS, active=True)

    assert "MEMORY_DRY_RUN=true" in off
    assert "MEMORY_WRITE_ENABLED=false" in off
    assert "MEMORY_WRITE_ENABLED=true" in on
    assert "MEMORY_ACTIVATION_EPOCH_UTC=2026-03-25T23:00:00Z" in on
    assert "CHANGE_ME" not in off + on
    assert "segreta-admin" not in off + on


def test_last_history_result_ignores_progress_and_older_attempts():
    log = "\n".join([
        json.dumps({"ok": True, "mode": "load_history", "status": "interrupted"}),
        "2026-12-22 memory_history_progress orders_until=2026-06-01",
        json.dumps(
            {"ok": True, "mode": "load_history", "status": "complete"},
            indent=2,
        ),
        "",
    ])

    assert activation.last_history_result(log)["status"] == "complete"
    assert activation.last_history_result("solo avanzamenti") == {}
