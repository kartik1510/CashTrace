# CashTrace

Works out which invoices each bank payment has paid, even when the customer held back tax
(TDS) or paid several invoices at once. Sure matches are posted to a ledger; doubtful ones
wait for a person, with the reason written out.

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

Create the tables:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Choose who may sign in, as `name:token`. There is no default, so nobody can get in until you
do this. Make your own long tokens:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(24))"
```

```powershell
$env:CASHTRACE_USERS = "meera:PASTE-A-TOKEN,ravi:PASTE-ANOTHER"
```

Start the application:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app
```

- http://127.0.0.1:8000/docs lets you try every request (press **Authorize** and paste a token)
- `Ctrl+C` stops it. `docker compose down` stops the database and keeps its data.

## Test it

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use their own database, `cashtrace_test`, and empty it.

## Try it with the sample files

Upload `tests/data/invoices.csv` to `POST /imports/invoices`, then `tests/data/statement.csv`
to `POST /imports/statements`, then call `POST /matching/run`.

## Folders

| Folder | What it does |
|---|---|
| `app/core` | Settings, database, money, sign-in, safe file reading, audit log |
| `app/invoices`, `app/payments` | Reading the two CSV files |
| `app/matching` | Pure matching: no database, no web code, writes nothing |
| `app/posting` | Writes to the ledger and reverses; nothing is deleted |
| `app/review` | Runs matching, records decisions, approve and reject |
| `app/rules` | Rule settings and TDS rates |
| `tests` | One folder per feature, plus `ledger_rules` (random sequences of actions) |
| `docs` | Design report and build plan |

## Limits

- TDS rates come from commercial guides, not the law. They are settings.
- Rupees only. No connection to a real bank. Use made-up data.
- Sign-in is a shared secret per user, meant for your own computer, not the internet.
