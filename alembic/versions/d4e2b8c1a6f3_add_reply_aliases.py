"""Add reply aliases

Revision ID: d4e2b8c1a6f3
Revises: c3f1a9d2b7e5
Create Date: 2026-12-18 12:00:00.000000

"""

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "d4e2b8c1a6f3"
down_revision = "c3f1a9d2b7e5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reply_aliases",
        sa.Column("alias", sa.String(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("trigger", sa.String(), nullable=False),
        sa.Column("added_by", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint(
            "alias", "server_id", name=op.f("pk_reply_aliases")
        ),
    )


def downgrade():
    op.drop_table("reply_aliases")
