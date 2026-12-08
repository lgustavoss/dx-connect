"""Emissão de boleto: campos no título + config do provedor (#365).

Revision ID: 169_faturamento_boleto
Revises: 168_boleto_pools_multi
Create Date: 2026-11-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "169_faturamento_boleto"
down_revision = "168_boleto_pools_multi"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("faturamento_titulos"):
        cols = {c["name"] for c in insp.get_columns("faturamento_titulos")}
        adds = [
            ("boleto_token", sa.Column("boleto_token", sa.String(length=120), nullable=True)),
            ("boleto_provedor", sa.Column("boleto_provedor", sa.String(length=40), nullable=True)),
            ("boleto_linha_digitavel", sa.Column("boleto_linha_digitavel", sa.String(length=60), nullable=True)),
            ("boleto_codigo_barras", sa.Column("boleto_codigo_barras", sa.String(length=60), nullable=True)),
            ("boleto_pix_copia_cola", sa.Column("boleto_pix_copia_cola", sa.Text(), nullable=True)),
            ("boleto_status", sa.Column("boleto_status", sa.String(length=40), nullable=True)),
            ("boleto_gerado_em", sa.Column("boleto_gerado_em", sa.DateTime(timezone=True), nullable=True)),
            ("boleto_ultimo_erro", sa.Column("boleto_ultimo_erro", sa.Text(), nullable=True)),
        ]
        for name, col in adds:
            if name not in cols:
                op.add_column("faturamento_titulos", col)
        # Índice único parcial: um token BC por provedor.
        idxs = {i["name"] for i in insp.get_indexes("faturamento_titulos")}
        if "uq_faturamento_titulo_boleto_token" not in idxs:
            op.create_index(
                "uq_faturamento_titulo_boleto_token",
                "faturamento_titulos",
                ["boleto_provedor", "boleto_token"],
                unique=True,
                sqlite_where=sa.text("boleto_token IS NOT NULL"),
                postgresql_where=sa.text("boleto_token IS NOT NULL"),
            )

    if not insp.has_table("faturamento_cobranca"):
        op.create_table(
            "faturamento_cobranca",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("provedor", sa.String(length=40), nullable=False, server_default="boleto_cloud"),
            sa.Column(
                "api_base_url",
                sa.String(length=255),
                nullable=False,
                server_default="https://sandbox.boletocloud.com/api/v1",
            ),
            sa.Column("api_key_cifrada", sa.Text(), nullable=True),
            sa.Column("pool_id_origem", sa.Integer(), nullable=True),
            sa.Column("pool_apelido", sa.String(length=120), nullable=True),
            sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("faturamento_cobranca"):
        op.drop_table("faturamento_cobranca")
    if insp.has_table("faturamento_titulos"):
        idxs = {i["name"] for i in insp.get_indexes("faturamento_titulos")}
        if "uq_faturamento_titulo_boleto_token" in idxs:
            op.drop_index("uq_faturamento_titulo_boleto_token", table_name="faturamento_titulos")
        cols = {c["name"] for c in insp.get_columns("faturamento_titulos")}
        for name in (
            "boleto_ultimo_erro",
            "boleto_gerado_em",
            "boleto_status",
            "boleto_pix_copia_cola",
            "boleto_codigo_barras",
            "boleto_linha_digitavel",
            "boleto_provedor",
            "boleto_token",
        ):
            if name in cols:
                op.drop_column("faturamento_titulos", name)
