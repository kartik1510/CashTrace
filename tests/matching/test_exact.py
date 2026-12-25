from decimal import Decimal

from app.matching.matcher import DEFAULT_RULES, decide
from app.matching.types import Outcome, PayMode, ReasonCode
from tests.builders import SETTINGS, invoice, payment, snapshot

INV_104 = invoice(1, "INV-104", "1180", customer=2)
INV_1041 = invoice(2, "INV-1041", "59000")


def run(amount, narration, *invoices):
    return decide(payment(amount, narration), snapshot(*invoices), SETTINGS, DEFAULT_RULES)


def numbers_used(decision):
    return [line.invoice_id for line in decision.answers[0].lines]


def test_number_with_full_amount_is_auto():
    decision = run("1180", "NEFT BHARAT STORES INV-104", INV_104)
    assert decision.outcome == Outcome.AUTO
    [line] = decision.answers[0].lines
    assert (line.mode, line.cash) == (PayMode.FULL, Decimal("1180.00"))


def test_number_inside_a_longer_number_does_not_match():
    assert numbers_used(run("59000", "NEFT ASHA INV-1041", INV_104, INV_1041)) == [2]


def test_longer_number_wins_over_the_shorter_one_inside_it():
    longer = invoice(3, "INV-104-A", "500", customer=2)
    assert numbers_used(run("500", "PAID INV-104-A", INV_104, longer)) == [3]


def test_hyphens_may_separate_words_in_a_bank_note():
    assert numbers_used(run("59000", "NEFT-ASHA-INV-1041-DEC", INV_1041)) == [2]


def test_match_ignores_letter_case():
    assert run("1180", "neft bharat stores inv-104", INV_104).outcome == Outcome.AUTO


def test_wrong_amount_is_review_with_gap():
    decision = run("1000", "BHARAT STORES INV-104", INV_104)
    assert decision.outcome == Outcome.REVIEW
    [rejection] = [r for r in decision.rejections if r.reason == ReasonCode.AMOUNT_GAP]
    assert rejection.gap == Decimal("180.00")


def test_no_number_is_unmatched():
    decision = run("500", "UPI UNKNOWN", INV_104)
    assert decision.outcome == Outcome.UNMATCHED
    assert [r.reason for r in decision.rejections] == [
        ReasonCode.NO_INVOICE_NUMBER,
        ReasonCode.NAME_NOT_RECOGNISED,
    ]
