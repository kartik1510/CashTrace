"""The two ways one invoice can be paid: in full, or with TDS held back."""

from decimal import ROUND_HALF_UP, Decimal

from app.core.money import PAISE, ZERO
from app.matching.types import AnswerLine, OpenInvoice, PayMode


def tds_due(invoice: OpenInvoice) -> Decimal:
    """TDS the customer would hold back. Not defined once part of the invoice is paid."""
    if invoice.tds_rate_percent is None or invoice.amount_settled != 0:
        return ZERO
    tds = invoice.taxable_value * invoice.tds_rate_percent / 100
    return tds.quantize(PAISE, rounding=ROUND_HALF_UP)


def pay_options(invoice: OpenInvoice) -> list[AnswerLine]:
    owed = invoice.outstanding
    options = [AnswerLine(invoice.id, PayMode.FULL, cash=owed)]
    tds = tds_due(invoice)
    if tds:
        options.append(AnswerLine(invoice.id, PayMode.AFTER_TDS, cash=owed - tds, tds=tds))
    return options
