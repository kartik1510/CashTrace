from decimal import Decimal

from app.matching.matcher import decide
from app.matching.types import Outcome, PayMode, ReasonCode
from tests.builders import SETTINGS, invoice, payment, snapshot

A = invoice(1, "INV-1041", "59000", taxable="50000", rate="10")
B = invoice(2, "INV-1042", "23600", taxable="20000", rate="10")
BOTH = "NEFT ASHA TRADERS INV-1041 INV-1042"


def run(amount, narration=BOTH, invoices=(A, B)):
    return decide(payment(amount, narration), snapshot(*invoices), SETTINGS)


def reasons(decision):
    return {rejection.reason for rejection in decision.rejections}


def rounding_total(decision):
    return sum(line.rounding for line in decision.answers[0].lines)


def test_after_tds_payment_of_two_invoices_is_auto():
    decision = run("75600")
    assert (decision.outcome, decision.answers[0].score) == (Outcome.AUTO, 95)
    assert [(line.mode, line.cash, line.tds) for line in decision.answers[0].lines] == [
        (PayMode.AFTER_TDS, Decimal("54000.00"), Decimal("5000.00")),
        (PayMode.AFTER_TDS, Decimal("21600.00"), Decimal("2000.00")),
    ]


def test_full_payment_scores_one_hundred():
    decision = run("82600")
    assert (decision.outcome, decision.answers[0].score) == (Outcome.AUTO, 100)


def test_equal_invoices_give_two_answers():
    twins = [invoice(n, f"INV-{n}", "11800", taxable="10000", rate="10") for n in (7, 8)]
    decision = run("22600", "INV-7 INV-8", twins)
    assert (decision.outcome, len(decision.answers)) == (Outcome.REVIEW, 2)
    assert ReasonCode.MORE_THAN_ONE_ANSWER in reasons(decision)


def test_one_rupee_per_invoice_short_is_rounding():
    decision = run("75598")
    assert decision.outcome == Outcome.AUTO
    assert rounding_total(decision) == Decimal("2.00")
    assert sum(line.cash for line in decision.answers[0].lines) == Decimal("75598.00")


def test_more_than_tolerance_is_review():
    decision = run("75590")
    assert decision.outcome == Outcome.REVIEW
    [gap] = [r.gap for r in decision.rejections if r.reason == ReasonCode.AMOUNT_GAP]
    assert gap == Decimal("10.00")


def test_partly_paid_invoice_offers_only_the_remainder():
    part = invoice(1, "INV-1041", "59000", taxable="50000", rate="10", settled="9000")
    short = run("45000", "INV-1041", [part])
    assert short.outcome == Outcome.REVIEW
    [gap] = [r.gap for r in short.rejections if r.reason == ReasonCode.AMOUNT_GAP]
    assert gap == Decimal("5000.00")
    assert run("50000", "INV-1041", [part]).outcome == Outcome.AUTO


def test_another_customers_name_blocks_auto():
    decision = run("75600", "NEFT BHARAT STORES INV-1041 INV-1042")
    assert decision.outcome == Outcome.REVIEW
    assert ReasonCode.NAME_CONFLICT in reasons(decision)


def test_settled_named_invoice_blocks_auto():
    paid = invoice(2, "INV-1042", "23600", taxable="20000", rate="10", settled="23600")
    decision = run("54000", BOTH, [A, paid])
    assert decision.outcome == Outcome.REVIEW
    assert ReasonCode.ALREADY_SETTLED in reasons(decision)


def test_invoice_dated_after_payment_blocks_auto():
    from datetime import date

    later = invoice(2, "INV-1042", "23600", taxable="20000", rate="10", on=date(2026, 12, 5))
    decision = run("75600", BOTH, [A, later])
    assert decision.outcome == Outcome.REVIEW
    assert ReasonCode.DATED_AFTER_PAYMENT in reasons(decision)


def test_number_named_twice_counts_once():
    decision = run("54000", "INV-1041 INV-1041")
    assert decision.outcome == Outcome.AUTO
    assert len(decision.answers[0].lines) == 1


def test_sixteen_named_invoices_go_to_a_person():
    many = [invoice(n, f"N-{n}", "100") for n in range(100, 116)]
    decision = run("1600", " ".join(i.number for i in many), many)
    assert decision.outcome == Outcome.REVIEW
    assert ReasonCode.TOO_MANY_NAMED in reasons(decision)


def test_legal_suffixes_and_punctuation_do_not_hide_a_name():
    from app.matching.payer_name import points_elsewhere
    from app.matching.types import CustomerName

    customers = (CustomerName(1, "Asha Traders Pvt. Ltd."), CustomerName(2, "Bharat Stores"))
    assert not points_elsewhere("NEFT/ASHA TRADERS/REF", 1, customers)
    assert points_elsewhere("NEFT/ASHA TRADERS/REF", 2, customers)
    assert not points_elsewhere("UPI 98765", 2, customers)


def test_a_shorter_name_inside_a_longer_one_does_not_count():
    from app.matching.payer_name import points_elsewhere
    from app.matching.types import CustomerName

    customers = (CustomerName(1, "Asha"), CustomerName(2, "Asha Traders"))
    assert points_elsewhere("NEFT ASHA TRADERS", 1, customers)
    assert not points_elsewhere("NEFT ASHA TRADERS", 2, customers)


def test_naming_a_second_customer_as_well_is_a_conflict():
    decision = run("75600", "ASHA TRADERS FOR BHARAT STORES INV-1041 INV-1042")
    assert decision.outcome == Outcome.REVIEW
    assert ReasonCode.NAME_CONFLICT in reasons(decision)


def test_two_customers_with_the_same_name_go_to_a_person():
    from app.matching.payer_name import points_elsewhere
    from app.matching.types import CustomerName

    customers = (CustomerName(1, "Asha Traders"), CustomerName(2, "Asha Traders Pvt Ltd"))
    assert points_elsewhere("NEFT ASHA TRADERS", 1, customers)
