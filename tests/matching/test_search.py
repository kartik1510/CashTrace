import random
from dataclasses import replace
from datetime import date
from itertools import combinations, product

from app.core.money import money
from app.matching.combination_rule import CombinationRule
from app.matching.matcher import decide
from app.matching.pay_options import pay_options
from app.matching.types import Outcome, PayMode, ReasonCode
from tests.builders import SETTINGS, invoice, payment, snapshot

A = invoice(1, "INV-1041", "59000", taxable="50000", rate="10")
B = invoice(2, "INV-1042", "23600", taxable="20000", rate="10")


def run(amount, note="NEFT ASHA TRADERS", invoices=(A, B), settings=SETTINGS):
    return decide(payment(amount, note), snapshot(*invoices), settings)


def reasons(decision):
    return {rejection.reason for rejection in decision.rejections}


def test_worked_example_without_numbers_waits_for_a_person():
    decision = run("75600")
    assert (decision.outcome, len(decision.answers), decision.answers[0].score) == (
        Outcome.REVIEW,
        1,
        65,
    )
    assert {line.mode for line in decision.answers[0].lines} == {PayMode.AFTER_TDS}
    assert ReasonCode.NOT_NAMED in reasons(decision)


def test_monthly_retainers_can_have_one_answer_or_two():
    twins = [invoice(n, f"INV-{n}", "11800", taxable="10000", rate="10") for n in (7, 8)]
    for amount, count in (("21600", 1), ("23600", 1), ("22600", 2)):
        assert len(run(amount, invoices=twins).answers) == count, amount


def test_without_a_known_customer_there_is_no_search():
    decision = run("75600", "NEFT SOMEONE ELSE")
    assert decision.outcome == Outcome.UNMATCHED
    assert ReasonCode.NAME_NOT_RECOGNISED in reasons(decision)


def test_only_the_named_customers_invoices_are_searched():
    other = invoice(3, "INV-300", "75600", customer=2)
    decision = run("75600", invoices=(A, B, other))
    assert [sorted(line.invoice_id for line in a.lines) for a in decision.answers] == [[1, 2]]


def test_old_and_later_invoices_are_left_out_with_a_reason():
    old = invoice(3, "OLD-1", "100", on=date(2026, 1, 1))
    later = invoice(4, "LATE-1", "100", on=date(2026, 12, 20))
    decision = run("100", invoices=(old, later))
    assert decision.answers == ()
    assert {ReasonCode.OUTSIDE_WINDOW, ReasonCode.DATED_AFTER_PAYMENT} <= reasons(decision)


def test_more_than_five_invoices_are_not_combined():
    six = [invoice(n, f"S-{n}", str(100 + 2**n)) for n in range(6)]
    total = str(sum(100 + 2**n for n in range(6)))
    assert run(total, invoices=six).answers == ()


def test_the_thirty_first_invoice_is_reported_as_not_searched():
    many = [invoice(n, f"M-{n}", "1000") for n in range(1, 32)]
    decision = run("999999", invoices=many)
    [skipped] = [r for r in decision.rejections if r.reason == ReasonCode.OVER_LIMIT]
    assert skipped.invoice_ids == (31,)


def test_a_search_over_budget_is_marked_incomplete():
    decision = run("75600", settings=replace(SETTINGS, step_budget=3))
    assert not decision.search_complete
    assert decision.outcome != Outcome.AUTO
    assert ReasonCode.SEARCH_INCOMPLETE in reasons(decision)


def test_closest_totals_are_reported_when_nothing_fits():
    decision = run("75000")
    gaps = [r.gap for r in decision.rejections if r.reason == ReasonCode.CLOSEST_TOTAL]
    assert gaps
    assert min(abs(g) for g in gaps) == money("600")


def _every_answer(target, invoices):
    """The slow, obviously correct way: try everything."""
    found = set()
    for size in range(1, SETTINGS.max_per_answer + 1):
        allowed = min(SETTINGS.tolerance_per_invoice * size, SETTINGS.tolerance_max)
        for group in combinations(invoices, size):
            for choice in product(*(pay_options(i) for i in group)):
                if abs(sum(line.cash for line in choice) - target) <= allowed:
                    found.add(frozenset((line.invoice_id, line.mode) for line in choice))
    return found


def test_search_agrees_with_an_exhaustive_check(monkeypatch):
    monkeypatch.setattr("app.matching.combination_rule.MAX_ANSWERS", 10**6)
    chance = random.Random(2026)
    values = [1000, 1000, 2000, 2500, 3000, 5000]  # repeats force several answers
    for round_number in range(300):
        invoices = []
        for n in range(1, chance.randint(2, 8) + 1):
            taxable = chance.choice(values)
            invoices.append(
                invoice(
                    n,
                    f"R-{n}",
                    str(taxable * 118 // 100),
                    taxable=str(taxable),
                    rate=chance.choice(["10", None]),
                )
            )
        group = chance.sample(invoices, chance.randint(1, min(len(invoices), 6)))
        target = sum(chance.choice(pay_options(i)).cash for i in group)
        target += chance.choice([0, 0, -1, 2, 7])
        result = CombinationRule().apply(
            payment(str(target), "ASHA TRADERS"), snapshot(*invoices), SETTINGS
        )
        assert {a.key for a in result.answers} == _every_answer(target, invoices), round_number
