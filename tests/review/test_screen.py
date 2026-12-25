"""The review page, and what happens when two people act at the same moment."""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from fastapi.testclient import TestClient

from app.main import app
from tests.review.test_api import TWINS, TWO_PAYMENTS
from tests.support import clean_database, query, signed_in

WEB = Path(__file__).resolve().parents[2] / "app" / "web"


def test_the_page_is_served_with_strict_security_headers():
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "CashTrace" in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_style_and_script_are_served():
    client = TestClient(app)
    assert client.get("/static/app.css").status_code == 200
    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "default-src 'self'" in script.headers["content-security-policy"]


def test_the_api_documentation_page_is_not_broken_by_the_page_rules():
    assert "content-security-policy" not in TestClient(app).get("/docs").headers


def test_text_from_files_can_never_become_markup():
    # Bank notes are written by outsiders. The page may only ever set them as text.
    script = (WEB / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(", script)
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\ssrc=)|\son[a-z]+=|\sstyle=", html)


def _approve_together(first_id, second_id):
    barrier = Barrier(2)

    def approve(user, suggestion_id):
        client = signed_in(user)
        barrier.wait()
        return client.post(f"/suggestions/{suggestion_id}/approve").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(approve, "meera", first_id)
        second = pool.submit(approve, "ravi", second_id)
        return sorted([first.result(), second.result()])


def _two_waiting_payments():
    clean_database()
    client = signed_in()
    client.post("/imports/invoices", files={"file": ("i.csv", TWINS)})
    client.post("/imports/statements", files={"file": ("s.csv", TWO_PAYMENTS)})
    client.post("/matching/run")
    return [
        row.id
        for row in query(
            "SELECT s.id FROM match_suggestion s JOIN match_decision d ON d.id = s.decision_id"
            " JOIN bank_transaction b ON b.id = d.bank_transaction_id"
            " WHERE s.rank = 1 ORDER BY b.line_key"
        )
    ]


def test_two_people_approving_the_same_suggestion_at_once():
    for _ in range(10):
        first, _second = _two_waiting_payments()
        assert _approve_together(first, first) == [200, 409]
        assert query("SELECT count(*) FROM posting")[0][0] == 1


def test_two_payments_racing_for_the_same_invoices():
    for _ in range(10):
        first, second = _two_waiting_payments()
        assert _approve_together(first, second) == [200, 409]
        assert query("SELECT count(*) FROM invoice WHERE amount_settled > total")[0][0] == 0
        assert query("SELECT count(*) FROM posting")[0][0] == 1
