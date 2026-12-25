from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.csv_import import CsvImportError
from app.core.money import money
from app.invoices.importer import import_invoices
from app.main import app
from tests.support import data_file

HEADER = "customer,invoice_number,invoice_date,taxable_value,gst_amount,total,tds_code\n"


def count(db, table):
    return db.scalar(text(f"SELECT count(*) FROM {table}"))


def test_money_rejects_float():
    with pytest.raises(TypeError):
        money(0.1)
    assert money("5") == Decimal("5.00")


def test_imports_invoices_and_creates_customers(db):
    result = import_invoices(db, "invoices.csv", data_file("invoices.csv"))
    assert (result.added, result.skipped) == (3, 0)
    assert count(db, "customer") == 2


def test_same_file_twice_adds_nothing(db):
    import_invoices(db, "invoices.csv", data_file("invoices.csv"))
    assert import_invoices(db, "again.csv", data_file("invoices.csv")).added == 0
    assert count(db, "invoice") == 3


def test_byte_order_mark_is_ignored(db):
    content = "\ufeff".encode() + data_file("invoices.csv")
    assert import_invoices(db, "excel.csv", content).added == 3


def test_indian_comma_amount_is_rejected_with_line(db):
    content = (HEADER + 'Asha,INV-9,2026-11-02,"1,20,000.00",0.00,120000.00,\n').encode()
    with pytest.raises(CsvImportError) as error:
        import_invoices(db, "bad.csv", content)
    assert error.value.line == 2
    assert count(db, "invoice") == 0


def test_total_must_equal_value_plus_gst(db):
    content = (
        HEADER
        + "Asha,INV-8,2026-11-02,100.00,18.00,118.00,\n"
        + "Asha,INV-9,2026-11-02,100.00,18.00,119.00,\n"
    ).encode()
    with pytest.raises(CsvImportError) as error:
        import_invoices(db, "bad.csv", content)
    assert error.value.line == 3
    assert count(db, "invoice") == 0


def test_upload_answers_400_with_the_line_of_the_bad_row():
    response = TestClient(app).post(
        "/imports/invoices", files={"file": ("bad.csv", HEADER + "Asha,INV-9,02-11-2026,1,0,1,\n")}
    )
    assert response.status_code == 400
    assert response.json()["line"] == 2
