# CashTrace

Matches bank payments to invoices. **So far only a health check is built:** it says whether the application runs and can reach the database.

## Run it

In PowerShell, from this folder. Start Docker Desktop first.

```powershell
docker compose up -d --wait
```

Create the Python environment (once):

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run the test:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Start the application:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- http://127.0.0.1:8000/health answers `{"status":"ok","database":"ok"}`
- http://127.0.0.1:8000/docs is a page where you can try the API
- `Ctrl+C` stops the application. `docker compose down` stops the database and keeps its data.

## What each file does

| File | In simple words |
|---|---|
| `docker-compose.yml` | Describes the PostgreSQL database that Docker runs for us |
| `requirements.txt` | The Python libraries, with exact versions |
| `pytest.ini` | Tells the test tool where the tests and the code are |
| `.gitignore` | Files that Git must not save |
| `app/main.py` | The front door: creates the application and plugs in each feature |
| `app/core/config.py` | Settings: here, only the database address |
| `app/core/database.py` | The connection to the database; each request gets its own session |
| `app/health/router.py` | `GET /health`: asks the database `SELECT 1` and reports the result |
| `tests/health/test_health.py` | Calls `/health` and checks the answer |
| `__init__.py` files | Mark a folder as part of the Python package |
| `docs/` | The design report and the build plan |

Folders are organised by feature: everything about one feature sits together. `core/` holds what all features share.

## If something goes wrong

| You see | Likely reason |
|---|---|
| `503` and `database unavailable` | The database is not running: run `docker compose up -d --wait` |
| `failed to connect to the docker API` | Docker Desktop is not running |
| `port is already allocated` | Another PostgreSQL uses port 5432 |
