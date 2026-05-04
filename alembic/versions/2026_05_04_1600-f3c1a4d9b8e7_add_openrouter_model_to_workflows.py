"""add openrouter model to workflows

Revision ID: f3c1a4d9b8e7
Revises: a6d4b8c2e91f
Create Date: 2026-05-04 16:00:00.000000+00:00

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3c1a4d9b8e7"
down_revision: Union[str, None] = "a6d4b8c2e91f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workflows", sa.Column("openrouter_model", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("workflows", "openrouter_model")
