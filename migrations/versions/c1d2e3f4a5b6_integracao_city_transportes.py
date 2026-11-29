"""Registra o envio automático de pedidos de Vale Transporte à City."""

from alembic import op
import sqlalchemy as sa


revision = "c1d2e3f4a5b6"
down_revision = "b6c7d8e9f0a1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vale_transporte_integracoes_city_transportes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=False),
        sa.Column("nome_arquivo", sa.String(length=180), nullable=False),
        sa.Column("hash_arquivo", sa.String(length=64), nullable=False),
        sa.Column("quantidade_colaboradores", sa.Integer(), nullable=False),
        sa.Column("valor_creditos", sa.Numeric(12, 2), nullable=False),
        sa.Column("status_interno", sa.String(length=30), nullable=False),
        sa.Column("numero_pedido_portal", sa.String(length=30), nullable=True),
        sa.Column("status_portal", sa.String(length=100), nullable=True),
        sa.Column("comentario_portal", sa.Text(), nullable=True),
        sa.Column("erro_mensagem", sa.Text(), nullable=True),
        sa.Column("criado_por_id", sa.Integer(), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(), nullable=False),
        sa.Column("enviado_em", sa.DateTime(), nullable=True),
        sa.Column("processado_em", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["pedido_id"], ["vale_transporte_pedidos.id"]),
        sa.ForeignKeyConstraint(["criado_por_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id", name="pk_vt_city_integracao"),
        sa.UniqueConstraint("pedido_id", name="uq_vt_city_integracao_pedido"),
        sa.CheckConstraint(
            "status_interno in ('ENVIANDO', 'PROCESSADO', 'ERRO_ENVIO', 'ENVIO_INCERTO')",
            name="ck_vt_city_integracao_status",
        ),
    )
    op.create_index(
        "ix_vale_transporte_integracoes_city_transportes_status_interno",
        "vale_transporte_integracoes_city_transportes",
        ["status_interno"],
    )
    op.create_index(
        "ix_vale_transporte_integracoes_city_transportes_numero_pedido_portal",
        "vale_transporte_integracoes_city_transportes",
        ["numero_pedido_portal"],
    )


def downgrade():
    op.drop_index(
        "ix_vale_transporte_integracoes_city_transportes_numero_pedido_portal",
        table_name="vale_transporte_integracoes_city_transportes",
    )
    op.drop_index(
        "ix_vale_transporte_integracoes_city_transportes_status_interno",
        table_name="vale_transporte_integracoes_city_transportes",
    )
    op.drop_table("vale_transporte_integracoes_city_transportes")
