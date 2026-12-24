# Credenziali di test

Le credenziali non devono essere salvate nel repository, neppure per ambienti di test condivisi.

- Conservare le password operative nel password manager concordato.
- Passare le credenziali ai test live tramite variabili d'ambiente locali non versionate.
- Per i test che scrivono creare database, account ed etichetta con `backend/scripts/seed_test_environment.py`; `manage_account.py` serve per singoli account.
- Non riutilizzare mai in produzione password create per test automatici.

Endpoint di login: `POST /api/auth/login` con body `{"username": "...", "password": "..."}`.

## Test che scrivono

Servono un MongoDB locale senza il database `pastasciutta` e un backend locale avviato
con le stesse variabili. Altrimenti pytest si ferma prima di qualunque scrittura.

```bash
cd backend
export APP_ENV=test JWT_SECRET=... PASTA_TEST_PASSWORD=...
export MONGO_URL=mongodb://127.0.0.1:27099 DB_NAME=pastasciutta_refactor_test_prova
python scripts/seed_test_environment.py
python -m uvicorn server:app --host 127.0.0.1 --port 8014   # in un altro terminale
REACT_APP_BACKEND_URL=http://127.0.0.1:8014 python -m pytest tests/test_multi_tenancy.py
```

Senza `REACT_APP_BACKEND_URL` la suite ignora `backend/.env` e non raggiunge alcun database.
