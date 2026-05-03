"""add profile proxy and profile-backed browser sessions

Revision ID: 8c2b7f7d9e2a
Revises: 5f2db9b4b71d
Create Date: 2026-05-03 12:30:00.000000+00:00

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8c2b7f7d9e2a"
down_revision: Union[str, None] = "5f2db9b4b71d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("browser_profiles", sa.Column("proxy_url", sa.String(), nullable=True))
    op.add_column("persistent_browser_sessions", sa.Column("browser_profile_id", sa.String(), nullable=True))
    op.create_index(
        "ix_persistent_browser_sessions_browser_profile_id",
        "persistent_browser_sessions",
        ["browser_profile_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_persistent_browser_sessions_browser_profile_id", table_name="persistent_browser_sessions")
    op.drop_column("persistent_browser_sessions", "browser_profile_id")
    op.drop_column("browser_profiles", "proxy_url")
