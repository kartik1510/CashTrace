# CashTrace

**Matches the money a business receives to the invoices it has paid, even when the amounts do
not agree.**

A company sends invoices, and later money appears in its bank account with a short note. Someone
has to work out which invoices that money paid. In India this is rarely a simple lookup: the
customer often holds back tax (TDS) before paying, sends one transfer for several invoices, or
leaves the invoice number out or mistypes it.

CashTrace reads the invoices and the bank statement, works out the match, **posts only the sure
ones by itself**, and sends the rest to a person with the reason written out.

## What it does

- Imports invoices and bank statements from CSV files, and never stores the same line twice
- Matches payments made **in full or after TDS**, across **one or several invoices**
- Finds combinations of invoices when the note names none
- Suggests near misses such as `SRV055` for `SRV-55`, and explains small bank charges
- Shows **why** a payment waits, and why other invoices were not chosen
- Lets a person approve, reject, match again, choose invoices by hand, or reverse a posting
- Keeps a ledger where nothing is ever deleted, and an audit log of who did what

## Screenshots

All data shown is made up.

**A payment with no invoice number.** Two invoices are found, both paid after TDS. The strip
shows where every rupee went, and the list underneath says why it waits for a person.

![A Rs 75,600 payment split across two invoices and the tax held back](screenshots/review-screen.jpg)

**Two choices give the same total**, so a person decides.

![A Rs 22,600 payment with two possible ways to apply it](screenshots/two-answers.jpg)

**On a phone**

<img src="screenshots/phone.jpg" alt="The same payment on a phone screen" width="320">

## Architecture

One application, organised by feature, with a PostgreSQL database.

```mermaid
flowchart TD
    CSV[Invoices and bank statement<br/>CSV files] --> IMP[Import<br/>strict checks, no duplicates]
    IMP --> DB[(PostgreSQL)]
    DB --> M[Matcher<br/>reads only, writes nothing]
    M -- sure --> POST[Posting<br/>one transaction]
    M -- doubtful --> UI[Review screen]
    UI -- approve or choose --> POST
    POST --> DB
```

The most important design choice: **the matcher cannot post anything.** It takes a payment and
the open invoices and returns a decision. That keeps it easy to test, and keeps the rules for
posting by itself in one place.

| Folder | Responsibility |
|---|---|
| `app/invoices`, `app/payments` | Reading the two CSV files |
| `app/matching` | Pure matching rules: no database, no web code |
| `app/review` | Runs matching, records each decision, approve, reject, choose by hand |
| `app/posting` | Writes to the ledger and reverses |
| `app/rules` | Versioned rule settings and TDS rates |
| `app/core` | Settings, database, money, sign-in, safe file reading, audit log |
| `app/web` | The review screen |
| `alembic` | Database tables and their changes |
| `tests` | One folder per feature, plus random tests of the ledger rules |

## How a payment is matched

```mermaid
flowchart TD
    P[A waiting payment] --> A{Do the invoice numbers in the note<br/>explain the amount?}
    A -- yes --> C{Does every safety<br/>check pass?}
    A -- no --> B{Does an almost-right number<br/>explain it?}
    B -- yes --> H[Wait for a person,<br/>with reasons]
    B -- no --> D[Search that customer's open invoices<br/>for a total that fits]
    D --> H
    C -- yes --> AUTO[Post by itself]
    C -- no --> H
```

A payment posts by itself only when **all** of these are true:

1. Every invoice in the answer is named exactly in the note, and every named invoice is in the answer
2. The number cannot be read another way (`INV-104-A` is not `INV-104`, and a date is not an invoice)
3. There is exactly one possible answer, and the search finished
4. The invoices belong to one customer, and the payer name does not point to another
5. The score reaches 90

The first four are fixed in the code and no setting can switch them off.

| Rule setting | Value |
|---|---|
| TDS rates | 10% professional fees, 2% technical services |
| Rounding allowance | Rs 1 per invoice, at most Rs 5 |
| Bank charge | At most Rs 50, and at most 2% of the invoice |
| Combination search | One customer, 180 days, 30 invoices, 5 per payment |

The search splits the invoices into two halves and joins them by amount, so the largest case
(about 5 million possibilities) takes under half a second.

## Tech stack

| Layer | Used |
|---|---|
| Language | Python 3.13 |
| Web API | FastAPI, Uvicorn |
| Database | PostgreSQL 18, SQLAlchemy 2.1, psycopg 3 |
| Schema changes | Alembic |
| Review screen | Plain HTML, CSS and JavaScript, with nothing to build |
| Local setup | Docker Compose |
| Testing | pytest, Hypothesis (property-based testing) |
| Code quality | Ruff, SonarQube Cloud |

## Safety and correctness

- **Money** is `Decimal` in Python and `NUMERIC` in the database, never `float`
- **The database enforces the rules too:** one live posting per payment, and an invoice can never
  be settled for more than its total
- **Two people at once:** ledger changes take turns, and records carry version numbers
- **Files** are read strictly: an unclear row refuses the whole file with its line number
- **Sign-in** by personal token; uploads are size-limited; text from files is only ever shown as
  text, under a strict content security policy

## Database

| Table | Holds |
|---|---|
| `customer`, `invoice` | Who owes what, and how much is settled |
| `import_batch`, `bank_transaction` | Each uploaded file and each payment |
| `ruleset`, `tds_rule` | Versioned settings and tax rates |
| `match_decision`, `match_suggestion`, `match_line`, `match_rejection` | What was decided, and why |
| `posting`, `ledger_entry`, `audit_log` | What was posted, by whom |

## API

| Request | Does |
|---|---|
| `POST /imports/invoices`, `POST /imports/statements` | Upload CSV files |
| `POST /matching/run` | Match all waiting payments |
| `GET /payments`, `GET /payments/{id}/decision` | The queue, and one decision with its reasons |
| `POST /suggestions/{id}/approve` or `/reject` | Decide on a suggestion |
| `POST /payments/{id}/rematch`, `/choose` | Match again, or pick the invoices |
| `POST /postings/{id}/reverse` | Undo with a reversing entry |
| `GET /invoices/open`, `GET /reports/summary` | What is still owed |

Interactive documentation is at `/docs` once the application runs.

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

## Testing and quality

```powershell
.\.venv\Scripts\python.exe -m pytest
```

164 tests, using their own database (`cashtrace_test`):

- Unit tests of each matching rule, and 25 written acceptance cases
- Random sequences of imports, matching, approvals and reversals, checking after every step that
  the ledger still agrees with the invoices
- The combination search compared with an exhaustive check on 300 random cases
- Two approvals, or two matching runs, sent at the same moment

The latest SonarQube analysis showed no open issues, with 85.6% coverage as SonarQube counts it.

## Limits

- TDS rates come from commercial guides, not the law. They are settings.
- Rupees only. No connection to a real bank. Use made-up data.
- A payment that gives only a customer name takes about half a second to search.
- Not built yet: the email reader, name aliases, the accuracy measurement and Rule Replay.
- The "closest total" hint can show a worse miss than the nearest one.
- Two identical uploads at the same instant give one of them an error.
- Sign-in is a shared secret per user, meant for your own computer, not the internet.
