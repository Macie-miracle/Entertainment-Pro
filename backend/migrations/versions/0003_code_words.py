"""the statement's code is words now, which need more room than digits

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Unfinished voices still ask for digits. They only live for two hours, so they are started again.
    op.execute("DELETE FROM custom_voices WHERE status = 'draft'")
    with op.batch_alter_table("custom_voices") as t:
        t.alter_column("statement_code", existing_type=sa.String(8), type_=sa.String(120))


def downgrade() -> None:
    op.execute("DELETE FROM custom_voices WHERE status = 'draft'")
    op.execute("UPDATE custom_voices SET statement_code = NULL")
    with op.batch_alter_table("custom_voices") as t:
        t.alter_column("statement_code", existing_type=sa.String(120), type_=sa.String(8))
