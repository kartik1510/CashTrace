# CashTrace

Works out which invoices each bank payment has paid, even when the customer held back tax
(TDS) or paid several invoices at once. Sure matches are posted to a ledger; doubtful ones
wait for a person, with the reason written out.

## Screenshots

All data shown is made up.

**A payment with no invoice number.** Two invoices are found, both paid after TDS. The strip
shows where every rupee went, and the list underneath says why it waits for a person.

![A Rs 75,600 payment split across two invoices and the tax held back](screenshots/review-screen.jpg)

**Two choices give the same total**, so a person decides.

![A Rs 22,600 payment with two possible ways to apply it](screenshots/two-answers.jpg)

**On a phone**

<img src="screenshots/phone.jpg" alt="The same payment on a phone screen" width="320">

## Run it

In PowerShell, from this folder. Start Docker Desktop first.

Once, make your settings file and put your own database password in it (Git ignores it):

```powershell
Copy-Item .env.example .env
```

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

- http://127.0.0.1:8000 is the review screen: sign in with your token
- http://127.0.0.1:8000/docs lets you try every request (press **Authorize** and paste a token)
- `Ctrl+C` stops it. `docker compose down` stops the database and keeps its data.

## Test it

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use their own database, `cashtrace_test`, and empty it.

## Try it with the demo files

On the review screen: **Add invoices** (`demo/invoices.csv`), **Add bank statement**
(`demo/statement.csv`), then **Match waiting payments**. The six payments show:

| Payment | What happens |
|---|---|
| Rs 1,180 naming its invoice | Posts by itself |
| Rs 11,765 on an Rs 11,800 invoice | Posts, with Rs 35 as a bank charge |
| Rs 75,600, no invoice number | Two invoices found after TDS; waits for you |
| Rs 5,800, `SRV055` instead of `SRV-55` | Suggestion only |
| Rs 22,600 across two equal invoices | Two answers; you choose |
| Rs 500, unknown | Unmatched |

## Folders

| Folder | What it does |
|---|---|
| `app/core` | Settings, database, money, sign-in, safe file reading, audit log |
| `app/invoices`, `app/payments` | Reading the two CSV files |
| `app/matching` | Pure matching: no database, no web code, writes nothing |
| `app/posting` | Writes to the ledger and reverses; nothing is deleted |
| `app/review` | Runs matching, records decisions, approve and reject |
| `app/rules` | Rule settings and TDS rates |
| `app/web` | The review screen: plain HTML, CSS and JavaScript |
| `tests` | One folder per feature, plus `ledger_rules` (random sequences of actions) |

## Limits

- TDS rates come from commercial guides, not the law. They are settings.
- Rupees only. No connection to a real bank. Use made-up data.
- A payment that gives only a customer name takes about half a second to search.
- Not built yet: the email reader, name aliases, the accuracy measurement and Rule Replay.
- The "closest total" hint can show a worse miss than the nearest one.
- Two identical uploads at the same instant give one of them an error.
- Sign-in is a shared secret per user, meant for your own computer, not the internet.
