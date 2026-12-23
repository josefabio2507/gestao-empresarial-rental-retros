from flask import Flask, url_for
from config import Config
from app.extensions import db, migrate, login_manager
from app.utils.formatadores import formatar_leitura_horimetro
from decimal import Decimal, InvalidOperation
from flask_login import current_user


def _formatar_moeda_brl(valor):
    if valor is None:
        return "-"
    try:
        numero = Decimal(str(valor)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return "-"
    texto = f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _url_modulo_navegacao(departamento_slug, modulo_slug):
    destinos = {
        ("financeiro", "contas_a_pagar"): ("financeiro_contas_pagar.dashboard", {}),
        ("financeiro", "contas_a_receber"): ("financeiro_contas_receber.dashboard", {}),
        ("financeiro", "fluxo_caixa"): ("financeiro.fluxo_caixa_dashboard", {}),
        ("financeiro", "clientes"): ("financeiro_clientes.listar", {}),
        ("financeiro", "relatorios"): ("financeiro.relatorios", {}),
        ("suprimentos", "fornecedores"): ("suprimentos_fornecedores.listar", {}),
        ("suprimentos", "categorias"): ("suprimentos_categorias.listar", {}),
        ("suprimentos", "unidades_medida"): ("suprimentos_unidades_medida.listar", {}),
        ("suprimentos", "itens"): ("suprimentos_itens.listar", {}),
        ("suprimentos", "centros_custo"): ("suprimentos_centros_custo.listar", {}),
        ("suprimentos", "fornecedor_itens"): ("suprimentos_fornecedor_itens.listar", {}),
        ("suprimentos", "requisicoes_compra"): ("suprimentos_requisicoes.listar", {}),
        ("suprimentos", "cotacoes"): ("suprimentos_cotacoes.listar", {}),
        ("suprimentos", "ordens_compra"): ("suprimentos_ordens_compra.listar", {}),
        ("suprimentos", "estoque"): ("suprimentos_estoque.listar", {}),
        ("suprimentos", "indicadores"): ("suprimentos_indicadores.painel", {}),
        ("suprimentos", "alcadas_aprovacao"): ("suprimentos_alcadas_aprovacao.listar", {}),
        ("suprimentos", "compradores"): ("suprimentos_compradores.listar", {}),
        ("operacao", "veiculos_equipamentos"): ("veiculos_equipamentos.index", {}),
        ("departamento_pessoal", "colaboradores"): ("colaboradores.listar_colaboradores", {}),
        ("departamento_pessoal", "documentos"): ("documentos.index", {}),
        ("departamento_pessoal", "vale_transporte"): ("vale_transporte.index", {}),
        ("departamento_pessoal", "pedido_refeicoes"): ("pedido_refeicoes.index", {}),
        ("departamento_pessoal", "pedido_tiquete"): ("pedido_tiquete.index", {}),
        ("seguranca_trabalho", "epis"): ("seguranca_trabalho.epis", {}),
        ("fiscal", "documentos_fiscais"): ("fiscal.documentos", {}),
        ("administracao", "usuarios"): ("usuarios.listar_usuarios", {}),
        ("administracao", "permissoes"): ("permissoes.listar_permissoes", {}),
        ("administracao", "auditoria"): ("admin.logs", {}),
    }
    endpoint, valores = destinos.get((departamento_slug, modulo_slug), ("departamentos.detalhe_departamento", {"slug_departamento": departamento_slug}))
    return url_for(endpoint, **valores)


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)
    from app.tema_reveillon import tema_reveillon_ativo
    app.jinja_env.globals["tema_reveillon_ativo"] = tema_reveillon_ativo
    app.jinja_env.globals["formatar_moeda_brl"] = _formatar_moeda_brl
    app.jinja_env.globals["formatar_leitura_horimetro"] = formatar_leitura_horimetro

    @app.context_processor
    def injetar_navegacao_global():
        if not current_user.is_authenticated:
            return {"navegacao_departamentos": []}

        from app.services.permissoes_service import (
            buscar_departamentos_liberados_usuario,
            buscar_modulos_liberados,
        )

        departamentos = buscar_departamentos_liberados_usuario(current_user)
        for departamento in departamentos:
            departamento.navegacao_modulos = [
                {
                    "nome": modulo.nome,
                    "slug": modulo.slug,
                    "url": _url_modulo_navegacao(departamento.slug, modulo.slug),
                }
                for modulo in buscar_modulos_liberados(current_user, departamento.slug)
            ]

        return {
            "navegacao_departamentos": departamentos,
        }

    # Inicializa��o das extens�es
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    from app.models import Usuario
    from app.startup_migrations import executar_migrations_startup
    from app.startup_seeds import executar_seeds_startup
    from app.fiscal_diagnostics import aplicar_diagnostico_manifestacao
    from app.fiscal_danfe import aplicar_gerador_danfe_completo
    from app.fiscal_drive_storage import aplicar_upload_drive_fiscal
    from app.fiscal_oc_vinculo import aplicar_busca_documentos_oc

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return Usuario.query.get(int(user_id))
        except (TypeError, ValueError):
            return None

    executar_migrations_startup(app)
    executar_seeds_startup(app)
    aplicar_diagnostico_manifestacao(app)
    aplicar_gerador_danfe_completo(app)
    aplicar_upload_drive_fiscal(app)
    aplicar_busca_documentos_oc(app)

    from app.departamento_pessoal.vale_transporte.br_mobilidade_worker import (
        registrar_comandos_br_mobilidade,
    )
    registrar_comandos_br_mobilidade(app)

    from app.services.fiscal_scheduler import iniciar_consulta_automatica_sefaz
    iniciar_consulta_automatica_sefaz(app)
    from app.services.ferias_scheduler import iniciar_verificacao_automatica_ferias
    iniciar_verificacao_automatica_ferias(app)

    # Importa��o dos Blueprints
    from app.main.routes import main_bp
    from app.auth.routes import auth_bp
    from app.usuarios.routes import usuarios_bp
    from app.permissoes.routes import permissoes_bp
    from app.departamentos.routes import departamentos_bp
    from app.departamento_pessoal.routes import departamento_pessoal_bp
    from app.departamento_pessoal.colaboradores.routes import colaboradores_bp
    from app.departamento_pessoal.pedido_refeicoes.routes import pedido_refeicoes_bp
    from app.departamento_pessoal.documentos.routes import documentos_bp
    from app.departamento_pessoal.vale_transporte.routes import vale_transporte_bp
    from app.departamento_pessoal.ferias_routes import ferias_bp
    from app.departamento_pessoal.pedido_tiquete.routes import pedido_tiquete_bp
    from app.financeiro.routes import financeiro_bp
    from app.financeiro.contas_pagar.routes import financeiro_contas_pagar_bp
    from app.financeiro.contas_receber.routes import financeiro_contas_receber_bp
    from app.financeiro.clientes.routes import financeiro_clientes_bp
    from app.fiscal.routes import fiscal_bp
    from app.suprimentos.routes import suprimentos_bp
    from app.suprimentos.fornecedores.routes import suprimentos_fornecedores_bp
    from app.suprimentos.categorias.routes import suprimentos_categorias_bp
    from app.suprimentos.unidades_medida.routes import suprimentos_unidades_medida_bp
    from app.suprimentos.itens.routes import suprimentos_itens_bp
    from app.suprimentos.centros_custo.routes import suprimentos_centros_custo_bp
    from app.suprimentos.fornecedor_itens.routes import suprimentos_fornecedor_itens_bp
    from app.suprimentos.requisicoes.routes import suprimentos_requisicoes_bp
    from app.suprimentos.cotacoes.routes import suprimentos_cotacoes_bp
    from app.suprimentos.ordens_compra.routes import suprimentos_ordens_compra_bp
    from app.suprimentos.estoque.routes import suprimentos_estoque_bp
    from app.suprimentos.indicadores.routes import suprimentos_indicadores_bp
    from app.suprimentos.alcadas_aprovacao.routes import suprimentos_alcadas_aprovacao_bp
    from app.suprimentos.compradores.routes import suprimentos_compradores_bp
    from app.operacao.routes import operacao_bp
    from app.operacao.veiculos_equipamentos.routes import veiculos_equipamentos_bp
    from app.operacao.ordens_servico.routes import ordens_servico_bp
    from app.seguranca_trabalho.routes import seguranca_trabalho_bp
    from app.admin import admin_bp
    from app.admin.cargos import cargos_bp
    from app.admin.equipes import equipes_bp

    # Registro dos Blueprints
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(usuarios_bp, url_prefix="/usuarios")
    app.register_blueprint(permissoes_bp, url_prefix="/permissoes")
    app.register_blueprint(departamentos_bp, url_prefix="/departamentos")
    app.register_blueprint(departamento_pessoal_bp, url_prefix="/departamento-pessoal")
    app.register_blueprint(colaboradores_bp, url_prefix="/departamento-pessoal/colaboradores")
    app.register_blueprint(pedido_refeicoes_bp, url_prefix="/departamento-pessoal/pedido-refeicoes")
    app.register_blueprint(documentos_bp, url_prefix="/departamento-pessoal/documentos")
    app.register_blueprint(vale_transporte_bp, url_prefix="/departamento-pessoal/vale-transporte")
    app.register_blueprint(ferias_bp, url_prefix="/departamento-pessoal/ferias")
    app.register_blueprint(pedido_tiquete_bp, url_prefix="/departamento-pessoal/pedido-tiquete")
    app.register_blueprint(financeiro_bp, url_prefix="/financeiro")
    app.register_blueprint(financeiro_contas_pagar_bp, url_prefix="/financeiro/contas-a-pagar")
    app.register_blueprint(financeiro_contas_receber_bp, url_prefix="/financeiro/contas-a-receber")
    app.register_blueprint(financeiro_clientes_bp, url_prefix="/financeiro/clientes")
    app.register_blueprint(fiscal_bp, url_prefix="/fiscal")
    app.register_blueprint(suprimentos_bp, url_prefix="/suprimentos")
    app.register_blueprint(suprimentos_fornecedores_bp, url_prefix="/suprimentos/fornecedores")
    app.register_blueprint(suprimentos_categorias_bp, url_prefix="/suprimentos/categorias")
    app.register_blueprint(suprimentos_unidades_medida_bp, url_prefix="/suprimentos/unidades-medida")
    app.register_blueprint(suprimentos_itens_bp, url_prefix="/suprimentos/itens")
    app.register_blueprint(suprimentos_centros_custo_bp, url_prefix="/suprimentos/centros-custo")
    app.register_blueprint(suprimentos_fornecedor_itens_bp, url_prefix="/suprimentos/fornecedor-itens")
    app.register_blueprint(suprimentos_requisicoes_bp, url_prefix="/suprimentos/requisicoes")
    app.register_blueprint(suprimentos_cotacoes_bp, url_prefix="/suprimentos/cotacoes")
    app.register_blueprint(suprimentos_ordens_compra_bp, url_prefix="/suprimentos/ordens-compra")
    app.register_blueprint(suprimentos_estoque_bp, url_prefix="/suprimentos/estoque")
    app.register_blueprint(suprimentos_indicadores_bp, url_prefix="/suprimentos/indicadores")
    app.register_blueprint(suprimentos_alcadas_aprovacao_bp, url_prefix="/suprimentos/alcadas-aprovacao")
    app.register_blueprint(suprimentos_compradores_bp, url_prefix="/suprimentos/compradores")
    app.register_blueprint(operacao_bp, url_prefix="/operacao")
    app.register_blueprint(veiculos_equipamentos_bp, url_prefix="/operacao/gestao-veiculos-epgs")
    app.register_blueprint(ordens_servico_bp, url_prefix="/operacao/ordens-de-servico")
    app.register_blueprint(seguranca_trabalho_bp, url_prefix="/seguranca-trabalho")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(cargos_bp, url_prefix="/admin/cargos")
    app.register_blueprint(equipes_bp, url_prefix="/admin/equipes")

    return app
