#!/opt/pastasciutta/backend/venv/bin/python
"""Password di MongoDB e accensione della Memoria operativa, un passo alla volta.

Da lanciare sulla VPS come root, nell'ordine:

  prepara    copia di sicurezza sul server, utenti e password casuali (app accesa)
  password   mette la password al database; se qualcosa non va torna indietro
  memoria    installa la Memoria spenta e la prova senza scrivere
  storico    accende la raccolta e carica i mesi passati, in sottofondo
  avvia      avvia la Memoria, solo se lo storico e entrato tutto
  stato      dice a che punto siamo, senza cambiare niente
  annulla    emergenza: toglie la password, senza toccare le altre impostazioni

Le password non passano mai dallo schermo: stanno in un file leggibile solo da root.
"""
import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError


ROME_TZ = ZoneInfo("Europe/Rome")
REPO = Path("/opt/pastasciutta")
BACKEND_ENV = REPO / "backend" / ".env"
PYTHON = REPO / "backend" / "venv" / "bin" / "python"
MONGOD_CONF = Path("/etc/mongod.conf")
CREDENTIALS = Path("/root/pastasciutta-mongo.json")
BACKUP_ROOT = Path("/var/backups/pastasciutta")
MEMORY_ENV = Path("/etc/pastasciutta/memory.env")
SYSTEMD_DIR = Path("/etc/systemd/system")
MONGO_HOST = "127.0.0.1:27017"
BACKEND_URL = "http://127.0.0.1:8001/api/"

APP_DB = "pastasciutta"
MEMORY_DB = "pastasciutta_memory"
BACKEND_SERVICE = "pastasciutta-backend.service"
MONGO_SERVICE = "mongod.service"
MEMORY_SERVICE = "pastasciutta-memory.service"
HISTORY_UNIT = "pastasciutta-memory-storico.service"
MEMORY_USER = "pastasciutta-memory"
MEMORY_EPOCH = "2026-03-25T23:00:00Z"
AUTH_BLOCK = "\nsecurity:\n  authorization: enabled\n"

# nome: (utente, database dove vive, ruolo, database del ruolo)
MONGO_USERS = {
    "admin": ("pasta_admin", "admin", "root", "admin"),
    "backup": ("pasta_backup", "admin", "backup", "admin"),
    "app": ("pasta_app", APP_DB, "readWrite", APP_DB),
    "memory_source": ("memory_source_user", APP_DB, "read", APP_DB),
    "memory_store": ("memory_store_user", MEMORY_DB, "readWrite", MEMORY_DB),
}


class Stop(Exception):
    """Condizione che ferma il passo, con un messaggio per chi lancia."""


def say(text: str) -> None:
    try:
        print(text, flush=True)
    except OSError:
        # Terminale caduto a meta: il passo deve finire lo stesso.
        pass


def run(*command: str, check: bool = True, timeout: int = 120) -> str:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if check and result.returncode:
        raise Stop(f"{command[0]} non riuscito: {result.stderr.strip()[-300:]}")
    return result.stdout


# --- funzioni pure, coperte dai test -------------------------------------


def env_line(text: str, name: str) -> re.Match:
    """La riga di una variabile: nome fino a '=' e valore com'e scritto."""
    found = list(re.finditer(
        rf"^([ \t]*(?:export[ \t]+)?{re.escape(name)}[ \t]*=)(.*)$", text, re.M
    ))
    if len(found) != 1:
        raise Stop(f"{name} deve comparire una volta sola nel file")
    return found[0]


def replace_env_value(text: str, name: str, value: str) -> str:
    """Cambia una sola variabile del file .env e lascia intatto il resto."""
    line = env_line(text, name)
    return f"{text[:line.start(2)]}{value}{text[line.end(2):]}"


def conf_has_security(text: str) -> bool:
    return re.search(r"^security\s*:", text, re.M) is not None


