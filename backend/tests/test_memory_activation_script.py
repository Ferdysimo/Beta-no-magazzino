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
