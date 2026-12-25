"""Small makers for matcher inputs, so each test shows only what matters."""

from datetime import date
from decimal import Decimal

from app.core.money import money
from app.matching.types import CustomerName, OpenInvoice, Payment, RuleSettings, Snapshot

SETTINGS = RuleSettings.from_dict(
    {
        "exact_reference_points": 60,
        "near_reference_points": 40,
        "customer_points": 30,
        "exact_amount_points": 40,
        "deduction_points": 35,
        "auto_post_threshold": 90,
        "tolerance_per_invoice": "1.00",
        "tolerance_max": "5.00",
        "bank_charge_limit": "50.00",
        "max_named_invoices": 15,
        "max_candidates": 30,
        "max_per_answer": 5,
        "window_days": 180,
        "step_budget": 6000000,
    }
)
CUSTOMERS = (CustomerName(1, "Asha Traders"), CustomerName(2, "Bharat Stores"))


def invoice(
    id, number, total, *, taxable=None, customer=1, settled="0", rate=None, on=date(2026, 11, 1)
):
    return OpenInvoice(
        id=id,
        number=number,
        customer_id=customer,
        invoice_date=on,
        taxable_value=money(taxable or total),
        total=money(total),
        amount_settled=money(settled),
        tds_rate_percent=Decimal(rate) if rate else None,
    )


def payment(amount, narration, on=date(2026, 12, 1)):
    return Payment(id=1, value_date=on, amount=money(amount), narration=narration)


def snapshot(*invoices):
    return Snapshot(invoices=tuple(invoices), customers=CUSTOMERS)
