"""add storage connections and browser session downloads

Revision ID: 7e4c2a1b9d6f
Revises: f3c1a4d9b8e7
Create Date: 2026-07-27 12:00:00.000000
"""

import sqlalchemy as sa

from alembic import op

revision: str = "7e4c2a1b9d6f"
down_revision: str | None = "f3c1a4d9b8e7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "storage_connections",
        sa.Column("storage_connection_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("bucket_name", sa.String(), nullable=False),
        sa.Column("endpoint_url", sa.String(), nullable=False),
        sa.Column("region", sa.String(), nullable=False),
        sa.Column("key_prefix", sa.String(), nullable=True),
        sa.Column("access_key_id", sa.String(), nullable=False),
        sa.Column("encrypted_secret_access_key", sa.Text(), nullable=False),
        sa.Column("encryption_method", sa.String(), nullable=False),
        sa.Column("presigned_url_ttl_seconds", sa.Integer(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(), nullable=True),
        sa.Column("last_test_error", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("modified_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("storage_connection_id"),
    )
    op.create_index("idx_storage_connections_org", "storage_connections", ["organization_id"], unique=False)
    op.create_index(
        "uq_storage_connections_org_name_active",
        "storage_connections",
        ["organization_id", "name"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_storage_connections_org_default",
        "storage_connections",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("is_default IS TRUE AND deleted_at IS NULL"),
    )

    op.add_column(
        "browser_profiles",
        sa.Column("default_storage_connection_id", sa.String(), nullable=True),
    )
    op.create_index(
        "ix_browser_profiles_default_storage_connection_id",
        "browser_profiles",
        ["default_storage_connection_id"],
        unique=False,
    )

    op.add_column(
        "persistent_browser_sessions",
        sa.Column("storage_connection_id", sa.String(), nullable=True),
    )
    op.create_index(
        "ix_persistent_browser_sessions_storage_connection_id",
        "persistent_browser_sessions",
        ["storage_connection_id"],
        unique=False,
    )

    op.create_table(
        "browser_session_downloads",
        sa.Column("download_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("browser_session_id", sa.String(), nullable=False),
        sa.Column("storage_connection_id", sa.String(), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=True),
        sa.Column("original_filename", sa.String(), nullable=True),
        sa.Column("content_type", sa.String(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("sha256", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("modified_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("download_id"),
    )
    op.create_index(
        "idx_browser_session_downloads_org_session",
        "browser_session_downloads",
        ["organization_id", "browser_session_id"],
        unique=False,
    )
    op.create_index(
        "idx_browser_session_downloads_storage",
        "browser_session_downloads",
        ["storage_connection_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_browser_session_downloads_storage", table_name="browser_session_downloads")
    op.drop_index("idx_browser_session_downloads_org_session", table_name="browser_session_downloads")
    op.drop_table("browser_session_downloads")

    op.drop_index(
        "ix_persistent_browser_sessions_storage_connection_id",
        table_name="persistent_browser_sessions",
    )
    op.drop_column("persistent_browser_sessions", "storage_connection_id")

    op.drop_index(
        "ix_browser_profiles_default_storage_connection_id",
        table_name="browser_profiles",
    )
    op.drop_column("browser_profiles", "default_storage_connection_id")

    op.drop_index("uq_storage_connections_org_default", table_name="storage_connections")
    op.drop_index("uq_storage_connections_org_name_active", table_name="storage_connections")
    op.drop_index("idx_storage_connections_org", table_name="storage_connections")
    op.drop_table("storage_connections")
