"""Track administrator-triggered catalog cover scans."""
from alembic import op
import sqlalchemy as sa

revision = "0099_catalog_cover_lookups"
down_revision = "0098_literary_onboarding"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("catalog_cover_lookups",
        sa.Column("edition_id", sa.Uuid(), sa.ForeignKey("app.ediciones.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="retry"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider", sa.String(30)),
        sa.Column("external_id", sa.String(200)),
        sa.CheckConstraint("status IN ('completed','not_found','retry')", name="ck_catalog_cover_lookups_status"),
        schema="app")
    op.create_index("ix_app_catalog_cover_lookups_next_attempt_at", "catalog_cover_lookups",
                    ["next_attempt_at"], schema="app")


def downgrade():
    op.drop_index("ix_app_catalog_cover_lookups_next_attempt_at", table_name="catalog_cover_lookups", schema="app")
    op.drop_table("catalog_cover_lookups", schema="app")
