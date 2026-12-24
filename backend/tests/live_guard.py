"""Impedisce ai test che scrivono di toccare un database vero.

Alcuni test cancellano ordini, conteggi e interi database. Partono solo se il
server e il database sono su questo computer, usa e getta e collegati tra loro.
"""
from urllib.parse import urlsplit

from pymongo import MongoClient
from pymongo.errors import PyMongoError
from pymongo.uri_parser import parse_uri


TEST_DB_PREFIXES = ("pastasciutta_p0_live_test_", "pastasciutta_refactor_test_")
REAL_DB = "pastasciutta"
MARKER_COLLECTION = "test_environment"
MARKER_ID = "usa-e-getta"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

HTTP_SWITCH = "REACT_APP_BACKEND_URL"
ISOLATED_SWITCH = "PASTA_RUN_ISOLATED_INTEGRATION"
MEMORY_SWITCH = "RUN_MEMORY_LIVE_TESTS"
NO_DATABASE = {
    "MONGO_URL": "mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=300",
    "DB_NAME": "pastasciutta_test_senza_database",
}


class UnsafeEnvironment(Exception):
    pass


def uses_app_database(env) -> bool:
    return bool(env.get(HTTP_SWITCH)) or env.get(ISOLATED_SWITCH) == "1"


def prepare_environment(env) -> None:
    """I test normali non devono poter raggiungere il database di backend/.env."""
    for switch in (HTTP_SWITCH, ISOLATED_SWITCH, MEMORY_SWITCH):
        env.setdefault(switch, "")
    if not uses_app_database(env):
        env.update(NO_DATABASE)
    env.setdefault("JWT_SECRET", "solo-per-i-test-mai-usato-in-produzione")


def _check_mongo_server(url: str) -> None:
    try:
        hosts = {host for host, _ in parse_uri(url)["nodelist"]}
    except Exception as error:
        raise UnsafeEnvironment("indirizzo di MongoDB non valido") from error
    if not hosts <= LOCAL_HOSTS:
        raise UnsafeEnvironment("MongoDB non e su questo computer")
    try:
        with MongoClient(url, serverSelectionTimeoutMS=3000) as client:
            names = client.list_database_names()
    except PyMongoError as error:
        raise UnsafeEnvironment("non riesco a controllare il server MongoDB") from error
    if REAL_DB in names:
        raise UnsafeEnvironment(
            f"questo server MongoDB contiene il database vero '{REAL_DB}'"
        )


def _check_app_database(env) -> None:
    if not env.get("MONGO_URL") or not env.get("DB_NAME"):
        raise UnsafeEnvironment("servono MONGO_URL e DB_NAME scritti nel comando")
    if not env["DB_NAME"].startswith(TEST_DB_PREFIXES):
        raise UnsafeEnvironment(f"'{env['DB_NAME']}' non e un database di prova")
    _check_mongo_server(env["MONGO_URL"])


def _check_http_service(env) -> None:
    """Il server risponde con gli stessi account casuali creati dal seed."""
    import requests

    if urlsplit(env[HTTP_SWITCH]).hostname not in LOCAL_HOSTS:
        raise UnsafeEnvironment("il server da provare non e su questo computer")
    if not env.get("PASTA_TEST_PASSWORD"):
        raise UnsafeEnvironment("manca PASTA_TEST_PASSWORD")
    _check_app_database(env)
    with MongoClient(env["MONGO_URL"], serverSelectionTimeoutMS=3000) as client:
        database = client[env["DB_NAME"]]
        marked = database[MARKER_COLLECTION].find_one({"_id": MARKER_ID})
        account = database.restaurants.find_one({"username": "Flaminio"}, {"id": 1})
    if not marked or not account:
        raise UnsafeEnvironment(
            "manca l'etichetta 'database di prova': "
            "lanciare prima backend/scripts/seed_test_environment.py"
        )
    try:
        response = requests.post(
            f"{env[HTTP_SWITCH].rstrip('/')}/api/auth/login",
            json={"username": "Flaminio", "password": env["PASTA_TEST_PASSWORD"]},
            timeout=15,
        )
        service_id = response.json()["restaurant"]["id"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        raise UnsafeEnvironment("il server di prova non accetta il login") from error
    if service_id != account["id"]:
        raise UnsafeEnvironment("il server e MONGO_URL usano due database diversi")


def check_environment(env) -> None:
    """Solleva UnsafeEnvironment prima che un test possa scrivere."""
    if env.get(HTTP_SWITCH):
        _check_http_service(env)
    elif env.get(ISOLATED_SWITCH) == "1":
        _check_app_database(env)
    if env.get(MEMORY_SWITCH) == "1":
        _check_mongo_server(
            env.get("MEMORY_TEST_MONGO_URL", "mongodb://127.0.0.1:27017")
        )
