"""WP-07 P0 Security Hardening: Token Versioning, Origin Ownership, Staff Invitations.

Revision ID: 006_wp07_p0_security_hardening
Revises: 005_reconcile_legacy_parity
Create Date: 2026-12-14
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "006_wp07_p0_security_hardening"
down_revision: Union[str, None] = "005_reconcile_legacy_parity"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _v1():
    helper_path = Path(__file__).resolve().parents[1] / "helpers" / "v1_reconcile.py"
    spec = importlib.util.spec_from_file_location("smartstock_alembic_v1_reconcile", helper_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def upgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()

    v1.ensure_pg_enum(bind, "roleenum", ("OWNER", "MANAGER", "CASHIER"))

    # 1. Add token_version and origin_business_id to users
    v1.reconcile_table_additions(
        op,
        "users",
        columns=[
            lambda: sa.Column(
                "token_version",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            ),
            lambda: sa.Column("origin_business_id", sa.Integer(), nullable=True),
        ],
        fks=[
            {
                "name": "fk_users_origin_business_id_businesses",
                "cols": ["origin_business_id"],
                "ref_table": "businesses",
                "ref_cols": ["id"],
                "ondelete": "SET NULL",
            }
        ],
        indexes=[("ix_users_origin_business_id", ["origin_business_id"], False)],
    )

    # 2. Enforce unique membership per (user_id, business_id)
    v1.reconcile_table_additions(
        op,
        "business_memberships",
        uqs=[{"name": "uq_user_business_membership", "cols": ["user_id", "business_id"]}],
        pre_uq_conflict_ignore_nulls=False,
    )

    # 3. Create staff_invitations table for consent-based onboarding
    v1.ensure_table(
        op,
        "staff_invitations",
        lambda: op.create_table(
            "staff_invitations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("invited_by_user_id", sa.Integer(), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("full_name", sa.String(length=255), nullable=False),
            sa.Column("phone", sa.String(length=20), nullable=True),
            sa.Column(
                "role",
                v1.pg_enum(("OWNER", "MANAGER", "CASHIER"), "roleenum"),
                nullable=False,
            ),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default=sa.text("'PENDING'"),
            ),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("accepted_by_user_id", sa.Integer(), nullable=True),
            sa.Column("accepted_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("token_hash", name="uq_staff_invitations_token_hash"),
        ),
        indexes=[
            ("ix_staff_invitations_id", ["id"], False),
            ("ix_staff_invitations_business_id", ["business_id"], False),
            ("ix_staff_invitations_invited_by_user_id", ["invited_by_user_id"], False),
            ("ix_staff_invitations_email", ["email"], False),
            ("ix_staff_invitations_status", ["status"], False),
            ("ix_staff_invitations_accepted_by_user_id", ["accepted_by_user_id"], False),
        ],
    )


def downgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    inspector = v1.fresh_inspector(op)
    if inspector.has_table("staff_invitations"):
        op.drop_table("staff_invitations")

    inspector = v1.fresh_inspector(op)
    if inspector.has_table("business_memberships"):
        matched_uq = v1.find_unique_constraint(
            inspector, "business_memberships", "uq_user_business_membership", ["user_id", "business_id"]
        )
        if matched_uq:
            uq_name = matched_uq.get("name") or "uq_user_business_membership"
            if is_sqlite:
                with op.batch_alter_table(
                    "business_memberships",
                    naming_convention=v1.V1_NAMING_CONVENTION,
                    recreate="always",
                ) as batch_op:
                    batch_op.drop_constraint(uq_name, type_="unique")
            else:
                op.drop_constraint(uq_name, "business_memberships", type_="unique")

    inspector = v1.fresh_inspector(op)
    if inspector.has_table("users"):
        user_cols = v1.column_map(inspector, "users")
        fk = v1.find_fk(inspector, "users", ["origin_business_id"], "businesses", ["id"])
        existing_ix = {ix.get("name") for ix in inspector.get_indexes("users")}
        has_token_ver = "token_version" in user_cols
        has_origin_biz = "origin_business_id" in user_cols

        if fk or has_token_ver or has_origin_biz or ("ix_users_origin_business_id" in existing_ix):
            if is_sqlite:
                with op.batch_alter_table(
                    "users",
                    naming_convention=v1.V1_NAMING_CONVENTION,
                    recreate="always",
                ) as batch_op:
                    if "ix_users_origin_business_id" in existing_ix:
                        batch_op.drop_index("ix_users_origin_business_id")
                    if fk and fk.get("name"):
                        batch_op.drop_constraint(fk["name"], type_="foreignkey")
                    if has_origin_biz:
                        batch_op.drop_column("origin_business_id")
                    if has_token_ver:
                        batch_op.drop_column("token_version")
            else:
                if fk and fk.get("name"):
                    op.drop_constraint(fk["name"], "users", type_="foreignkey")
                if "ix_users_origin_business_id" in existing_ix:
                    op.drop_index("ix_users_origin_business_id", table_name="users")
                if has_origin_biz:
                    op.drop_column("users", "origin_business_id")
                if has_token_ver:
                    op.drop_column("users", "token_version")
