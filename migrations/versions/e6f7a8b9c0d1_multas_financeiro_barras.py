"""Vincula cobranças de multas aos títulos a pagar.

Revision ID: e6f7a8b9c0d1
Revises: b3c4d5e6f7a8
"""
from alembic import op
import sqlalchemy as sa

revision = "e6f7a8b9c0d1"
down_revision = "b3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("operacao_multas_transito", sa.Column("codigo_barras_primeira_cobranca", sa.String(48), nullable=True))
    op.add_column("operacao_multas_transito", sa.Column("codigo_barras_segunda_cobranca", sa.String(48), nullable=True))
    op.add_column("financeiro_contas_pagar_titulos", sa.Column("codigo_barras", sa.String(48), nullable=True))
    op.create_table(
        "operacao_multa_titulos_pagar",
        sa.Column("multa_id", sa.Integer(), sa.ForeignKey("operacao_multas_transito.id"), nullable=False),
        sa.Column("numero_cobranca", sa.Integer(), nullable=False),
        sa.Column("titulo_id", sa.Integer(), sa.ForeignKey("financeiro_contas_pagar_titulos.id"), nullable=False),
        sa.PrimaryKeyConstraint("multa_id", "numero_cobranca", name="pk_operacao_multa_titulos_pagar"),
        sa.UniqueConstraint("titulo_id", name="uq_operacao_multa_titulo_id"),
        sa.CheckConstraint("numero_cobranca in (1, 2)", name="ck_multa_titulo_numero_cobranca"),
    )


def downgrade():
    op.drop_table("operacao_multa_titulos_pagar")
    op.drop_column("financeiro_contas_pagar_titulos", "codigo_barras")
    op.drop_column("operacao_multas_transito", "codigo_barras_segunda_cobranca")
    op.drop_column("operacao_multas_transito", "codigo_barras_primeira_cobranca")
