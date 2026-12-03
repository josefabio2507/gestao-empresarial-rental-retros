"""Cria controle idempotente dos avisos de férias."""

from alembic import op
import sqlalchemy as sa


revision = "feriasemail001"
down_revision = "f3c9a71b5d20"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ferias_email_notificacoes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ferias_colaborador_id",
            sa.Integer(),
            sa.ForeignKey("ferias_colaboradores.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("tentativas", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("erro", sa.String(length=255), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("atualizado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("enviado_em", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "ferias_colaborador_id",
            name="uq_ferias_email_notificacoes_periodo",
        ),
    )


def downgrade():
    op.drop_table("ferias_email_notificacoes")
