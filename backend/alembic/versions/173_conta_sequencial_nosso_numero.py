"""Sequencial do nosso número na conta bancária de cobrança.

Revision ID: 173_conta_seq_nosso_num
Revises: 172_politica_boleto_encargos
Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "173_conta_seq_nosso_num"
down_revision = "172_politica_boleto_encargos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("cobranca_contas_bancarias"):
        return
    cols = {c["name"] for c in insp.get_columns("cobranca_contas_bancarias")}
    if "sequencial_nosso_numero" not in cols:
        op.add_column(
            "cobranca_contas_bancarias",
            sa.Column("sequencial_nosso_numero", sa.String(length=32), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("cobranca_contas_bancarias"):
        return
    cols = {c["name"] for c in insp.get_columns("cobranca_contas_bancarias")}
    if "sequencial_nosso_numero" in cols:
        op.drop_column("cobranca_contas_bancarias", "sequencial_nosso_numero")
