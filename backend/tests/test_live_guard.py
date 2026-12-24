import pytest

import live_guard
from live_guard import UnsafeEnvironment, check_environment, prepare_environment


class FakeDatabase(dict):
    def __getattr__(self, name):
        return self[name]


class FakeCollection:
    def __init__(self, document):
        self.document = document

    def find_one(self, *_args):
        return self.document


class FakeMongo:
    names = ["admin", "pastasciutta_refactor_test_x"]
    marker = {"_id": live_guard.MARKER_ID}

    def __init__(self, *_args, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def list_database_names(self):
        return self.names

    def __getitem__(self, _name):
        return FakeDatabase({
            live_guard.MARKER_COLLECTION: FakeCollection(self.marker),
            "restaurants": FakeCollection({"id": "casuale"}),
        })


class FakeResponse:
    def __init__(self, account_id):
        self.account_id = account_id

    def json(self):
        return {"restaurant": {"id": self.account_id}}


@pytest.fixture
def service(monkeypatch):
    calls = []

    def post(url, **_kwargs):
        calls.append(url)
        return FakeResponse("casuale")

    monkeypatch.setattr(live_guard, "MongoClient", FakeMongo)
    monkeypatch.setattr("requests.post", post)
    return calls


def _env(**overrides):
    return {
        "REACT_APP_BACKEND_URL": "http://127.0.0.1:8001",
        "PASTA_TEST_PASSWORD": "inventata",
        "MONGO_URL": "mongodb://127.0.0.1:27099",
        "DB_NAME": "pastasciutta_refactor_test_x",
        **overrides,
    }


def test_disposable_environment_is_accepted(service):
    check_environment(_env())

    assert service == ["http://127.0.0.1:8001/api/auth/login"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"REACT_APP_BACKEND_URL": "https://pasta-app.it"},
        {"PASTA_TEST_PASSWORD": ""},
        {"DB_NAME": "pastasciutta"},
        {"DB_NAME": "test_database"},
        {"DB_NAME": ""},
        {"MONGO_URL": ""},
        {"MONGO_URL": "mongodb://db.example.com:27017"},
        {"MONGO_URL": "mongodb://127.0.0.1:27017,db.example.com:27017"},
        {"MONGO_URL": "non un indirizzo"},
    ],
)
def test_wrong_settings_stop_before_calling_the_service(service, overrides):
    with pytest.raises(UnsafeEnvironment):
        check_environment(_env(**overrides))

    assert service == []


def test_server_with_the_real_database_is_refused(service, monkeypatch):
    monkeypatch.setattr(FakeMongo, "names", ["pastasciutta", "pastasciutta_refactor_test_x"])

    for env in (
        _env(),
        _env(REACT_APP_BACKEND_URL="", PASTA_RUN_ISOLATED_INTEGRATION="1"),
        {"RUN_MEMORY_LIVE_TESTS": "1"},
    ):
        with pytest.raises(UnsafeEnvironment, match="database vero"):
            check_environment(env)
    assert service == []


def test_database_without_the_label_is_refused(service, monkeypatch):
    monkeypatch.setattr(FakeMongo, "marker", None)

    with pytest.raises(UnsafeEnvironment, match="etichetta"):
        check_environment(_env())
    assert service == []


def test_service_connected_to_another_database_is_refused(service, monkeypatch):
    monkeypatch.setattr("requests.post", lambda *_args, **_kwargs: FakeResponse("altro"))

    with pytest.raises(UnsafeEnvironment, match="due database diversi"):
        check_environment(_env())


def test_ordinary_tests_never_get_a_reachable_database():
    env = {"MONGO_URL": "mongodb://127.0.0.1:27017", "DB_NAME": "pastasciutta"}
    prepare_environment(env)

    assert env["MONGO_URL"] == live_guard.NO_DATABASE["MONGO_URL"]
    assert env["DB_NAME"] == live_guard.NO_DATABASE["DB_NAME"]
    # Vuoti e non assenti: cosi backend/.env non li puo riaccendere.
    assert env["REACT_APP_BACKEND_URL"] == env["RUN_MEMORY_LIVE_TESTS"] == ""
    check_environment(env)


def test_requested_test_environment_is_left_untouched():
    env = _env()
    prepare_environment(env)

    assert env["MONGO_URL"] == "mongodb://127.0.0.1:27099"
    assert env["DB_NAME"] == "pastasciutta_refactor_test_x"
