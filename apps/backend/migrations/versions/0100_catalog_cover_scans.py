"""Persist administrator-triggered catalog cover scan progress."""
from alembic import op
import sqlalchemy as sa

revision = "0100_catalog_cover_scans"
down_revision = "0099_catalog_cover_lookups"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("catalog_cover_scans",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("requested_by_user_id", sa.Uuid(),
                  sa.ForeignKey("app.usuarios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("found", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("not_found", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()),
        sa.CheckConstraint("id = 1", name="ck_catalog_cover_scans_singleton"),
        sa.CheckConstraint("status IN ('running','completed','failed')", name="ck_catalog_cover_scans_status"),
        schema="app")


def downgrade():
    op.drop_table("catalog_cover_scans", schema="app")
