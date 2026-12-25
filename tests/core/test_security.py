"""Who may change things, and how much they may send."""

from fastapi.testclient import TestClient

from app.core.upload import MAX_BODY_BYTES
from app.main import app
from tests.support import data_file, query, signed_in

INVOICES = {"file": ("invoices.csv", data_file("invoices.csv"))}


def test_upload_needs_a_signed_in_user():
    assert TestClient(app).post("/imports/invoices", files=INVOICES).status_code == 401
    wrong = TestClient(app, headers={"Authorization": "Bearer guess"})
    assert wrong.post("/imports/invoices", files=INVOICES).status_code == 401
    assert query("SELECT count(*) FROM invoice")[0][0] == 0


def test_health_stays_open():
    assert TestClient(app).get("/health").status_code == 200


def test_the_uploader_is_recorded():
    assert signed_in("ravi").post("/imports/invoices", files=INVOICES).status_code == 200
    assert query("SELECT actor, action FROM audit_log") == [("ravi", "IMPORTED")]


def test_an_oversized_body_is_refused():
    big = {"file": ("big.csv", b"x" * (MAX_BODY_BYTES + 1))}
    assert signed_in().post("/imports/invoices", files=big).status_code == 413


def test_an_oversized_body_without_a_declared_length_is_refused():
    def chunks():
        yield b'--B\r\nContent-Disposition: form-data; name="file"; filename="a.csv"\r\n\r\n'
        for _ in range(MAX_BODY_BYTES // 65536 + 2):
            yield b"x" * 65536

    response = signed_in().post(
        "/imports/invoices",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=B"},
    )
    assert response.status_code == 413
