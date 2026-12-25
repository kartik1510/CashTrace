from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import engine
from app.invoices.importer import import_invoices
from app.payments.importer import import_statement
from app.posting.service import AlreadyPostedError, AlreadyReversedError, post, reverse
from app.review.run_service import run_matching
from tests.support import data_file, query, signed_in


def load_and_run():
    with Session(engine) as session:
        import_invoices(session, "invoices.csv", data_file("invoices.csv"))
        import_statement(session, "statement.csv", data_file("statement.csv"))
    with Session(engine) as session:
        return run_matching(session)


def settled(number="INV-104"):
    return query("SELECT amount_settled FROM invoice WHERE number = :n", n=number)[0][0]


def live_posting():
    return query("SELECT id, suggestion_id FROM posting WHERE kind = 'POST'")[0]


def status_of(bank_ref="R2"):
    return query("SELECT status FROM bank_transaction WHERE line_key = :k", k=bank_ref)[0][0]


def test_run_posts_only_the_exact_payment():
    summary = load_and_run()
    assert (summary.auto, summary.review, summary.unmatched) == (1, 1, 1)
    assert settled() == Decimal("1180.00")
    assert query("SELECT kind, amount FROM ledger_entry") == [("CASH", Decimal("1180.00"))]
    assert status_of() == "POSTED"
    assert query("SELECT actor FROM audit_log WHERE action = 'POSTED'") == [("SYSTEM",)]


def test_posting_the_same_suggestion_again_is_refused():
    load_and_run()
    with Session(engine) as session, pytest.raises(AlreadyPostedError):
        post(session, live_posting().suggestion_id, "meera")
    assert settled() == Decimal("1180.00")


def test_database_refuses_two_live_postings():
    load_and_run()
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.execute(text(
            "INSERT INTO posting (bank_transaction_id, ruleset_id, kind, source, posted_by)"
            " SELECT bank_transaction_id, ruleset_id, 'POST', 'RULES', 'x' FROM posting"
        ))


def test_reversal_restores_invoice_and_keeps_history():
    load_and_run()
    with Session(engine) as session:
        reverse(session, live_posting().id, "meera")
    assert settled() == Decimal("0.00")
    assert query("SELECT count(*) FROM posting")[0][0] == 2
    assert query("SELECT sum(amount) FROM ledger_entry")[0][0] == Decimal("0.00")
    assert status_of() == "REVIEW"


def test_reversing_twice_is_refused():
    load_and_run()
    posting_id = live_posting().id
    with Session(engine) as session:
        reverse(session, posting_id, "meera")
    with Session(engine) as session, pytest.raises(AlreadyReversedError):
        reverse(session, posting_id, "meera")


def test_reversed_payment_is_not_posted_again():
    load_and_run()
    with Session(engine) as session:
        reverse(session, live_posting().id, "meera")
    with Session(engine) as session:
        run_matching(session)
    assert settled() == Decimal("0.00")


def test_endpoints_run_matching_and_reverse_as_the_signed_in_user():
    client = signed_in("ravi")
    client.post("/imports/invoices", files={"file": ("i.csv", data_file("invoices.csv"))})
    client.post("/imports/statements", files={"file": ("s.csv", data_file("statement.csv"))})
    assert client.post("/matching/run").json() == {"auto": 1, "review": 1, "unmatched": 1}
    posting_id = live_posting().id
    assert client.post(f"/postings/{posting_id}/reverse").status_code == 200
    assert client.post(f"/postings/{posting_id}/reverse").status_code == 409
    assert client.post("/postings/999/reverse").status_code == 404
    assert query("SELECT actor FROM audit_log WHERE action = 'REVERSED'") == [("ravi",)]
