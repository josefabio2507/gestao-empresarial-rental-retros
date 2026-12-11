"""Adiciona modalidade e quantidade de parcelas à cotação.

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
"""
from alembic import op
import sqlalchemy as sa

revision = "b3c4d5e6f7a8"
down_revision = "a2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("suprimentos_cotacoes") as batch_op:
        batch_op.add_column(sa.Column("modalidade_pagamento", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("quantidade_parcelas", sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table("suprimentos_cotacoes") as batch_op:
        batch_op.drop_column("quantidade_parcelas")
        batch_op.drop_column("modalidade_pagamento")