def conf_with_auth(text: str) -> str:
    if conf_has_security(text):
        raise Stop("mongod.conf contiene gia una sezione security")
    return text.rstrip("\n") + "\n" + AUTH_BLOCK


def conf_without_auth(text: str) -> str:
    """Toglie solo le righe aggiunte da conf_with_auth."""
    if not conf_has_security(text):
        return text
    # Una riga rientrata subito dopo vuol dire che la sezione e stata ampliata.
    changed, count = re.subn(re.escape(AUTH_BLOCK) + r"(?![ \t]+\S)", "", text)
    if count != 1 or conf_has_security(changed):
        raise Stop("La sezione security di mongod.conf e cambiata: va tolta a mano")
    return changed


def restart_allowed(now: datetime) -> bool:
    """Solo a locali chiusi e mai a cavallo dell'azzeramento di mezzanotte."""
    minutes = now.hour * 60 + now.minute
    return 22 * 60 + 15 <= minutes < 23 * 60 + 40 or 20 <= minutes < 8 * 60


def mongo_uri(name: str, credentials: dict) -> str:
    user, auth_db, _, role_db = MONGO_USERS[name]
    password = credentials["passwords"][name]
    return f"mongodb://{user}:{password}@{MONGO_HOST}/{role_db}?authSource={auth_db}"


def last_history_result(log: str) -> dict:
    """Ultimo esito stampato da load-history nel registro dell'unita."""
    decoder = json.JSONDecoder()
    found = {}
    for match in re.finditer(r"^\{", log, re.M):
        try:
            value, _ = decoder.raw_decode(log, match.start())
        except ValueError:
            continue
        if isinstance(value, dict) and (
            value.get("mode") == "load_history" or value.get("ok") is False
        ):
            found = value
    return found


# --- file e servizi ------------------------------------------------------


