"""Turns database rows into the plain values the matcher reads."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.invoices.models import Customer, Invoice
from app.matching.types import CustomerName, OpenInvoice, Snapshot
from app.rules.models import TdsRule


def load_snapshot(session: Session) -> Snapshot:
    rows = session.execute(
        select(Invoice, TdsRule.rate_percent)
        .outerjoin(TdsRule, Invoice.tds_rule_id == TdsRule.id)
        .order_by(Invoice.invoice_date, Invoice.id)
    )
    invoices = tuple(
        OpenInvoice(
            id=invoice.id,
            number=invoice.number,
            customer_id=invoice.customer_id,
            invoice_date=invoice.invoice_date,
            taxable_value=invoice.taxable_value,
            total=invoice.total,
            amount_settled=invoice.amount_settled,
            tds_rate_percent=rate,
        )
        for invoice, rate in rows
    )
    customers = tuple(
        CustomerName(customer.id, customer.name)
        for customer in session.scalars(select(Customer).order_by(Customer.id))
    )
    return Snapshot(invoices, customers)
