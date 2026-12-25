"""One test for each problem found by the final review of the branch."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest

from app.matching.matcher import decide
from app.matching.types import Outcome
from tests.builders import SETTINGS, invoice, payment, snapshot
from tests.support import clean_database, data_file, query, signed_in

INVOICE_HEADER = "customer,invoice_number,invoice_date,taxable_value,gst_amount,total,tds_code\n"
STATEMENT_HEADER = "account_no,value_date,bank_ref,narration,credit,balance\n"


def upload(client, path, header, *rows):
    content = (header + "".join(f"{row}\n" for row in rows)).encode()
    return client.post(path, files={"file": ("file.csv", content)})


def invoices(client, *rows):
    return upload(client, "/imports/invoices", INVOICE_HEADER, *rows)


def statement(client, *rows):
    return upload(client, "/imports/statements", STATEMENT_HEADER, *rows)


def payment_id(bank_ref):
    return query("SELECT id FROM bank_transaction WHERE line_key = :k", k=bank_ref)[0].id


def sample(client):
    client.post("/imports/invoices", files={"file": ("i.csv", data_file("invoices.csv"))})
    client.post("/imports/statements", files={"file": ("s.csv", data_file("statement.csv"))})
    client.post("/matching/run")


# Critical 1: the program must not post on a number that only looks like the invoice.
@pytest.mark.parametrize(
    ("number", "note"),
    [
        ("12", "NEFT 12-DEC-26 ASHA TRADERS"),
        ("INV-104", "PAID INV-104-A"),
        ("INV-104", "PAID INV-104/2"),
        ("INV-104", "A-INV-104"),
        ("INV-104", "PAID INV-104-2026"),
        ("INV-104", "PAID INV-104/0002"),
        ("INV-104", "PAID INV-104--A"),
        ("INV-104", "PAID INV-104.2"),
        ("INV-104", "INV-104 THEN INV-104-B"),
    ],
)
def test_an_unclear_number_never_posts_by_itself(number, note):
    # Customer 1 is Asha Traders, so the name in the first note does not itself block posting.
    only = invoice(1, number, "1180")
    decision = decide(payment("1180", note), snapshot(only), SETTINGS)
    assert decision.outcome == Outcome.REVIEW


def test_a_hyphenated_bank_note_still_posts():
    only = invoice(1, "INV-104", "1180", customer=2)
    note = "NEFT-HDFC0000123-INV-104-REF998877"
    assert decide(payment("1180", note), snapshot(only), SETTINGS).outcome == Outcome.AUTO


# Important 1: nothing may be left with no way forward.
def test_a_reversed_payment_can_be_matched_again_without_posting():
    client = signed_in()
    sample(client)
    posting = query("SELECT id FROM posting WHERE kind = 'POST' ORDER BY id DESC LIMIT 1")[0].id
    paid = query("SELECT bank_transaction_id AS id FROM posting WHERE id = :p", p=posting)[0].id
    client.post(f"/postings/{posting}/reverse")
    assert client.post(f"/payments/{paid}/rematch").status_code == 200
    view = client.get(f"/payments/{paid}/decision").json()
    assert view["payment"]["status"] == "REVIEW"
    assert [s["status"] for s in view["suggestions"]] == ["PENDING"]


def test_matching_again_finds_an_invoice_that_arrived_later():
    client = signed_in()
    invoices(client, "Asha,INV-1,2026-11-01,100.00,18.00,118.00,")
    statement(client, "001,2026-12-01,L1,INV-1 INV-2,236.00,0.00")
    client.post("/matching/run")
    invoices(client, "Asha,INV-2,2026-11-02,100.00,18.00,118.00,")
    client.post(f"/payments/{payment_id('L1')}/rematch")
    view = client.get(f"/payments/{payment_id('L1')}/decision").json()
    assert len(view["suggestions"]) == 1
    assert view["payment"]["status"] == "REVIEW"


def choose(client, bank_ref, *lines):
    body = {"lines": [{"invoice_number": n, "after_tds": tds} for n, tds in lines]}
    return client.post(f"/payments/{payment_id(bank_ref)}/choose", json=body)


def test_a_person_can_record_a_part_payment():
    client = signed_in("ravi")
    invoices(client, "Bharat,INV-104,2026-11-10,1000.00,180.00,1180.00,")
    statement(client, "001,2026-12-01,P1,PART PAYMENT,500.00,0.00")
    client.post("/matching/run")
    assert choose(client, "P1", ("INV-104", False)).status_code == 200
    assert query("SELECT amount_settled FROM invoice")[0][0] == Decimal("500.00")
    assert query("SELECT source, posted_by FROM posting") == [("MANUAL", "ravi")]


def test_a_person_can_choose_invoices_paid_after_tds():
    client = signed_in()
    sample(client)
    client.post(
        "/imports/statements",
        files={
            "file": (
                "x.csv",
                (STATEMENT_HEADER + "001,2026-12-09,M1,NO DETAILS,75600.00,0.00\n").encode(),
            )
        },
    )
    client.post("/matching/run")
    posted = query("SELECT bank_transaction_id AS id FROM posting")
    for row in posted:  # free the two invoices the sample statement already paid
        live = query("SELECT id FROM posting WHERE bank_transaction_id = :b", b=row.id)[0].id
        client.post(f"/postings/{live}/reverse")
    assert choose(client, "M1", ("INV-1041", True), ("INV-1042", True)).status_code == 200
    assert query("SELECT count(*) FROM invoice WHERE amount_settled = total")[0][0] == 2


@pytest.mark.parametrize(
    ("lines", "status"),
    [
        ([("NOPE-1", False)], 404),
        ([("INV-104", True)], 400),  # no TDS rate on this invoice
        ([("INV-104", False), ("INV-104", False)], 400),
        ([], 422),
    ],
)
def test_choosing_refuses_what_makes_no_sense(lines, status):
    client = signed_in()
    invoices(client, "Bharat,INV-104,2026-11-10,1000.00,180.00,1180.00,")
    statement(client, "001,2026-12-01,P1,X,500.00,0.00")
    assert choose(client, "P1", *lines).status_code == status
    assert query("SELECT count(*) FROM posting")[0][0] == 0


def test_open_invoices_can_be_listed_for_choosing():
    client = signed_in()
    invoices(client, "Asha,INV-1,2026-11-01,100.00,18.00,118.00,PROF_10")
    [row] = client.get("/invoices/open").json()
    assert (row["number"], row["owed"], row["tds"]) == ("INV-1", "118.00", "10.00")


# Important 2: two people pressing Match must not break anything.
def test_two_matching_runs_at_once_both_succeed():
    for _ in range(10):
        clean_database()
        client = signed_in()
        invoices(client, "Asha,INV-1,2026-11-01,100.00,18.00,118.00,")
        statement(
            client,
            "001,2026-12-01,R1,INV-1,118.00,0.00",
            "001,2026-12-02,R2,INV-1,118.00,0.00",
        )
        barrier = Barrier(2)

        def run(user, barrier=barrier):
            runner = signed_in(user)
            barrier.wait()
            return runner.post("/matching/run").status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert list(pool.map(run, ["meera", "ravi"])) == [200, 200]
        assert query("SELECT count(*) FROM posting")[0][0] == 1


# Important 3: a payment without a bank reference is neither doubled nor lost.
def test_the_same_balance_written_differently_is_the_same_line():
    client = signed_in()
    statement(client, "001,2026-12-01,,CASH,500.00,1500.00")
    assert statement(client, "001,2026-12-01,,CASH,500,1500").json()["added"] == 0


def test_a_line_with_neither_reference_nor_balance_is_refused():
    response = statement(signed_in(), "001,2026-12-01,,CASH DEPOSIT,500,")
    assert (response.status_code, response.json()["line"]) == (400, 2)


# Important 4: one bad row must not block the rest.
def test_a_date_far_outside_real_life_is_refused():
    response = statement(signed_in(), "001,0001-01-01,D1,X,500.00,0.00")
    assert response.status_code == 400


def test_one_payment_that_fails_does_not_stop_the_run(monkeypatch):
    client = signed_in()
    invoices(client, "Asha,INV-1,2026-11-01,100.00,18.00,118.00,")
    statement(client, "001,2026-12-01,B1,BOOM,1.00,0.00", "001,2026-12-02,B2,INV-1,118.00,0.00")
    real = decide

    def fragile(paid, *args, **kwargs):
        if paid.narration == "BOOM":
            raise ValueError("unexpected")
        return real(paid, *args, **kwargs)

    monkeypatch.setattr("app.review.run_service.decide", fragile)
    assert client.post("/matching/run").json() == {"auto": 1, "review": 1, "unmatched": 0}
    view = client.get(f"/payments/{payment_id('B1')}/decision").json()
    assert any("could not be checked" in reason for reason in view["reasons"])


# Important 5: anything unclear is refused.
@pytest.mark.parametrize(
    "rows",
    [
        ['001,2026-12-01,Q1,"ACME,100,0', '001,2026-12-02,Q2,"BETA,200,0'],
        ["001,2026-12-01,Q1,BAD\x00NOTE,100,0"],
        ['001,2026-12-01,Q1,"TWO', 'LINES",100,0'],
    ],
)
def test_broken_files_are_refused_not_guessed(rows):
    assert statement(signed_in(), *rows).status_code == 400
    assert query("SELECT count(*) FROM bank_transaction")[0][0] == 0


# Important 6 and 7.
def test_case_and_punctuation_do_not_make_a_second_customer():
    client = signed_in()
    invoices(
        client,
        "Asha Traders,INV-1,2026-11-01,100.00,18.00,118.00,",
        "ASHA  TRADERS.,INV-2,2026-11-01,100.00,18.00,118.00,",
    )
    assert query("SELECT count(*) FROM customer")[0][0] == 1


def test_a_different_legal_form_is_neither_merged_nor_silently_added():
    client = signed_in()
    invoices(client, "Asha Traders LLP,INV-1,2026-11-01,100.00,18.00,118.00,")
    response = invoices(client, "Asha Traders Pvt Ltd,INV-2,2026-11-01,100.00,18.00,118.00,")
    assert (response.status_code, response.json()["line"]) == (400, 2)
    assert "Asha Traders LLP" in response.json()["message"]
    assert query("SELECT count(*) FROM customer")[0][0] == 1


def test_names_in_another_script_are_never_merged():
    response = invoices(
        signed_in(),
        "Asha \u0906\u0936\u093e,INV-1,2026-11-01,100.00,18.00,118.00,",
        "Asha,INV-2,2026-11-01,100.00,18.00,118.00,",
    )
    assert response.status_code == 400
    assert query("SELECT count(*) FROM customer")[0][0] == 0


def test_rows_with_zero_credit_are_skipped():
    response = statement(signed_in(), "001,2026-12-01,Z1,DEBIT ROW,0.00,500.00")
    assert response.json() == {"batch_id": 1, "added": 0, "skipped": 1}


# Important 8.
def test_payments_come_in_pages_with_the_total():
    client = signed_in()
    statement(client, *(f"001,2026-12-01,N{n},X,1.00,0.00" for n in range(5)))
    page = client.get("/payments?limit=2&offset=4")
    assert (page.headers["x-total-count"], len(page.json())) == ("5", 1)


def test_a_run_reads_the_invoices_once(monkeypatch):
    from app.review import run_service

    client = signed_in()
    invoices(client, *(f"Asha,INV-{n},2026-11-01,100.00,18.00,118.00," for n in range(4)))
    statement(client, *(f"001,2026-12-01,S{n},INV-{n},118.00,0.00" for n in range(4)))
    calls = []
    real = run_service.load_snapshot
    monkeypatch.setattr(run_service, "load_snapshot", lambda s: calls.append(1) or real(s))
    assert client.post("/matching/run").json()["auto"] == 4
    assert len(calls) == 1


@pytest.mark.parametrize(
    "note", ["PAID INV-104.", "PAID INV-104. THANKS", "UPI/INV-104", "ASHA-INV-104"]
)
def test_ordinary_punctuation_around_a_number_still_posts(note):
    only = invoice(1, "INV-104", "1180")
    assert decide(payment("1180", note), snapshot(only), SETTINGS).outcome == Outcome.AUTO


def test_two_numbers_joined_by_a_slash_still_post():
    both = (invoice(1, "INV-104", "1180"), invoice(2, "INV-105", "1180"))
    decision = decide(payment("2360", "INV-104/INV-105"), snapshot(*both), SETTINGS)
    assert decision.outcome == Outcome.AUTO


def test_a_run_notices_a_customer_added_while_it_is_running(monkeypatch):
    from app.review import run_service

    client = signed_in()
    invoices(
        client,
        "Asha,INV-1001,2026-11-01,100.00,18.00,118.00,",
        "Asha,INV-1002,2026-11-01,100.00,18.00,118.00,",
    )
    statement(
        client,
        "001,2026-12-01,W1,ASHA TRADERS INV-1001,118.00,0.00",
        "001,2026-12-02,W2,ASHA TRADERS INV-1002,118.00,0.00",
    )
    real = run_service._match_in_transaction
    done = []

    def add_a_closer_name_after_the_first(session, payment, held):
        result = real(session, payment, held)
        if not done:
            done.append(1)
            invoices(signed_in("ravi"), "Asha Traders,INV-2000,2026-11-01,100.00,18.00,118.00,")
        return result

    monkeypatch.setattr(run_service, "_match_in_transaction", add_a_closer_name_after_the_first)
    assert client.post("/matching/run").json() == {"auto": 1, "review": 1, "unmatched": 0}


# Only the bank's words and the owner's own name may sit next to a number.
@pytest.mark.parametrize(
    "note",
    [
        "PAID INV-104-A",  # "A" is a word of another customer, A & B Traders
        "PAID INV-104-2",  # "2" is a word of another customer, Studio 2
        "PAID INV-104-CR",  # a credit note, not the invoice
        "PAID INV-104-CR-2",
        "PAID INV-104-NEFT-2",  # the whole joined run counts, not only the next piece
        "PAID INV-104-ASHA",  # the owner's name is a prefix in bank notes, never a suffix
    ],
)
def test_nothing_else_may_be_joined_to_a_number(note):
    from app.matching.types import CustomerName, Snapshot

    customers = (
        CustomerName(1, "Asha Traders"),
        CustomerName(3, "A & B Traders"),
        CustomerName(4, "Studio 2"),
    )
    held = Snapshot((invoice(1, "INV-104", "1180"),), customers)
    assert decide(payment("1180", note), held, SETTINGS).outcome == Outcome.REVIEW


def test_the_first_read_of_a_run_is_locked_and_marks_come_first(monkeypatch):
    from app.review import run_service

    order = []
    for name in ("ledger_lock", "_latest", "load_snapshot"):
        real = getattr(run_service, name)
        monkeypatch.setattr(run_service, name, lambda s, n=name, f=real: order.append(n) or f(s))
    client = signed_in()
    invoices(client, "Asha,INV-1001,2026-11-01,100.00,18.00,118.00,")
    statement(client, "001,2026-12-01,O1,X,1.00,0.00")
    order.clear()
    client.post("/matching/run")
    assert order[:3] == ["ledger_lock", "_latest", "load_snapshot"]
