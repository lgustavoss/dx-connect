"""Multa, juros e desconto na política de faturamento (boleto).

Revision ID: 172_politica_boleto_encargos
Revises: 171_cobranca_token_espelho
Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "172_politica_boleto_encargos"
down_revision = "171_cobranca_token_espelho"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("faturamento_politica"):
        return
    cols = {c["name"] for c in insp.get_columns("faturamento_politica")}
    if "boleto_multa_percentual" not in cols:
        op.add_column(
            "faturamento_politica",
            sa.Column("boleto_multa_percentual", sa.Numeric(5, 2), nullable=True),
        )
    if "boleto_juros_mes_percentual" not in cols:
        op.add_column(
            "faturamento_politica",
            sa.Column("boleto_juros_mes_percentual", sa.Numeric(5, 2), nullable=True),
        )
    if "boleto_desconto_percentual" not in cols:
        op.add_column(
            "faturamento_politica",
            sa.Column("boleto_desconto_percentual", sa.Numeric(5, 2), nullable=True),
        )
    if "boleto_desconto_dias_antes" not in cols:
        op.add_column(
            "faturamento_politica",
            sa.Column("boleto_desconto_dias_antes", sa.Integer(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("faturamento_politica"):
        return
    cols = {c["name"] for c in insp.get_columns("faturamento_politica")}
    for name in (
        "boleto_desconto_dias_antes",
        "boleto_desconto_percentual",
        "boleto_juros_mes_percentual",
        "boleto_multa_percentual",
    ):
        if name in cols:
            op.drop_column("faturamento_politica", name)
