"""Status de liberação da conta bancária + fila Ops.

Revision ID: 174_liberacao_conta_boleto
Revises: 173_conta_seq_nosso_num
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "174_liberacao_conta_boleto"
down_revision = "173_conta_seq_nosso_num"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("cobranca_contas_bancarias"):
        cols = {c["name"] for c in insp.get_columns("cobranca_contas_bancarias")}
        if "liberacao_status" not in cols:
            op.add_column(
                "cobranca_contas_bancarias",
                sa.Column(
                    "liberacao_status",
                    sa.String(length=32),
                    nullable=False,
                    server_default="rascunho",
                ),
            )
        if "liberacao_solicitada_em" not in cols:
            op.add_column(
                "cobranca_contas_bancarias",
                sa.Column("liberacao_solicitada_em", sa.DateTime(timezone=True), nullable=True),
            )
        if "liberacao_pronta_em" not in cols:
            op.add_column(
                "cobranca_contas_bancarias",
                sa.Column("liberacao_pronta_em", sa.DateTime(timezone=True), nullable=True),
            )

    if not insp.has_table("boleto_liberacao_solicitacoes"):
        op.create_table(
            "boleto_liberacao_solicitacoes",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "cliente_saas_id",
                sa.Integer(),
                sa.ForeignKey("clientes_saas.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("conta_id_origem", sa.Integer(), nullable=False),
            sa.Column(
                "status",
                sa.String(length=32),
                nullable=False,
                server_default="pendente",
            ),
            sa.Column("snapshot_json", sa.JSON(), nullable=True),
            sa.Column(
                "pool_id",
                sa.Integer(),
                sa.ForeignKey("boleto_pools.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("notas", sa.Text(), nullable=True),
            sa.Column(
                "solicitado_em",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.Column("concluido_em", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "ix_boleto_liberacao_status",
            "boleto_liberacao_solicitacoes",
            ["status"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("boleto_liberacao_solicitacoes"):
        op.drop_table("boleto_liberacao_solicitacoes")

    if insp.has_table("cobranca_contas_bancarias"):
        cols = {c["name"] for c in insp.get_columns("cobranca_contas_bancarias")}
        for col in ("liberacao_pronta_em", "liberacao_solicitada_em", "liberacao_status"):
            if col in cols:
                op.drop_column("cobranca_contas_bancarias", col)
