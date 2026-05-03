"""add proxy_url to persistent browser sessions

Revision ID: 5f2db9b4b71d
Revises: 9a1b2c3d4e5f
Create Date: 2026-05-03 11:35:00.000000+00:00

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5f2db9b4b71d"
down_revision: Union[str, None] = "9a1b2c3d4e5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("persistent_browser_sessions", sa.Column("proxy_url", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("persistent_browser_sessions", "proxy_url")
