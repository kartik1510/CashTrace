"""Acceptance cases written as data: the invoices, the payment and the right answer."""

import json
from pathlib import Path

import pytest

from app.matching.matcher import decide
from tests.builders import SETTINGS, invoice, payment, snapshot

DATA = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
IDS = {number: position for position, number in enumerate(DATA["invoices"], start=1)}
NUMBERS = {position: number for number, position in IDS.items()}


def build(number, settled):
    spec = DATA["invoices"][number]
    return invoice(
        IDS[number],
        number,
        spec["total"],
        taxable=spec["taxable"],
        rate=spec.get("rate"),
        customer=spec["customer"],
        settled=settled.get(number, "0"),
    )


def test_there_are_twenty_five_cases():
    assert len(DATA["cases"]) == 25


@pytest.mark.parametrize("case", DATA["cases"], ids=[c["name"] for c in DATA["cases"]])
def test_case(case):
    invoices = [build(number, case.get("settled", {})) for number in case["open"]]
    decision = decide(payment(case["amount"], case["note"]), snapshot(*invoices), SETTINGS)
    assert decision.outcome == case["outcome"]
    if "reason" in case:
        assert case["reason"] in {rejection.reason for rejection in decision.rejections}
    if "lines" in case:
        got = {NUMBERS[line.invoice_id]: line.mode for line in decision.answers[0].lines}
        assert got == case["lines"]
