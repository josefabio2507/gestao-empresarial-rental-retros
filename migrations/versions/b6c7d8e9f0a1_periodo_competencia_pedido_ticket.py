"""Adiciona período de competência aos pedidos Tícket."""

from alembic import op
import sqlalchemy as sa


revision = "b6c7d8e9f0a1"
down_revision = "z8a9b0c1d2e3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("dp_pedido_ticket_empresas") as batch_op:
        batch_op.add_column(sa.Column("data_competencia_inicio", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("data_competencia_fim", sa.Date(), nullable=True))


def downgrade():
    with op.batch_alter_table("dp_pedido_ticket_empresas") as batch_op:
        batch_op.drop_column("data_competencia_fim")
        batch_op.drop_column("data_competencia_inicio")
