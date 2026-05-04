"""add openrouter api key to browser profiles

Revision ID: a6d4b8c2e91f
Revises: 8c2b7f7d9e2a
Create Date: 2026-05-04 15:00:00.000000+00:00

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a6d4b8c2e91f"
down_revision: Union[str, None] = "8c2b7f7d9e2a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("browser_profiles", sa.Column("openrouter_api_key", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("browser_profiles", "openrouter_api_key")
