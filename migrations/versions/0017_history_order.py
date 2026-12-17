"""Index the time and identity pair used by each history stream."""

from alembic import op
from sqlalchemy import text

revision = "0017_history_order"
down_revision = "0016_instance_records"
branch_labels = None
depends_on = None

STREAMS = (
    ('readiness_decisions', 'created_at', 'decision_id'),
    ('lifecycle_transition_readiness', 'created_at', 'evaluation_id'),
    ('delivery_art_readiness_receipts', 'evaluated_at', 'receipt_id'),
    ('prototype_ingress_readiness_receipts', 'evaluated_at', 'receipt_id'),
    ('repository_readiness_receipts', 'evaluated_at', 'receipt_id'),
    ('repository_custody_decisions', 'evaluated_at', 'decision_id'),
    ('repository_lifecycle_decisions', 'evaluated_at', 'decision_id'),
    ('workspace_intake_evaluations', 'created_at', 'evaluation_id'),
    ('workspace_inventory_evaluations', 'created_at', 'evaluation_id'),
    ('workspace_inventory_lifecycle_evaluations', 'created_at', 'evaluation_id'),
    ('prototype_landing_readiness', 'created_at', 'evaluation_id'),
    ('prototype_maturity_readiness', 'created_at', 'evaluation_id'),
    ('prototype_closure_readiness', 'created_at', 'evaluation_id'),
    ('control_receipts', 'created_at', 'receipt_id'),
    ('ledger_events', 'event_time', 'event_id'),
    ('escalation_records', 'created_at', 'escalation_id'),
)


# Frozen here so a later change to the read model cannot alter this migration.
FOCUSED = text("""(
  lower(substr(trim(action), length(trim(action)) - 4)) NOT IN ('.read', '_read', ' read', '-read')
  OR lower(outcome) LIKE '%blocked%' OR lower(outcome) LIKE '%denied%'
  OR lower(outcome) LIKE '%rejected%' OR lower(outcome) LIKE '%failed%'
  OR lower(outcome) LIKE '%error%' OR lower(outcome) LIKE '%invalid%'
)""")


def upgrade() -> None:
    op.create_index("ix_history_ledger_focused", "ledger_events", ["event_time", "event_id"],
                    sqlite_where=FOCUSED, postgresql_where=FOCUSED)
    for table, stamp, identity in STREAMS:
        op.create_index("ix_history_" + table, table, [stamp, identity])


def downgrade() -> None:
    op.drop_index("ix_history_ledger_focused", table_name="ledger_events")
    for table, _, _ in reversed(STREAMS):
        op.drop_index("ix_history_" + table, table_name=table)
