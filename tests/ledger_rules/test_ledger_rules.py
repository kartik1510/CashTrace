"""Random sequences of actions. After every step the ledger rules must still hold.

The rules are checked with SQL, not through the application, so a bug there cannot
hide itself. These run one action at a time: they do not test simultaneous requests.
"""

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)

from tests.support import clean_database, data_file, query, signed_in

HEADER = "account_no,value_date,bank_ref,narration,credit,balance\n"
# invoice number -> (paid in full, paid after TDS)
INVOICES = {
    "INV-1041": ("59000.00", "54000.00"),
    "INV-1042": ("23600.00", "21600.00"),
    "INV-104": ("1180.00", "1180.00"),
}
BROKEN_RULES = {
    "settled differs from the ledger": """
        SELECT i.id FROM invoice i LEFT JOIN ledger_entry l ON l.invoice_id = i.id
         GROUP BY i.id, i.amount_settled HAVING i.amount_settled <> COALESCE(SUM(l.amount), 0)""",
    "invoice over-settled": """
        SELECT id FROM invoice WHERE amount_settled < 0 OR amount_settled > total""",
    "payment posted twice": """
        SELECT bank_transaction_id FROM posting WHERE kind = 'POST' AND reversed_by_id IS NULL
         GROUP BY bank_transaction_id HAVING COUNT(*) > 1""",
    "more cash posted than received": """
        SELECT b.id FROM bank_transaction b
          JOIN posting p ON p.bank_transaction_id = b.id AND p.kind = 'POST'
               AND p.reversed_by_id IS NULL
          JOIN ledger_entry l ON l.posting_id = p.id AND l.kind = 'CASH'
         GROUP BY b.id, b.amount HAVING SUM(l.amount) > b.amount""",
}
LIVE_POSTINGS = "SELECT id FROM posting WHERE kind = 'POST' AND reversed_by_id IS NULL ORDER BY id"

PENDING_SUGGESTIONS = "SELECT id FROM match_suggestion WHERE status = 'PENDING' ORDER BY id"

lines = st.lists(
    st.tuples(
        st.sampled_from(sorted(INVOICES)),
        st.sampled_from(["full", "after tds", "short", "one of each"]),
        st.booleans(),  # also name a second invoice
    ),
    min_size=1,
    max_size=4,
)


class LedgerMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.client = signed_in()
        self.files: list[bytes] = []
        self.line_number = 0

    def upload(self, path, content):
        response = self.client.post(path, files={"file": ("file.csv", content)})
        assert response.status_code == 200, response.text
        return response.json()

    @initialize()
    def fresh_start(self):
        clean_database()
        self.upload("/imports/invoices", data_file("invoices.csv"))

    @rule(wanted=lines)
    def import_statement(self, wanted):
        rows = []
        for number, kind, add_second in wanted:
            self.line_number += 1
            full, after_tds = INVOICES[number]
            amount = {
                "full": full,
                "after tds": after_tds,
                "short": "700.00",
                "one of each": "80600.00",
            }[kind]
            note = f"NEFT {number}" + (" INV-1042" if add_second else "")
            rows.append(f"001,2026-12-01,REF{self.line_number},{note},{amount},0.00\n")
        content = (HEADER + "".join(rows)).encode()
        assert self.upload("/imports/statements", content)["added"] == len(rows)
        self.files.append(content)

    @precondition(lambda self: self.files)
    @rule(data=st.data())
    def send_a_file_again(self, data):
        content = data.draw(st.sampled_from(self.files))
        assert self.upload("/imports/statements", content)["added"] == 0

    @rule()
    def run_matching(self):
        assert self.client.post("/matching/run").status_code == 200

    @precondition(lambda self: query(LIVE_POSTINGS))
    @rule(data=st.data())
    def reverse_a_posting(self, data):
        posting_id = data.draw(st.sampled_from([row.id for row in query(LIVE_POSTINGS)]))
        assert self.client.post(f"/postings/{posting_id}/reverse").status_code == 200

    @precondition(lambda self: query(PENDING_SUGGESTIONS))
    @rule(data=st.data(), action=st.sampled_from(["approve", "approve", "reject"]))
    def decide_a_suggestion(self, data, action):
        ids = [row.id for row in query(PENDING_SUGGESTIONS)]
        suggestion_id = data.draw(st.sampled_from(ids))
        response = self.client.post(f"/suggestions/{suggestion_id}/{action}")
        # 409 is a correct refusal: already posted, or the invoices have changed.
        assert response.status_code in (200, 409), response.text

    @invariant()
    def ledger_rules_hold(self):
        for problem, sql in BROKEN_RULES.items():
            assert query(sql) == [], problem


LedgerMachine.TestCase.settings = settings(max_examples=25, stateful_step_count=20, deadline=None)
TestLedger = LedgerMachine.TestCase
