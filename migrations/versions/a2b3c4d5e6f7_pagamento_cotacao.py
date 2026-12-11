"""Adiciona dados de pagamento ao nivel da cotacao."""

from alembic import op
import sqlalchemy as sa


revision = "a2b3c4d5e6f7"
down_revision = "feriasemail001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("suprimentos_cotacoes") as batch_op:
        batch_op.add_column(
            sa.Column("tipo_pagamento_financeiro", sa.String(length=30), nullable=True)
        )
        batch_op.add_column(
            sa.Column("forma_pagamento_financeiro", sa.String(length=30), nullable=True)
        )
        batch_op.add_column(sa.Column("cartao_credito_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            "ix_suprimentos_cotacoes_tipo_pagamento_financeiro",
            ["tipo_pagamento_financeiro"],
        )
        batch_op.create_index(
            "ix_suprimentos_cotacoes_forma_pagamento_financeiro",
            ["forma_pagamento_financeiro"],
        )
        batch_op.create_index(
            "ix_suprimentos_cotacoes_cartao_credito_id",
            ["cartao_credito_id"],
        )
        batch_op.create_foreign_key(
            "fk_suprimentos_cotacoes_cartao_credito_id",
            "financeiro_cartoes_credito",
            ["cartao_credito_id"],
            ["id"],
        )


def downgrade():
    with op.batch_alter_table("suprimentos_cotacoes") as batch_op:
        batch_op.drop_constraint(
            "fk_suprimentos_cotacoes_cartao_credito_id",
            type_="foreignkey",
        )
        batch_op.drop_index("ix_suprimentos_cotacoes_cartao_credito_id")
        batch_op.drop_index("ix_suprimentos_cotacoes_forma_pagamento_financeiro")
        batch_op.drop_index("ix_suprimentos_cotacoes_tipo_pagamento_financeiro")
        batch_op.drop_column("cartao_credito_id")
        batch_op.drop_column("forma_pagamento_financeiro")
        batch_op.drop_column("tipo_pagamento_financeiro")