def write_private(path: Path, text: str, *, like: Path = None, mode: int = 0o600):
    """Scrittura atomica: il file vecchio resta intero fino all'ultimo."""
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if like is not None:
            owner = like.stat()
            os.chown(temporary, owner.st_uid, owner.st_gid)
            mode = owner.st_mode & 0o777
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def read_text(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def load_credentials() -> dict:
    if not CREDENTIALS.exists():
        raise Stop("Mancano gli utenti del database: lanciare prima 'prepara'")
    return json.loads(read_text(CREDENTIALS))


def client(uri: str) -> MongoClient:
    return MongoClient(uri, serverSelectionTimeoutMS=3000, appname="accensione")


def anonymous_allowed() -> bool:
    with client(f"mongodb://{MONGO_HOST}") as mongo:
        try:
            mongo[APP_DB].restaurants.find_one({}, {"_id": 1})
            return True
        except OperationFailure:
            return False


def wait_mongo(seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while True:
        try:
            with client(f"mongodb://{MONGO_HOST}") as mongo:
                mongo.admin.command("ping")
            return
        except PyMongoError:
            if time.monotonic() > deadline:
                raise Stop("MongoDB non risponde dopo il riavvio")
            time.sleep(1)


def create_missing_users(credentials: dict) -> None:
    """Finche il database e aperto; rilanciabile se si era interrotto a meta."""
    with client(f"mongodb://{MONGO_HOST}") as mongo:
        for name, (user, auth_db, role, role_db) in MONGO_USERS.items():
            if mongo[auth_db].command("usersInfo", user)["users"]:
                continue
            mongo[auth_db].command(
                "createUser",
                user,
                pwd=credentials["passwords"][name],
                roles=[{"role": role, "db": role_db}],
            )


def check_credentials(credentials: dict) -> None:
    for name in MONGO_USERS:
        with client(mongo_uri(name, credentials)) as mongo:
            try:
                mongo[MONGO_USERS[name][3]].command("ping")
                mongo.admin.command("connectionStatus")
            except PyMongoError as error:
                raise Stop(f"L'utente {MONGO_USERS[name][0]} non entra: {error}")


def restart_backend_and_check(seconds: int = 45) -> None:
    """L'app e sana quando risponde e ha letto i locali dal database."""
    started = int(time.time())
    run("systemctl", "restart", BACKEND_SERVICE)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        time.sleep(1)
        log = run(
            "journalctl", "-u", BACKEND_SERVICE, "--since", f"@{started}",
            "--no-pager", "-o", "cat",
            check=False,
        )
        if re.search(
            r"requires authentication|Authentication failed|not authorized",
            log,
        ):
            raise Stop("L'app e partita ma il database le rifiuta l'accesso")
        loaded = re.search(r"location cache populated: (\d+) entries", log)
        if not loaded or int(loaded.group(1)) == 0:
            continue
        try:
            with urllib.request.urlopen(BACKEND_URL, timeout=5) as response:
                if response.status == 200:
                    say(f"  app riavviata, locali letti: {loaded.group(1)}")
                    return
        except (urllib.error.URLError, OSError):
            continue
    raise Stop("L'app non e tornata su in tempo")


# --- passi ---------------------------------------------------------------


def step_prepare() -> None:
    values = dotenv_values(BACKEND_ENV)
    if values.get("DB_NAME") != APP_DB:
        raise Stop(f"DB_NAME non e {APP_DB}: fermarsi e capire")
    current = urlsplit(values.get("MONGO_URL") or "")
    if current.hostname not in {"127.0.0.1", "localhost"}:
        raise Stop("L'app usa un database che non sta su questo server")
    replace_env_value(read_text(BACKEND_ENV), "MONGO_URL", "prova")

    if CREDENTIALS.exists():
        credentials = load_credentials()
        if anonymous_allowed():
            create_missing_users(credentials)
        check_credentials(credentials)
        say("Utenti gia creati e funzionanti: si puo passare a 'password'.")
        return
    if current.username or not anonymous_allowed():
        raise Stop("Il database ha gia una password: fermarsi e capire")
    conf_with_auth(read_text(MONGOD_CONF))
    with client(f"mongodb://{MONGO_HOST}") as mongo:
        existing = [
            user["user"]
            for name in ("admin", APP_DB, MEMORY_DB)
            for user in mongo[name].command("usersInfo")["users"]
        ]
        if existing:
            raise Stop(f"Nel database ci sono gia utenti: {existing}")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = BACKUP_ROOT / f"memoria-{stamp}"
        backup.mkdir(mode=0o700, parents=True)
        shutil.copy2(BACKEND_ENV, backup / "backend.env")
        shutil.copy2(MONGOD_CONF, backup / "mongod.conf")
        archive = backup / "pastasciutta.archive.gz"
        say("Copio il database sul server...")
        run(
            "nice", "-n", "10", "mongodump", "--quiet",
            "--host", MONGO_HOST, "--db", APP_DB,
            f"--archive={archive}", "--gzip",
            timeout=1200,
        )
        if archive.stat().st_size < 1024:
            raise Stop("La copia del database e vuota")
        os.chmod(archive, 0o600)
        say(f"  copia fatta: {archive.stat().st_size // 1048576} MB in {backup}")

        credentials = {
            "created_at": stamp,
            "backup": str(backup),
            "passwords": {name: secrets.token_hex(24) for name in MONGO_USERS},
        }
        # Prima il file, poi gli utenti: una password creata non si perde mai.
        write_private(CREDENTIALS, json.dumps(credentials, indent=2) + "\n")
    create_missing_users(credentials)
    check_credentials(credentials)
    say("Utenti creati e provati. L'app non e stata toccata.")


def step_password(*, now: datetime = None, confirm=input) -> None:
    credentials = load_credentials()
    if not anonymous_allowed():
        raise Stop("La password e gia attiva: usare 'stato'")
    if not restart_allowed(now or datetime.now(ROME_TZ)):
        raise Stop(
            "Si puo fare solo tra le 22:15 e le 23:40, oppure dalle 00:20 alle 8"
        )
    check_credentials(credentials)
    answer = confirm("L'app si ferma per qualche secondo. Scrivi SI per andare: ")
    if answer.strip().upper() != "SI":
        raise Stop("Annullato, nessuna modifica")
    # Se cade la connessione SSH il passo arriva comunque in fondo.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    # Le copie da cui si torna indietro si rifanno adesso, con i file di adesso.
    backup = Path(credentials["backup"])
    shutil.copy2(BACKEND_ENV, backup / "backend.env")
    shutil.copy2(MONGOD_CONF, backup / "mongod.conf")
    try:
        say("1/3 L'app entra con il suo utente")
        app_uri = mongo_uri("app", credentials)
        write_private(
            BACKEND_ENV,
            replace_env_value(read_text(BACKEND_ENV), "MONGO_URL", app_uri),
            like=BACKEND_ENV,
        )
        if dotenv_values(BACKEND_ENV).get("MONGO_URL") != app_uri:
            raise Stop("Il file .env non si rilegge come previsto")
        restart_backend_and_check()

        say("2/3 Il database chiede la password")
        write_private(
            MONGOD_CONF,
            conf_with_auth(read_text(MONGOD_CONF)),
            like=MONGOD_CONF,
        )
        run("systemctl", "restart", MONGO_SERVICE)
        wait_mongo()
        if anonymous_allowed():
            raise Stop("Il database si apre ancora senza password")
        check_credentials(credentials)

        say("3/3 Riavvio l'app e controllo che legga i dati")
        restart_backend_and_check()
    except BaseException as error:
        say(f"Qualcosa non va ({error}). Rimetto tutto com'era.")
        restore_previous(credentials)
        raise Stop("Password non attivata. L'app gira come prima.")
    say("Password attiva: senza credenziali il database non risponde piu.")


def restore_previous(credentials: dict) -> None:
    """Dopo un'attivazione fallita: le copie sono di pochi secondi prima."""
    backup = Path(credentials["backup"])
    write_private(MONGOD_CONF, read_text(backup / "mongod.conf"), like=MONGOD_CONF)
    write_private(BACKEND_ENV, read_text(backup / "backend.env"), like=BACKEND_ENV)
    run("systemctl", "restart", MONGO_SERVICE)
    wait_mongo()
    restart_backend_and_check()


def step_undo(*, confirm=input) -> None:
    credentials = load_credentials()
    answer = confirm(
        "Il database resta senza password. Se il problema e solo la Memoria basta "
        "fermare la Memoria. Scrivi SI per andare: "
    )
    if answer.strip().upper() != "SI":
        raise Stop("Annullato, nessuna modifica")
    # Possono essere passati giorni: si toccano solo le righe cambiate da
    # 'password', e i testi si preparano prima di fermare qualcosa.
    old_env = read_text(Path(credentials["backup"]) / "backend.env")
    new_env = replace_env_value(
        read_text(BACKEND_ENV), "MONGO_URL", env_line(old_env, "MONGO_URL").group(2)
    )
    new_conf = conf_without_auth(read_text(MONGOD_CONF))
    if (SYSTEMD_DIR / MEMORY_SERVICE).exists():
        run("systemctl", "disable", "--now", MEMORY_SERVICE)
    write_private(MONGOD_CONF, new_conf, like=MONGOD_CONF)
    write_private(BACKEND_ENV, new_env, like=BACKEND_ENV)
    run("systemctl", "restart", MONGO_SERVICE)
    wait_mongo()
    restart_backend_and_check()
    say("Password tolta. Le altre impostazioni e i dati non sono stati toccati.")


def memory_env_text(credentials: dict, *, active: bool) -> str:
    text = read_text(REPO / "deploy" / "memory.env.example").replace("\r\n", "\n")
    changes = {
        "SOURCE_MONGO_URL": mongo_uri("memory_source", credentials),
        "MEMORY_MONGO_URL": mongo_uri("memory_store", credentials),
    }
    if active:
        changes.update(
            MEMORY_DRY_RUN="false",
            MEMORY_WRITE_ENABLED="true",
            MEMORY_ACTIVATION_EPOCH_UTC=MEMORY_EPOCH,
        )
    for name, value in changes.items():
        text = replace_env_value(text, name, value)
    return text


def write_memory_env(credentials: dict, *, active: bool) -> None:
    write_private(MEMORY_ENV, memory_env_text(credentials, active=active), mode=0o640)
    shutil.chown(MEMORY_ENV, "root", MEMORY_USER)


def memory_command(command: str, unit: str, *extra: str) -> list[str]:
    """Comando della Memoria con il suo utente e il suo file di configurazione."""
    return [
        "systemd-run", f"--unit={unit}", "--collect", *extra,
        f"--property=User={MEMORY_USER}",
        f"--property=Group={MEMORY_USER}",
        f"--property=EnvironmentFile={MEMORY_ENV}",
        f"--property=WorkingDirectory={REPO / 'backend'}",
        "--property=Nice=10",
        "--property=MemoryMax=512M",
        "--property=NoNewPrivileges=true",
        "--setenv=PYTHONUNBUFFERED=1",
        "--setenv=PYTHONDONTWRITEBYTECODE=1",
        str(PYTHON), "-m", "memory_worker", command,
    ]


def is_active(unit: str) -> bool:
    return run("systemctl", "is-active", unit, check=False).strip() in {
        "active",
        "activating",
    }


def start_memory_and_check(mode: str, seconds: int = 90) -> None:
    """Avvia il servizio e aspetta il primo giro; se fallisce lo ferma."""
    started = int(time.time())
    run("systemctl", "start", MEMORY_SERVICE)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        time.sleep(3)
        log = run(
            "journalctl", "-u", MEMORY_SERVICE, "--since", f"@{started}",
            "--no-pager", "-o", "cat",
            check=False,
        )
        if f"memory_cycle_ok mode={mode}" in log:
            return
        if "memory_cycle_failed" in log:
            break
    run("systemctl", "stop", MEMORY_SERVICE)
    raise Stop("Il primo giro non e riuscito: Memoria fermata, app non toccata")


def step_memory() -> None:
    credentials = load_credentials()
    if anonymous_allowed():
        raise Stop("Prima serve la password al database: lanciare 'password'")
    check_credentials(credentials)
    if MEMORY_ENV.exists() and "MEMORY_WRITE_ENABLED=true" in read_text(MEMORY_ENV):
        raise Stop("La raccolta e gia accesa: usare 'stato'")
    if not run("getent", "passwd", MEMORY_USER, check=False):
        run(
            "useradd", "--system", "--user-group", "--create-home",
            "--home-dir", f"/var/lib/{MEMORY_USER}",
            "--shell", "/usr/sbin/nologin", MEMORY_USER,
        )
    MEMORY_ENV.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    shutil.chown(MEMORY_ENV.parent, "root", MEMORY_USER)
    write_memory_env(credentials, active=False)
    write_private(
        SYSTEMD_DIR / MEMORY_SERVICE,
        read_text(REPO / "deploy" / f"{MEMORY_SERVICE}.example").replace(
            "\r\n", "\n"
        ),
        mode=0o644,
    )
    run("systemctl", "daemon-reload")
    state = run("systemctl", "show", "-p", "LoadState", "--value", MEMORY_SERVICE)
    if state.strip() != "loaded":
        raise Stop("Il servizio della Memoria non e valido per systemd")
    output = run(
        *memory_command(
            "preflight", "pastasciutta-memory-prova", "--pipe", "--wait", "--quiet",
        ),
        timeout=90,
    )
    result = json.loads(output[output.index("{"):])
    source = result["source"]["credentials"]
    store = result["memory"]["credentials"]
    if (
        not result.get("ok")
        or result.get("writes_performed") != 0
        or not source["authentication_visible"]
        or source["write_capable"]
        or source["unclassified_roles"]
        or not store["write_capable"]
        or store["unclassified_roles"]
    ):
        raise Stop("La prova della Memoria non e pulita: fermarsi e capire")
    counts = result["source"].get("estimated_counts") or {}
    say(f"  dati visibili: {sum(counts.values())} righe in {len(counts)} raccolte")
    start_memory_and_check("dry_run")
    run("systemctl", "stop", MEMORY_SERVICE)
    say("  servizio provato a vuoto: niente scritto")
    say("Memoria installata e spenta. Legge i dati dell'app e non puo modificarli.")


def step_history() -> None:
    credentials = load_credentials()
    if not (SYSTEMD_DIR / MEMORY_SERVICE).exists():
        raise Stop("Lanciare prima 'memoria'")
    if is_active(MEMORY_SERVICE):
        raise Stop("La Memoria e gia avviata")
    if is_active(HISTORY_UNIT):
        raise Stop("Il caricamento sta gia girando: usare 'stato'")
    write_memory_env(credentials, active=True)
    run(*memory_command("load-history", HISTORY_UNIT, "--quiet"))
    say("Caricamento partito in sottofondo: si puo chiudere il terminale.")
    say("Per vedere a che punto e: 'stato'.")


def history_log() -> str:
    return run(
        "journalctl", "-u", HISTORY_UNIT, "--no-pager", "-o", "cat", "-n", "400",
        check=False,
    )


def quarantine_count(credentials: dict) -> int:
    with client(mongo_uri("memory_store", credentials)) as mongo:
        return mongo[MEMORY_DB].memory_quarantine.count_documents({})


def step_start() -> None:
    credentials = load_credentials()
    if is_active(HISTORY_UNIT):
        raise Stop("Il caricamento non e ancora finito")
    result = last_history_result(history_log())
    if result.get("status") != "complete":
        raise Stop("Il caricamento non e completo: rilanciare 'storico'")
    if quarantine_count(credentials):
        raise Stop("Ci sono righe scartate: capire quali prima di avviare")
    start_memory_and_check("active")
    say("Memoria accesa: primo giro riuscito.")
    say("Dopo 24-48 ore senza problemi si potra farla ripartire col server.")


def step_status() -> None:
    credentials = load_credentials() if CREDENTIALS.exists() else None
    say(f"Utenti del database: {'creati' if credentials else 'non creati'}")
    say(f"Password attiva: {'no' if anonymous_allowed() else 'si'}")
    for name, unit in (
        ("App", BACKEND_SERVICE),
        ("Database", MONGO_SERVICE),
        ("Memoria", MEMORY_SERVICE),
        ("Caricamento storico", HISTORY_UNIT),
    ):
        state = run("systemctl", "is-active", unit, check=False).strip()
        say(f"{name}: {state or 'non installato'}")
    log = history_log() if credentials else ""
    result = last_history_result(log)
    if result:
        say(f"Esito storico: {json.dumps(result, ensure_ascii=False)}")
    progress = [line for line in log.splitlines() if "memory_history_" in line]
    if progress:
        say(f"Ultimo avanzamento: {progress[-1]}")
    if MEMORY_ENV.exists() and credentials:
        say(f"Righe scartate: {quarantine_count(credentials)}")
    free = shutil.disk_usage("/").free // (1024 ** 3)
    say(f"Spazio libero: {free} GB")


STEPS = {
    "prepara": step_prepare,
    "password": step_password,
    "memoria": step_memory,
    "storico": step_history,
    "avvia": step_start,
    "stato": step_status,
    "annulla": step_undo,
}


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("passo", choices=list(STEPS))
    step = parser.parse_args(arguments).passo
    if os.geteuid() != 0:
        say("FERMO: va lanciato con sudo")
        return 1
    try:
        STEPS[step]()
    except (Stop, PyMongoError, OSError, subprocess.SubprocessError) as error:
        say(f"FERMO: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
