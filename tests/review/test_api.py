import pytest

from tests.support import data_file, query, signed_in

INVOICE_HEADER = "customer,invoice_number,invoice_date,taxable_value,gst_amount,total,tds_code\n"
STATEMENT_HEADER = "account_no,value_date,bank_ref,narration,credit,balance\n"
TWINS = (
    INVOICE_HEADER
    + "Asha Traders,INV-7,2026-11-01,10000.00,1800.00,11800.00,PROF_10\n"
    + "Asha Traders,INV-8,2026-11-01,10000.00,1800.00,11800.00,PROF_10\n"
).encode()
TWO_PAYMENTS = (
    STATEMENT_HEADER
    + "001,2026-12-01,T1,ASHA TRADERS INV-7 INV-8,22600.00,0.00\n"
    + "001,2026-12-02,T2,ASHA TRADERS INV-7 INV-8,22600.00,0.00\n"
    + "001,2026-12-03,T3,UPI UNKNOWN,500.00,0.00\n"
).encode()


@pytest.fixture
def client():
    client = signed_in()
    client.post("/imports/invoices", files={"file": ("i.csv", TWINS)})
    client.post("/imports/statements", files={"file": ("s.csv", TWO_PAYMENTS)})
    client.post("/matching/run")
    return client


def payment_id(bank_ref):
    return query("SELECT id FROM bank_transaction WHERE line_key = :k", k=bank_ref)[0].id


def decision(client, bank_ref):
    return client.get(f"/payments/{payment_id(bank_ref)}/decision").json()


def test_decision_shows_suggestions_and_reasons_in_words(client):
    view = decision(client, "T1")
    assert view["outcome"] == "REVIEW"
    assert len(view["suggestions"]) == 2
    numbers = sorted(line["invoice_number"] for line in view["suggestions"][0]["lines"])
    assert numbers == ["INV-7", "INV-8"]
    assert any("another combination" in reason.lower() for reason in view["reasons"])


def test_approving_posts_and_marks_suggestion_approved(client):
    suggestion = decision(client, "T1")["suggestions"][0]
    assert client.post(f"/suggestions/{suggestion['id']}/approve").status_code == 200
    after = decision(client, "T1")
    assert after["payment"]["status"] == "POSTED"
    assert after["posting_id"] is not None
    assert [s["status"] for s in after["suggestions"]] == ["APPROVED", "STALE"]
    assert query("SELECT actor FROM audit_log WHERE action = 'POSTED'") == [("meera",)]


def test_approving_twice_returns_409(client):
    suggestion_id = decision(client, "T1")["suggestions"][0]["id"]
    client.post(f"/suggestions/{suggestion_id}/approve")
    assert client.post(f"/suggestions/{suggestion_id}/approve").status_code == 409


def test_rejected_suggestion_cannot_be_approved(client):
    suggestion_id = decision(client, "T1")["suggestions"][0]["id"]
    assert client.post(f"/suggestions/{suggestion_id}/reject").status_code == 200
    assert client.post(f"/suggestions/{suggestion_id}/approve").status_code == 409
    assert client.post(f"/suggestions/{suggestion_id}/reject").status_code == 409


def test_changed_invoices_make_suggestion_stale(client):
    first = decision(client, "T1")["suggestions"][0]["id"]
    second = decision(client, "T2")["suggestions"][0]["id"]
    client.post(f"/suggestions/{first}/approve")
    assert client.post(f"/suggestions/{second}/approve").status_code == 409
    assert decision(client, "T2")["suggestions"][0]["status"] == "STALE"


def test_every_unposted_payment_has_a_reason(client):
    for ref in ("T1", "T2", "T3"):
        assert decision(client, ref)["reasons"], ref


def test_payments_can_be_listed_by_status(client):
    refs = [row["bank_ref"] for row in client.get("/payments?status=REVIEW").json()]
    assert refs == ["T1", "T2"]
    assert len(client.get("/payments").json()) == 3


def test_summary_counts_money_and_payments(client):
    summary = client.get("/reports/summary").json()
    assert summary["payments"] == {"POSTED": 0, "REVIEW": 2, "UNMATCHED": 1}
    assert summary["outstanding"] == "23600.00"
    assert summary["received"] == "45700.00"


def test_unknown_ids_are_404(client):
    assert client.get(f"/payments/{payment_id('T1')}/decision").status_code == 200
    assert client.get("/payments/999/decision").status_code == 404
    assert client.post("/suggestions/999/approve").status_code == 404
    assert client.post("/suggestions/999/reject").status_code == 404


def test_me_names_the_signed_in_user(client):
    assert client.get("/me").json() == {"user": "meera"}
