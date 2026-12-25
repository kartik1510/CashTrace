"""Starting TDS rates and rule version 1.

Rates come from commercial guides, not the law itself: change them here or in the table.
Money in the settings is text, because a JSON number would be read back as a float.
"""

import json

from sqlalchemy import text

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SETTINGS = {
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


def upgrade() -> None:
    op.execute(
        "INSERT INTO tds_rule (code, rate_percent, valid_from) VALUES"
        " ('PROF_10', 10.00, '2026-04-01'), ('TECH_2', 2.00, '2026-04-01')"
    )
    # A bound parameter: SQLAlchemy would read ':60' inside a literal as a placeholder.
    op.execute(
        text(
            "INSERT INTO ruleset (status, note, settings)"
            " VALUES ('ACTIVE', 'version 1', CAST(:settings AS JSONB))"
        ).bindparams(settings=json.dumps(SETTINGS))
    )


def downgrade() -> None:
    """Nothing to do: the seeded rows go when migration 0001 drops the tables.

    Deleting them here would fail, because decisions and postings point at rule version 1.
    """
