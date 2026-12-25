"""Tables, and the rules the database itself enforces."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# One SQL statement per entry.
STATEMENTS = (
    "CREATE SEQUENCE event_seq",
    "CREATE TABLE customer (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL UNIQUE)",
    """
    CREATE TABLE tds_rule (
      id BIGSERIAL PRIMARY KEY, code TEXT NOT NULL,
      rate_percent NUMERIC(5,2) NOT NULL CHECK (rate_percent > 0 AND rate_percent < 100),
      valid_from DATE NOT NULL, valid_to DATE, UNIQUE (code, valid_from))
    """,
    """
    CREATE TABLE ruleset (
      id BIGSERIAL PRIMARY KEY,
      status TEXT NOT NULL CHECK (status IN ('DRAFT','ACTIVE','RETIRED')),
      settings JSONB NOT NULL, note TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now())
    """,
    "CREATE UNIQUE INDEX one_active_ruleset ON ruleset (status) WHERE status = 'ACTIVE'",
    """
    CREATE TABLE invoice (
      id BIGSERIAL PRIMARY KEY, seq BIGINT NOT NULL DEFAULT nextval('event_seq'),
      customer_id BIGINT NOT NULL REFERENCES customer(id),
      number TEXT NOT NULL UNIQUE, invoice_date DATE NOT NULL,
      taxable_value NUMERIC(14,2) NOT NULL, gst_amount NUMERIC(14,2) NOT NULL,
      total NUMERIC(14,2) NOT NULL,
      tds_rule_id BIGINT REFERENCES tds_rule(id),
      amount_settled NUMERIC(14,2) NOT NULL DEFAULT 0, version INT NOT NULL DEFAULT 1,
      CHECK (total = taxable_value + gst_amount),
      CHECK (amount_settled >= 0 AND amount_settled <= total))
    """,
    "CREATE INDEX invoice_customer ON invoice (customer_id)",
    """
    CREATE TABLE import_batch (
      id BIGSERIAL PRIMARY KEY, seq BIGINT NOT NULL DEFAULT nextval('event_seq'),
      kind TEXT NOT NULL CHECK (kind IN ('INVOICES','STATEMENT')),
      file_name TEXT NOT NULL, file_sha256 TEXT NOT NULL UNIQUE,
      imported_at TIMESTAMPTZ NOT NULL DEFAULT now())
    """,
    """
    CREATE TABLE bank_transaction (
      id BIGSERIAL PRIMARY KEY, batch_id BIGINT NOT NULL REFERENCES import_batch(id),
      account_no TEXT NOT NULL, line_key TEXT NOT NULL, value_date DATE NOT NULL,
      amount NUMERIC(14,2) NOT NULL CHECK (amount > 0), narration TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'UNMATCHED'
        CHECK (status IN ('UNMATCHED','REVIEW','POSTED')),
      UNIQUE (account_no, line_key))
    """,
    "CREATE INDEX bank_transaction_status ON bank_transaction (status)",
    """
    CREATE TABLE match_decision (
      id BIGSERIAL PRIMARY KEY, seq BIGINT NOT NULL DEFAULT nextval('event_seq'),
      bank_transaction_id BIGINT NOT NULL REFERENCES bank_transaction(id),
      ruleset_id BIGINT NOT NULL REFERENCES ruleset(id),
      outcome TEXT NOT NULL CHECK (outcome IN ('AUTO','REVIEW','UNMATCHED')),
      search_complete BOOLEAN NOT NULL)
    """,
    "CREATE INDEX match_decision_payment ON match_decision (bank_transaction_id)",
    """
    CREATE TABLE match_suggestion (
      id BIGSERIAL PRIMARY KEY, decision_id BIGINT NOT NULL REFERENCES match_decision(id),
      rank INT NOT NULL, score INT NOT NULL,
      source TEXT NOT NULL CHECK (source IN ('RULES','EMAIL','MANUAL')),
      status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','APPROVED','REJECTED','STALE')),
      version INT NOT NULL DEFAULT 1)
    """,
    "CREATE INDEX match_suggestion_decision ON match_suggestion (decision_id)",
    """
    CREATE TABLE match_line (
      id BIGSERIAL PRIMARY KEY, suggestion_id BIGINT NOT NULL REFERENCES match_suggestion(id),
      invoice_id BIGINT NOT NULL REFERENCES invoice(id),
      pay_mode TEXT NOT NULL CHECK (pay_mode IN ('FULL','AFTER_TDS')),
      cash NUMERIC(14,2) NOT NULL, tds NUMERIC(14,2) NOT NULL,
      charge NUMERIC(14,2) NOT NULL DEFAULT 0, rounding NUMERIC(14,2) NOT NULL,
      UNIQUE (suggestion_id, invoice_id))
    """,
    """
    CREATE TABLE match_rejection (
      id BIGSERIAL PRIMARY KEY, decision_id BIGINT NOT NULL REFERENCES match_decision(id),
      invoice_ids BIGINT[] NOT NULL, reason_code TEXT NOT NULL, gap NUMERIC(14,2))
    """,
    "CREATE INDEX match_rejection_decision ON match_rejection (decision_id)",
    """
    CREATE TABLE posting (
      id BIGSERIAL PRIMARY KEY, seq BIGINT NOT NULL DEFAULT nextval('event_seq'),
      bank_transaction_id BIGINT NOT NULL REFERENCES bank_transaction(id),
      suggestion_id BIGINT REFERENCES match_suggestion(id),
      ruleset_id BIGINT NOT NULL REFERENCES ruleset(id),
      kind TEXT NOT NULL CHECK (kind IN ('POST','REVERSAL')),
      reverses_id BIGINT UNIQUE REFERENCES posting(id),
      reversed_by_id BIGINT REFERENCES posting(id),
      source TEXT NOT NULL CHECK (source IN ('RULES','EMAIL','MANUAL')),
      posted_by TEXT NOT NULL, posted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      CHECK (source <> 'EMAIL' OR posted_by <> 'SYSTEM'))
    """,
    """
    CREATE UNIQUE INDEX one_live_posting ON posting (bank_transaction_id)
      WHERE kind = 'POST' AND reversed_by_id IS NULL
    """,
    """
    CREATE TABLE ledger_entry (
      id BIGSERIAL PRIMARY KEY, posting_id BIGINT NOT NULL REFERENCES posting(id),
      invoice_id BIGINT NOT NULL REFERENCES invoice(id),
      kind TEXT NOT NULL CHECK (kind IN ('CASH','TDS','CHARGE','ROUNDING')),
      amount NUMERIC(14,2) NOT NULL CHECK (amount <> 0))
    """,
    "CREATE INDEX ledger_entry_invoice ON ledger_entry (invoice_id)",
    """
    CREATE TABLE audit_log (
      id BIGSERIAL PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
      entity TEXT NOT NULL, entity_id BIGINT NOT NULL,
      at TIMESTAMPTZ NOT NULL DEFAULT now())
    """,
)

TABLES_IN_DROP_ORDER = (
    "audit_log",
    "ledger_entry",
    "posting",
    "match_rejection",
    "match_line",
    "match_suggestion",
    "match_decision",
    "bank_transaction",
    "import_batch",
    "invoice",
    "ruleset",
    "tds_rule",
    "customer",
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES_IN_DROP_ORDER:
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP SEQUENCE event_seq")
