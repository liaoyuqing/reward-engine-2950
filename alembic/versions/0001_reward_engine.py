"""reward engine tables: referral_reports, reward_rule_versions, conversions, reward_items"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_reward_engine"
# note: revision ids are global inside one Alembic environment; this repo ships
# exactly one head, so the id is unique to this project tree.
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(64), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "referral_reports",
        *_audit_columns(),
        sa.Column("report_no", sa.String(40), nullable=False),
        sa.Column("referrer_type", sa.String(20), nullable=False),
        sa.Column("referrer_id", sa.Uuid(), nullable=False),
        sa.Column("external_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("intended_product_code", sa.String(40), nullable=False),
    )
    op.create_table(
        "reward_rule_versions",
        *_audit_columns(),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("config_json", postgresql.JSONB(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
    )
    op.create_table(
        "conversions",
        *_audit_columns(),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("referral_reports.id"), nullable=False),
        sa.Column("conversion_no", sa.String(40), nullable=False),
        sa.Column("paid_fen", sa.BigInteger(), nullable=False),
        sa.Column("converted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reward_entitlement", sa.String(10), nullable=False, server_default="cash"),
    )
    op.create_table(
        "reward_items",
        *_audit_columns(),
        sa.Column("conversion_id", sa.Uuid(), sa.ForeignKey("conversions.id"), nullable=False),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("referral_reports.id"), nullable=False),
        sa.Column("payee_type", sa.String(20), nullable=False),
        sa.Column("payee_id", sa.Uuid(), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("gross_fen", sa.BigInteger(), nullable=False),
        sa.Column("points", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("status_reason", sa.String(40), nullable=False),
        sa.Column("calc_trace", postgresql.JSONB(), nullable=False),
        sa.Column("calc_fingerprint", sa.String(64), nullable=False),
    )
    op.create_index("uq_reward_items_conversion", "reward_items", ["conversion_id"], unique=True)
    op.create_index(
        "ix_conversions_report_time", "conversions", ["report_id", "converted_at"]
    )
    op.create_index("uq_reward_rule_versions_version", "reward_rule_versions", ["version"], unique=True)
    op.create_index("uq_conversions_no", "conversions", ["conversion_no"], unique=True)
    op.create_index("uq_referral_reports_no", "referral_reports", ["report_no"], unique=True)


def downgrade() -> None:
    op.drop_table("reward_items")
    op.drop_table("conversions")
    op.drop_table("reward_rule_versions")
    op.drop_table("referral_reports")