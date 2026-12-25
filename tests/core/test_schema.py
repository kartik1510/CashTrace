"""The database itself must enforce the important rules."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


def test_one_active_ruleset_is_seeded(db):
    assert db.scalar(text("SELECT count(*) FROM ruleset WHERE status = 'ACTIVE'")) == 1


def test_settled_amount_cannot_exceed_total(db):
    customer_id = db.scalar(
        text("INSERT INTO customer (name) VALUES ('Asha Traders') RETURNING id")
    )
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO invoice (customer_id, number, invoice_date, taxable_value,"
                " gst_amount, total, amount_settled)"
                " VALUES (:customer_id, 'INV-1', '2026-11-01', 100, 18, 118, 119)"
            ),
            {"customer_id": customer_id},
        )


def test_only_one_active_ruleset_allowed(db):
    with pytest.raises(IntegrityError):
        db.execute(
            text("INSERT INTO ruleset (status, settings, note) VALUES ('ACTIVE', '{}', 'second')")
        )
