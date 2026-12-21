"""Fatura/título avulsa sem contrato (#1496).

Revision ID: 170_fatura_sem_contrato
Revises: 169_faturamento_boleto
Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "170_fatura_sem_contrato"
down_revision = "169_faturamento_boleto"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("faturamento_faturas"):
        uqs = {c["name"] for c in insp.get_unique_constraints("faturamento_faturas")}
        if "uq_faturamento_fatura_contrato_competencia" in uqs:
            op.drop_constraint(
                "uq_faturamento_fatura_contrato_competencia",
                "faturamento_faturas",
                type_="unique",
            )
        cols = {c["name"]: c for c in insp.get_columns("faturamento_faturas")}
        if cols.get("contrato_id") and cols["contrato_id"].get("nullable") is False:
            op.alter_column(
                "faturamento_faturas",
                "contrato_id",
                existing_type=sa.Integer(),
                nullable=True,
            )
        idxs = {i["name"] for i in insp.get_indexes("faturamento_faturas")}
        if "uq_faturamento_fatura_contrato_competencia" not in idxs:
            op.create_index(
                "uq_faturamento_fatura_contrato_competencia",
                "faturamento_faturas",
                ["contrato_id", "competencia"],
                unique=True,
                postgresql_where=sa.text("contrato_id IS NOT NULL"),
                sqlite_where=sa.text("contrato_id IS NOT NULL"),
            )
        if "uq_faturamento_fatura_empresa_competencia_avulsa" not in idxs:
            op.create_index(
                "uq_faturamento_fatura_empresa_competencia_avulsa",
                "faturamento_faturas",
                ["empresa_id", "competencia"],
                unique=True,
                postgresql_where=sa.text("contrato_id IS NULL AND empresa_id IS NOT NULL"),
                sqlite_where=sa.text("contrato_id IS NULL AND empresa_id IS NOT NULL"),
            )

    if insp.has_table("faturamento_titulos"):
        cols = {c["name"]: c for c in insp.get_columns("faturamento_titulos")}
        if cols.get("contrato_id") and cols["contrato_id"].get("nullable") is False:
            op.alter_column(
                "faturamento_titulos",
                "contrato_id",
                existing_type=sa.Integer(),
                nullable=True,
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("faturamento_faturas"):
        idxs = {i["name"] for i in insp.get_indexes("faturamento_faturas")}
        if "uq_faturamento_fatura_empresa_competencia_avulsa" in idxs:
            op.drop_index(
                "uq_faturamento_fatura_empresa_competencia_avulsa",
                table_name="faturamento_faturas",
            )
        if "uq_faturamento_fatura_contrato_competencia" in idxs:
            op.drop_index(
                "uq_faturamento_fatura_contrato_competencia",
                table_name="faturamento_faturas",
            )
        # Downgrade só é seguro se não restarem faturas sem contrato.
        op.create_unique_constraint(
            "uq_faturamento_fatura_contrato_competencia",
            "faturamento_faturas",
            ["contrato_id", "competencia"],
        )

    # Não reverte nullable=False automaticamente (pode falhar com linhas avulsas).
