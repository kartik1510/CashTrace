from dataclasses import replace
from decimal import Decimal

from app.core.money import money
from app.matching.matcher import decide
from app.matching.types import Outcome, PayMode, ReasonCode
from tests.builders import SETTINGS, invoice, payment, snapshot

A = invoice(1, "INV-1042", "23600", taxable="20000", rate="10")
B = invoice(2, "INV-2001", "1180", taxable="1000", customer=2)


def run(amount, note, invoices=(A, B), settings=SETTINGS):
    return decide(payment(amount, note), snapshot(*invoices), settings)


def reasons(decision):
    return {rejection.reason for rejection in decision.rejections}


def test_missing_hyphen_and_extra_zero_are_suggested_not_posted():
    for note in ("INV1042", "inv-01042", "PAID INV 1042"):
        decision = run("23600", note)
        assert decision.outcome == Outcome.REVIEW, note
        assert [line.invoice_id for line in decision.answers[0].lines] == [1], note
        assert ReasonCode.REFERENCE_NOT_EXACT in reasons(decision), note
        assert decision.answers[0].score == 80, note


def test_one_wrong_character_is_suggested_when_the_amount_agrees():
    decision = run("21600", "INV-1043")
    assert decision.outcome == Outcome.REVIEW
    assert decision.answers[0].lines[0].mode == PayMode.AFTER_TDS


def test_a_near_number_with_a_wrong_amount_is_not_suggested():
    assert run("999", "INV-1043").answers == ()


def test_short_numbers_are_never_guessed():
    short = invoice(3, "A-12", "500")
    assert run("500", "A-13", [short]).answers == ()


def test_small_shortfall_on_one_named_invoice_is_a_bank_charge():
    decision = run("23565", "INV-1042")
    assert decision.outcome == Outcome.AUTO
    [line] = decision.answers[0].lines
    assert (line.cash, line.charge, decision.answers[0].score) == (
        Decimal("23565.00"),
        Decimal("35.00"),
        95,
    )


def test_bank_charge_after_tds():
    [line] = run("21575", "INV-1042").answers[0].lines
    assert (line.mode, line.tds, line.charge) == (
        PayMode.AFTER_TDS,
        Decimal("2000.00"),
        Decimal("25.00"),
    )


def test_shortfall_above_the_limit_is_not_a_charge():
    assert run("23549", "INV-1042").outcome == Outcome.REVIEW


def test_the_charge_limit_is_a_setting():
    wider = replace(SETTINGS, bank_charge_limit=money("500"))
    assert run("23200", "INV-1042", settings=wider).outcome == Outcome.AUTO


def test_no_charge_is_assumed_across_two_invoices():
    two = [A, invoice(4, "INV-1050", "1000")]
    assert run("24565", "INV-1042 INV-1050", two).outcome == Outcome.REVIEW


def test_a_charge_can_never_be_most_of_a_small_invoice():
    small = invoice(5, "INV-3001", "50")
    assert run("1", "INV-3001", [small]).outcome == Outcome.REVIEW


def test_a_charge_is_also_limited_to_a_share_of_the_invoice():
    bill = invoice(5, "INV-3001", "1000")
    assert run("970", "INV-3001", [bill]).outcome == Outcome.REVIEW  # 3 percent
    assert run("985", "INV-3001", [bill]).outcome == Outcome.AUTO  # 1.5 percent
