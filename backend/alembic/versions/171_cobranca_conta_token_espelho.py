"""Espelho do token de conta de emissão em faturamento_cobranca.

Revision ID: 171_cobranca_token_espelho
Revises: 170_fatura_sem_contrato
Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "171_cobranca_token_espelho"
down_revision = "170_fatura_sem_contrato"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("faturamento_cobranca"):
        return
    cols = {c["name"] for c in insp.get_columns("faturamento_cobranca")}
    if "conta_token_cifrado" not in cols:
        op.add_column(
            "faturamento_cobranca",
            sa.Column("conta_token_cifrado", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("faturamento_cobranca"):
        return
    cols = {c["name"] for c in insp.get_columns("faturamento_cobranca")}
    if "conta_token_cifrado" in cols:
        op.drop_column("faturamento_cobranca", "conta_token_cifrado")
