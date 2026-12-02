from datetime import date, timedelta
import hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from app.decorators import module_permission_required
from app.extensions import db
from app.models import (
    Colaborador,
    Equipe,
    FeriasColaborador,
    PedidoTicketPedido,
    PedidoTicketEvento,
    PedidoTicketBeneficiario,
    PedidoTicketCadastroBeneficiario,
    PedidoTicketEmpresa,
    PedidoTicketContrato,
    PedidoTicketUnidadeEntrega,
    PedidoTicketTabelaValor,
)
from app.departamento_pessoal.pedido_tiquete.excel_service import gerar_planilha_pedido
from app.departamento_pessoal.pedido_tiquete.portal_service import PortalTicketError, enviar_planilha_para_portal
from app.services.permissoes_service import usuario_tem_permissao
from app.departamento_pessoal.colaboradores.services import formatar_cpf


pedido_tiquete_bp = Blueprint("pedido_tiquete", __name__)
PRODUTOS = ("TAE", "TRE", "TKE", "TFE")
FORMAS_CALCULO = (
    ("DIARIA", "Valor de diária"),
    ("DIARIA_FIXO", "Valor de diária + valor fixo mensal individual"),
    ("CESTA", "Cesta básica"),
    ("CESTA_DIARIA", "Cesta + diária"),
    ("FIXO", "Valor fixo mensal individual"),
)
FORMAS_CALCULO_IDS = {item[0] for item in FORMAS_CALCULO}
CALCULOS_COM_DIARIA = {"DIARIA", "DIARIA_FIXO", "CESTA_DIARIA"}
CALCULOS_COM_CESTA = {"CESTA", "CESTA_DIARIA"}
CALCULOS_COM_FIXO = {"FIXO", "DIARIA_FIXO"}
LIMITE_BENEFICIARIOS_PEDIDO = 245
TRANSICOES_HISTORICO = {
    "rascunho": {"cancelado"},
    "enviando": {"processado", "rejeitado", "falha"},
    "enviado": {"processado", "rejeitado", "falha"},
    "falha": {"processado", "rejeitado", "rascunho"},
}
ESTADOS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()


def _digitos(valor):
    return "".join(caractere for caractere in valor if caractere.isdigit())


def _data_form(nome):
    return date.fromisoformat(request.form.get(nome, ""))


def _data_form_opcional(nome):
    valor = request.form.get(nome, "").strip()
    return date.fromisoformat(valor) if valor else None


def _valor_monetario_form(nome, descricao):
    texto = request.form.get(nome, "").strip().replace(",", ".")
    try:
        valor = Decimal(texto).quantize(Decimal("0.01"))
    except (InvalidOperation, AttributeError):
        raise ValueError(f"Informe um valor válido para {descricao}.")
    if not valor.is_finite() or valor < 0 or valor > Decimal("9999999999.99"):
        raise ValueError(f"Confira o valor de {descricao}.")
    return valor


def _somar_dias_uteis(inicio, quantidade):
    atual = inicio
    contagem = 0
    while contagem < quantidade:
        atual += timedelta(days=1)
        if atual.weekday() < 5:
            contagem += 1
    return atual


def _get_por_parametro(modelo, nome_parametro):
    registro_id = request.args.get(nome_parametro, type=int)
    return db.session.get(modelo, registro_id) if registro_id is not None else None


def _pode(acao):
    return usuario_tem_permissao(current_user, "departamento_pessoal", "pedido_tiquete", acao)


def _exigir_feature_ativa():
    if not current_app.config.get("PEDIDO_TICKET_ENABLED", False):
        abort(404)


def _registrar_evento(numero_pedido, tipo, descricao, *, pedido=None, status_anterior=None, status_novo=None, protocolo=None, arquivo_sha256=None, quantidade_beneficiarios=None, valor_total=None):
    db.session.add(PedidoTicketEvento(
        pedido_id=pedido.id if pedido else None,
        numero_pedido=numero_pedido,
        tipo=tipo,
        descricao=descricao,
        status_anterior=status_anterior,
        status_novo=status_novo,
        protocolo=protocolo,
        arquivo_sha256=arquivo_sha256,
        quantidade_beneficiarios=quantidade_beneficiarios,
        valor_total=valor_total,
        usuario_id=current_user.id if current_user.is_authenticated else None,
    ))


@pedido_tiquete_bp.route("/")
@module_permission_required("departamento_pessoal", "pedido_tiquete", "visualizar")
def index():
    _exigir_feature_ativa()
    abas = {"empresas", "unidades", "beneficiarios", "cadastro_beneficiarios", "novo_pedido", "pedidos", "valores"}
    aba = request.args.get("aba", "empresas")
    if aba not in abas:
        aba = "empresas"
    busca_colaborador = request.args.get("busca", "").strip()[:80]
    equipe_id_filtro = request.args.get("equipe_id", type=int)
    if equipe_id_filtro is not None and equipe_id_filtro <= 0:
        equipe_id_filtro = None
    tipo_beneficio_filtro = request.args.get("tipo_beneficio", "").strip().upper()
    if tipo_beneficio_filtro not in PRODUTOS:
        tipo_beneficio_filtro = ""
    colaboradores = []
    cadastros_beneficiarios = []
    calculo_beneficiario_por_colaborador = {}
    valores_por_empresa_pedido = {}
    ferias_por_colaborador_e_pedido = {}
    if aba in {"novo_pedido", "cadastro_beneficiarios"}:
        if aba == "novo_pedido":
            if tipo_beneficio_filtro:
                cadastros_ativos = PedidoTicketCadastroBeneficiario.query.filter_by(
                    ativo=True, tipo_beneficio=tipo_beneficio_filtro
                )
                colaboradores_com_beneficio = cadastros_ativos.with_entities(
                    PedidoTicketCadastroBeneficiario.colaborador_id
                ).distinct()
                consulta_colaboradores = Colaborador.query.join(Equipe).filter(
                    Colaborador.ativo.is_(True),
                    Equipe.ativo.is_(True),
                    Colaborador.id.in_(colaboradores_com_beneficio),
                )
                limite_colaboradores = LIMITE_BENEFICIARIOS_PEDIDO
            else:
                consulta_colaboradores = None
                limite_colaboradores = 0
        else:
            # O cadastro mestre depende apenas do status do colaborador.
            consulta_colaboradores = Colaborador.query.filter(Colaborador.ativo.is_(True))
            limite_colaboradores = 500

        if aba == "novo_pedido" and equipe_id_filtro and consulta_colaboradores is not None:
            consulta_colaboradores = consulta_colaboradores.filter(Equipe.id == equipe_id_filtro)
        if busca_colaborador and consulta_colaboradores is not None:
            termo = f"%{busca_colaborador}%"
            consulta_colaboradores = consulta_colaboradores.filter(or_(
                Colaborador.nome.ilike(termo),
                Colaborador.matricula.ilike(termo),
                Colaborador.cpf.ilike(termo),
            ))
        if consulta_colaboradores is not None:
            colaboradores = consulta_colaboradores.order_by(Colaborador.nome).limit(limite_colaboradores).all()
            registros_calculo = PedidoTicketCadastroBeneficiario.query.filter(
                PedidoTicketCadastroBeneficiario.ativo.is_(True),
                PedidoTicketCadastroBeneficiario.tipo_beneficio == tipo_beneficio_filtro,
                PedidoTicketCadastroBeneficiario.colaborador_id.in_([item.id for item in colaboradores]),
            ).all()
            calculo_beneficiario_por_colaborador = {
                item.colaborador_id: {
                    "cadastro_id": item.id,
                    "tipo_calculo": item.tipo_calculo or "",
                    "valor_fixo_mensal": str(item.valor_fixo_mensal or Decimal("0.00")),
                }
                for item in registros_calculo
            }
        if aba == "cadastro_beneficiarios":
            cadastros_beneficiarios = PedidoTicketCadastroBeneficiario.query.join(Colaborador).order_by(Colaborador.nome, PedidoTicketCadastroBeneficiario.tipo_beneficio).limit(500).all()

    pedido_edicao = _get_por_parametro(PedidoTicketPedido, "pedido_id")
    if pedido_edicao and pedido_edicao.status != "rascunho":
        pedido_edicao = None
    empresas_para_pedido = PedidoTicketEmpresa.query.filter_by(ativo=True)
    if pedido_edicao:
        empresas_para_pedido = empresas_para_pedido.filter_by(numero_pedido=pedido_edicao.numero_pedido)
    if aba == "novo_pedido" and tipo_beneficio_filtro:
        empresas_para_pedido = empresas_para_pedido.filter_by(produto=tipo_beneficio_filtro)
    empresas_para_pedido = empresas_para_pedido.order_by(PedidoTicketEmpresa.numero_pedido.desc(), PedidoTicketEmpresa.nome_empresa).limit(100).all()

    if aba == "novo_pedido" and colaboradores and empresas_para_pedido:
        periodos_competencia = [
            (empresa_item.id, empresa_item.data_competencia_inicio, empresa_item.data_competencia_fim)
            for empresa_item in empresas_para_pedido
            if empresa_item.data_competencia_inicio and empresa_item.data_competencia_fim
        ]
        if periodos_competencia:
            inicio_minimo = min(inicio for _, inicio, _ in periodos_competencia)
            fim_maximo = max(fim for _, _, fim in periodos_competencia)
            ferias_aprovadas = FeriasColaborador.query.filter(
                FeriasColaborador.colaborador_id.in_([item.id for item in colaboradores]),
                FeriasColaborador.aprovacao_status == "aprovada",
                FeriasColaborador.inicio_ferias <= fim_maximo,
                FeriasColaborador.fim_ferias >= inicio_minimo,
            ).order_by(FeriasColaborador.inicio_ferias).all()
            ferias_por_colaborador = {}
            for ferias_item in ferias_aprovadas:
                ferias_por_colaborador.setdefault(ferias_item.colaborador_id, []).append(ferias_item)
            for empresa_id, inicio_competencia, fim_competencia in periodos_competencia:
                for colaborador_id, periodos in ferias_por_colaborador.items():
                    periodos_sobrepostos = [
                        {
                            "inicio": item.inicio_ferias.isoformat(),
                            "fim": item.fim_ferias.isoformat(),
                        }
                        for item in periodos
                        if item.inicio_ferias <= fim_competencia
                        and item.fim_ferias >= inicio_competencia
                    ]
                    if periodos_sobrepostos:
                        ferias_por_colaborador_e_pedido.setdefault(colaborador_id, {})[
                            str(empresa_id)
                        ] = periodos_sobrepostos

    if aba == "novo_pedido" and empresas_para_pedido:
        tabelas_valores = PedidoTicketTabelaValor.query.filter_by(ativo=True).all()
        for empresa_item in empresas_para_pedido:
            tabela = next((
                item for item in tabelas_valores
                if item.cnpj == empresa_item.cnpj
                and item.numero_contrato == empresa_item.numero_contrato
                and item.tipo_beneficio == empresa_item.produto
                and item.data_inicio <= empresa_item.data_credito
                and (item.data_fim is None or item.data_fim >= empresa_item.data_credito)
            ), None)
            if tabela:
                valores_por_empresa_pedido[str(empresa_item.id)] = {
                    "id": tabela.id,
                    "valor_diaria": str(tabela.valor_diaria),
                    "valor_cesta": str(tabela.valor_cesta),
                }
    pedido_selecionado = _get_por_parametro(PedidoTicketPedido, "ver_pedido")
    beneficiarios_do_pedido = []
    colaboradores_no_pedido = set()
    if pedido_selecionado:
        beneficiarios_do_pedido = PedidoTicketBeneficiario.query.filter_by(
            pedido_id=pedido_selecionado.id
        ).order_by(PedidoTicketBeneficiario.nome).all()
    if pedido_edicao:
        colaboradores_no_pedido = {
            row[0] for row in PedidoTicketBeneficiario.query.with_entities(
                PedidoTicketBeneficiario.colaborador_id
            ).filter_by(pedido_id=pedido_edicao.id).all() if row[0] is not None
        }

    unidades_ativas = PedidoTicketUnidadeEntrega.query.filter_by(ativo=True).order_by(PedidoTicketUnidadeEntrega.nome_unidade).limit(245).all()
    return render_template(
        "departamento_pessoal/pedido_tiquete/index.html",
        aba=aba,
        empresas=PedidoTicketEmpresa.query.order_by(PedidoTicketEmpresa.criado_em.desc()).limit(100).all(),
        empresas_ativas=PedidoTicketEmpresa.query.filter_by(ativo=True).order_by(PedidoTicketEmpresa.numero_pedido.desc(), PedidoTicketEmpresa.nome_empresa).limit(100).all(),
        empresas_para_pedido=empresas_para_pedido,
        editar_empresa=_get_por_parametro(PedidoTicketEmpresa, "editar_empresa"),
        contratos=PedidoTicketContrato.query.order_by(PedidoTicketContrato.nome_empresa, PedidoTicketContrato.numero_contrato, PedidoTicketContrato.produto).limit(200).all(),
        contratos_ativos=PedidoTicketContrato.query.filter_by(ativo=True).order_by(PedidoTicketContrato.nome_empresa, PedidoTicketContrato.numero_contrato, PedidoTicketContrato.produto).limit(200).all(),
        editar_contrato=_get_por_parametro(PedidoTicketContrato, "editar_contrato"),
        empresas_unidades=PedidoTicketContrato.query.order_by(PedidoTicketContrato.nome_empresa, PedidoTicketContrato.numero_contrato).limit(100).all(),
        empresas_unidades_ativas=PedidoTicketContrato.query.filter_by(ativo=True).order_by(PedidoTicketContrato.nome_empresa, PedidoTicketContrato.numero_contrato).limit(100).all(),
        unidades=PedidoTicketUnidadeEntrega.query.order_by(PedidoTicketUnidadeEntrega.nome_unidade).limit(100).all(),
        unidades_ativas=unidades_ativas,
        editar_unidade=_get_por_parametro(PedidoTicketUnidadeEntrega, "editar_unidade"),
        beneficiarios=PedidoTicketBeneficiario.query.order_by(PedidoTicketBeneficiario.nome).limit(100).all(),
        pedidos=[linha[0] for linha in PedidoTicketBeneficiario.query.with_entities(
            PedidoTicketBeneficiario.numero_pedido
        ).distinct().order_by(PedidoTicketBeneficiario.numero_pedido.desc()).limit(100).all()],
        pedidos_ticket=PedidoTicketPedido.query.order_by(PedidoTicketPedido.criado_em.desc()).limit(100).all(),
        pedido_edicao=pedido_edicao,
        pedido_selecionado=pedido_selecionado,
        beneficiarios_do_pedido=beneficiarios_do_pedido,
        colaboradores=colaboradores,
        colaboradores_cadastro=colaboradores if aba == "cadastro_beneficiarios" else [],
        cadastros_beneficiarios=cadastros_beneficiarios,
        formatar_cpf=formatar_cpf,
        busca_colaborador=busca_colaborador,
        equipes_para_filtro=Equipe.query.filter_by(ativo=True).order_by(Equipe.nome).all() if aba == "novo_pedido" else [],
        equipe_id_filtro=equipe_id_filtro,
        tipo_beneficio_filtro=tipo_beneficio_filtro,
        calculo_beneficiario_por_colaborador=calculo_beneficiario_por_colaborador,
        valores_por_empresa_pedido=valores_por_empresa_pedido,
        ferias_por_colaborador_e_pedido=ferias_por_colaborador_e_pedido,
        contratos_para_valores=db.session.query(
            PedidoTicketContrato.cnpj,
            PedidoTicketContrato.nome_empresa,
            PedidoTicketContrato.numero_contrato,
            PedidoTicketContrato.produto,
        ).filter(PedidoTicketContrato.ativo.is_(True)).order_by(
            PedidoTicketContrato.nome_empresa,
            PedidoTicketContrato.numero_contrato,
            PedidoTicketContrato.produto,
        ).all() if aba == "valores" else [],
        tabelas_valores=PedidoTicketTabelaValor.query.order_by(
            PedidoTicketTabelaValor.cnpj,
            PedidoTicketTabelaValor.numero_contrato,
            PedidoTicketTabelaValor.tipo_beneficio,
            PedidoTicketTabelaValor.data_inicio.desc(),
        ).limit(500).all() if aba == "valores" else [],
        editar_calculo_beneficiario=_get_por_parametro(PedidoTicketCadastroBeneficiario, "editar_calculo"),
        formas_calculo=FORMAS_CALCULO,
        colaboradores_no_pedido=colaboradores_no_pedido,
        unidades_pedido=unidades_ativas,
        produtos=PRODUTOS,
        estados=ESTADOS,
        pode_criar=_pode("criar"),
        pode_editar=_pode("editar"),
        limite_beneficiarios=LIMITE_BENEFICIARIOS_PEDIDO,
        data_hoje=date.today().isoformat(),
        ticket_upload_habilitado=current_app.config.get("PEDIDO_TICKET_UPLOAD_ENABLED", False),
    )


@pedido_tiquete_bp.route("/pedidos/<numero_pedido>/excel", methods=["GET"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "visualizar")
def baixar_excel(numero_pedido):
    _exigir_feature_ativa()
    if not numero_pedido.isdigit() or len(numero_pedido) > 10:
        flash("Número de pedido inválido.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="empresas"))

    empresas = PedidoTicketEmpresa.query.filter_by(numero_pedido=numero_pedido).order_by(
        PedidoTicketEmpresa.id
    ).all()
    beneficiarios = PedidoTicketBeneficiario.query.filter_by(
        numero_pedido=numero_pedido
    ).order_by(PedidoTicketBeneficiario.id).all()
    cnpjs = {empresa.cnpj for empresa in empresas}
    unidades = PedidoTicketUnidadeEntrega.query.filter(
        PedidoTicketUnidadeEntrega.cnpj.in_(cnpjs)
    ).order_by(PedidoTicketUnidadeEntrega.id).all()
    if not empresas or not beneficiarios:
        flash("Cadastre os contratos e beneficiários do pedido antes de gerar a planilha.", "warning")
        return redirect(url_for("pedido_tiquete.index", aba="empresas"))

    modelo = Path(__file__).with_name("modelo_pedido_ticket.xlsx")
    if not modelo.is_file():
        flash("O modelo oficial do Excel não está disponível.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="empresas"))

    try:
        arquivo = gerar_planilha_pedido(modelo, numero_pedido, empresas, unidades, beneficiarios)
    except ValueError as erro:
        flash(str(erro), "danger")
        return redirect(url_for("pedido_tiquete.index", aba="empresas"))

    pedido = PedidoTicketPedido.query.filter_by(numero_pedido=numero_pedido).first()
    arquivo.seek(0)
    arquivo_sha256 = hashlib.sha256(arquivo.getvalue()).hexdigest()
    arquivo.seek(0)
    _registrar_evento(
        numero_pedido,
        "arquivo_gerado",
        "Planilha Excel gerada para download.",
        pedido=pedido,
        status_novo="arquivo_gerado",
        arquivo_sha256=arquivo_sha256,
        quantidade_beneficiarios=len(beneficiarios),
        valor_total=sum((item.valor_mensal for item in beneficiarios), Decimal("0.00")),
    )
    db.session.commit()
    resposta = send_file(
        arquivo,
        as_attachment=True,
        download_name=f"pedido_tiquete_{numero_pedido}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        max_age=0,
    )
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


@pedido_tiquete_bp.route("/pedidos/<int:pedido_id>/enviar-ticket", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def enviar_pedido_ticket(pedido_id):
    _exigir_feature_ativa()
    if not current_app.config.get("PEDIDO_TICKET_UPLOAD_ENABLED", False):
        abort(404)
    if request.form.get("confirmacao_envio") != "sim":
        abort(400)

    pedido = db.session.get(PedidoTicketPedido, pedido_id)
    if not pedido or pedido.status != "rascunho":
        abort(404)

    empresas = PedidoTicketEmpresa.query.filter_by(
        numero_pedido=pedido.numero_pedido
    ).order_by(PedidoTicketEmpresa.id).all()
    beneficiarios = PedidoTicketBeneficiario.query.filter_by(
        pedido_id=pedido.id
    ).order_by(PedidoTicketBeneficiario.id).all()
    if not empresas or not beneficiarios:
        flash("O pedido precisa ter contrato e beneficiários antes do envio.", "warning")
        return redirect(url_for("pedido_tiquete.index", aba="pedidos"))

    cnpjs = {empresa.cnpj for empresa in empresas}
    unidades = PedidoTicketUnidadeEntrega.query.filter(
        PedidoTicketUnidadeEntrega.cnpj.in_(cnpjs)
    ).order_by(PedidoTicketUnidadeEntrega.id).all()
    modelo = Path(__file__).with_name("modelo_pedido_ticket.xlsx")
    if not modelo.is_file():
        flash("O modelo oficial do Excel não está disponível.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="pedidos"))

    try:
        arquivo = gerar_planilha_pedido(
            modelo, pedido.numero_pedido, empresas, unidades, beneficiarios
        )
        arquivo_sha256 = hashlib.sha256(arquivo.getvalue()).hexdigest()
        arquivo.seek(0)
        with NamedTemporaryFile(suffix=".xlsx", delete=False) as temporario:
            temporario.write(arquivo.read())
            caminho = Path(temporario.name)

        simulacao = current_app.config.get("PEDIDO_TICKET_SIMULATION", False)
        if not simulacao:
            atualizado = PedidoTicketPedido.query.filter_by(
                id=pedido.id, status="rascunho"
            ).update({"status": "enviando"}, synchronize_session=False)
            if not atualizado:
                db.session.rollback()
                flash("Este pedido já está sendo enviado ou não está mais em rascunho.", "warning")
                return redirect(url_for("pedido_tiquete.index", aba="pedidos"))
            _registrar_evento(
                pedido.numero_pedido,
                "envio_iniciado",
                "Envio confirmado pelo operador e iniciado no Portal Ticket.",
                pedido=pedido,
                status_anterior="rascunho",
                status_novo="enviando",
                arquivo_sha256=arquivo_sha256,
                quantidade_beneficiarios=pedido.quantidade_beneficiarios,
                valor_total=pedido.valor_total,
            )
            db.session.commit()

        resultado = enviar_planilha_para_portal(
            caminho,
            operador_id=str(current_user.get_id()),
            confirmado=True,
            settings=current_app.config,
        )
        if resultado.status == "upload_iniciado":
            pedido.status = "enviado"
            _registrar_evento(
                pedido.numero_pedido,
                "upload_iniciado",
                "Portal Ticket confirmou o início do upload; processamento ainda pendente.",
                pedido=pedido,
                status_anterior="enviando",
                status_novo="enviado",
                protocolo=resultado.protocolo,
                arquivo_sha256=arquivo_sha256,
                quantidade_beneficiarios=pedido.quantidade_beneficiarios,
                valor_total=pedido.valor_total,
            )
            db.session.commit()
            flash(
                "Upload iniciado no Portal Ticket. O processamento do pedido ainda precisa ser confirmado no portal.",
                "info",
            )
        else:
            _registrar_evento(
                pedido.numero_pedido,
                "envio_simulado" if resultado.status == "simulado" else "retorno_portal",
                resultado.mensagem[:255],
                pedido=pedido,
                status_anterior="rascunho" if simulacao else "enviando",
                status_novo=resultado.status[:20],
                protocolo=resultado.protocolo,
                quantidade_beneficiarios=pedido.quantidade_beneficiarios,
                valor_total=pedido.valor_total,
            )
            db.session.commit()
            flash(resultado.mensagem, "info")
        return redirect(url_for("pedido_tiquete.index", aba="pedidos"))
    except PortalTicketError as erro:
        db.session.rollback()
        pedido_atual = db.session.get(PedidoTicketPedido, pedido_id)
        if pedido_atual and pedido_atual.status == "enviando":
            pedido_atual.status = "falha"
            _registrar_evento(
                pedido_atual.numero_pedido,
                "falha_envio",
                f"Portal Ticket interrompeu o envio ({type(erro).__name__}).",
                pedido=pedido_atual,
                status_anterior="enviando",
                status_novo="falha",
            )
            db.session.commit()
        flash(str(erro), "warning")
        return redirect(url_for("pedido_tiquete.index", aba="pedidos"))
    except ValueError as erro:
        db.session.rollback()
        pedido_atual = db.session.get(PedidoTicketPedido, pedido_id)
        if pedido_atual and pedido_atual.status == "enviando":
            pedido_atual.status = "falha"
            _registrar_evento(
                pedido_atual.numero_pedido,
                "falha_envio",
                f"Portal Ticket interrompeu o envio ({type(erro).__name__}).",
                pedido=pedido_atual,
                status_anterior="enviando",
                status_novo="falha",
            )
            db.session.commit()
        flash(str(erro), "warning")
        return redirect(url_for("pedido_tiquete.index", aba="pedidos"))
    finally:
        if "caminho" in locals():
            caminho.unlink(missing_ok=True)


def _proximo_numero_pedido():
    numeros_empresa = PedidoTicketEmpresa.query.with_entities(PedidoTicketEmpresa.numero_pedido).all()
    numeros_pedido = PedidoTicketPedido.query.with_entities(PedidoTicketPedido.numero_pedido).all()
    existentes = [
        int(numero) for (numero,) in numeros_empresa + numeros_pedido
        if str(numero).isdigit()
    ]
    proximo = max(existentes, default=0) + 1
    if proximo > 9_999_999_999:
        raise ValueError("O limite de numeração de pedidos foi atingido.")
    return f"{proximo:010d}"


def _dados_contrato_form(contrato=None):
    cnpj = request.form.get("cnpj", "").strip().upper()
    nome = request.form.get("nome_empresa", "").strip()
    numero_contrato = _digitos(request.form.get("numero_contrato", ""))
    produto = request.form.get("produto", "").strip().upper()

    if not (1 <= len(cnpj) <= 14 and cnpj.isalnum()):
        raise ValueError("Confira o CNPJ/CPF da empresa.")
    if not nome or len(nome) > 26 or not (1 <= len(numero_contrato) <= 10) or produto not in PRODUTOS:
        raise ValueError("Confira o nome, o contrato e o produto da empresa.")

    duplicado = PedidoTicketContrato.query.filter_by(
        cnpj=cnpj, numero_contrato=numero_contrato, produto=produto
    )
    if contrato:
        duplicado = duplicado.filter(PedidoTicketContrato.id != contrato.id)
        identidade_mudou = (
            cnpj != contrato.cnpj
            or numero_contrato != contrato.numero_contrato
            or produto != contrato.produto
        )
        if identidade_mudou and PedidoTicketEmpresa.query.filter_by(contrato_id=contrato.id).first():
            raise ValueError("Este contrato já possui pedidos vinculados. Cadastre um novo contrato para preservar o histórico.")
        if cnpj != contrato.cnpj and PedidoTicketUnidadeEntrega.query.filter_by(cnpj=contrato.cnpj).first():
            raise ValueError("Não altere o CNPJ enquanto houver unidades vinculadas a ele.")
    if duplicado.first():
        raise ValueError("Este contrato e produto já estão cadastrados para esta empresa.")

    return {
        "cnpj": cnpj,
        "nome_empresa": nome,
        "numero_contrato": numero_contrato,
        "produto": produto,
    }


@pedido_tiquete_bp.route("/contratos", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_contrato():
    _exigir_feature_ativa()
    try:
        db.session.add(PedidoTicketContrato(**_dados_contrato_form()))
        db.session.commit()
        flash("Contrato permanente cadastrado. Ele poderá ser reutilizado em novos pedidos.", "success")
    except (ValueError, TypeError) as erro:
        db.session.rollback()
        flash(str(erro) or "Confira os dados do contrato.", "danger")
    except IntegrityError:
        db.session.rollback()
        flash("Este contrato e produto já estão cadastrados para esta empresa.", "warning")
    return redirect(url_for("pedido_tiquete.index", aba="empresas"))


@pedido_tiquete_bp.route("/contratos/<int:contrato_id>/editar", methods=["GET", "POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def editar_contrato(contrato_id):
    _exigir_feature_ativa()
    contrato = db.session.get(PedidoTicketContrato, contrato_id)
    if not contrato:
        abort(404)
    if request.method == "GET":
        return redirect(url_for("pedido_tiquete.index", aba="empresas", editar_contrato=contrato.id))
    try:
        for campo, valor in _dados_contrato_form(contrato).items():
            setattr(contrato, campo, valor)
        db.session.commit()
        flash("Cadastro permanente do contrato atualizado.", "success")
    except (ValueError, TypeError) as erro:
        db.session.rollback()
        flash(str(erro) or "Confira os dados do contrato.", "danger")
    except IntegrityError:
        db.session.rollback()
        flash("Este contrato e produto já estão cadastrados para esta empresa.", "warning")
    return redirect(url_for("pedido_tiquete.index", aba="empresas"))


@pedido_tiquete_bp.route("/contratos/<int:contrato_id>/status", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def alternar_status_contrato(contrato_id):
    _exigir_feature_ativa()
    contrato = db.session.get(PedidoTicketContrato, contrato_id)
    if not contrato:
        abort(404)
    contrato.ativo = not contrato.ativo
    db.session.commit()
    flash("Contrato permanente ativado." if contrato.ativo else "Contrato permanente inativado.", "success")
    return redirect(url_for("pedido_tiquete.index", aba="empresas"))


@pedido_tiquete_bp.route("/empresas", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_empresa():
    """Cria um pedido associado a um contrato permanente já cadastrado."""
    _exigir_feature_ativa()
    try:
        contrato_id = request.form.get("contrato_id", type=int)
        contrato = db.session.get(PedidoTicketContrato, contrato_id) if contrato_id else None
        if not contrato or not contrato.ativo:
            raise ValueError("Selecione um contrato permanente ativo.")
        data_credito = _data_form("data_credito")
        data_competencia_inicio = _data_form("data_competencia_inicio")
        data_competencia_fim = _data_form("data_competencia_fim")
        if data_competencia_fim < data_competencia_inicio:
            raise ValueError("A data final da competência deve ser igual ou posterior à data inicial.")
        duplicado = PedidoTicketEmpresa.query.filter_by(
            contrato_id=contrato.id, data_credito=data_credito
        ).first()
        if duplicado:
            raise ValueError("Este contrato já possui um pedido para essa data de crédito.")

        prazo_dias = 7 if PedidoTicketEmpresa.query.count() == 0 else 3
        if data_credito < _somar_dias_uteis(date.today(), prazo_dias):
            raise ValueError(f"A data de crédito deve respeitar o prazo mínimo de {prazo_dias} dias úteis.")

        empresa = PedidoTicketEmpresa(
            contrato_id=contrato.id,
            numero_pedido=_proximo_numero_pedido(),
            cnpj=contrato.cnpj,
            nome_empresa=contrato.nome_empresa,
            numero_contrato=contrato.numero_contrato,
            produto=contrato.produto,
            data_credito=data_credito,
            data_competencia_inicio=data_competencia_inicio,
            data_competencia_fim=data_competencia_fim,
            ativo=True,
        )
        db.session.add(empresa)
        db.session.commit()
        flash(f"Pedido {empresa.numero_pedido} criado para o contrato. Agora inclua os beneficiários na aba Novo pedido.", "success")
    except (ValueError, TypeError) as erro:
        db.session.rollback()
        flash(str(erro) or "Confira o contrato e a data de crédito.", "danger")
    except IntegrityError:
        db.session.rollback()
        flash("Já existe um pedido para este contrato e data de crédito.", "warning")
    return redirect(url_for("pedido_tiquete.index", aba="empresas"))


@pedido_tiquete_bp.route("/empresas/<int:empresa_id>/editar", methods=["GET", "POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def editar_empresa(empresa_id):
    """Edita a data de crédito/situação de um pedido, preservando o contrato."""
    _exigir_feature_ativa()
    empresa = db.session.get(PedidoTicketEmpresa, empresa_id)
    if not empresa:
        abort(404)
    if request.method == "GET":
        return redirect(url_for("pedido_tiquete.index", aba="empresas", editar_empresa=empresa.id))
    try:
        data_credito = _data_form("data_credito")
        data_competencia_inicio = _data_form_opcional("data_competencia_inicio")
        data_competencia_fim = _data_form_opcional("data_competencia_fim")
        if (data_competencia_inicio is None) != (data_competencia_fim is None):
            raise ValueError("Informe as duas datas do período de competência.")
        if data_competencia_inicio and data_competencia_fim < data_competencia_inicio:
            raise ValueError("A data final da competência deve ser igual ou posterior à data inicial.")
        beneficiarios_vinculados = PedidoTicketBeneficiario.query.filter_by(
            numero_pedido=empresa.numero_pedido
        ).first()
        competencia_alterada = (
            data_competencia_inicio != empresa.data_competencia_inicio
            or data_competencia_fim != empresa.data_competencia_fim
        )
        if (data_credito != empresa.data_credito or competencia_alterada) and beneficiarios_vinculados:
            raise ValueError("As datas do pedido não podem ser alteradas após incluir beneficiários.")
        if data_credito != empresa.data_credito:
            outros_pedidos = PedidoTicketEmpresa.query.filter(PedidoTicketEmpresa.id != empresa.id).count()
            prazo_dias = 7 if outros_pedidos == 0 else 3
            if data_credito < _somar_dias_uteis(date.today(), prazo_dias):
                raise ValueError(f"A data de crédito deve respeitar o prazo mínimo de {prazo_dias} dias úteis.")
        empresa.data_credito = data_credito
        empresa.data_competencia_inicio = data_competencia_inicio
        empresa.data_competencia_fim = data_competencia_fim
        empresa.ativo = request.form.get("ativo") == "on"
        db.session.commit()
        flash("Pedido atualizado; o contrato permanente foi mantido.", "success")
    except (ValueError, TypeError) as erro:
        db.session.rollback()
        flash(str(erro) or "Confira a data de crédito.", "danger")
    return redirect(url_for("pedido_tiquete.index", aba="empresas"))


@pedido_tiquete_bp.route("/empresas/<int:empresa_id>/status", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def alternar_status_empresa(empresa_id):
    _exigir_feature_ativa()
    empresa = db.session.get(PedidoTicketEmpresa, empresa_id)
    if not empresa:
        abort(404)
    empresa.ativo = not empresa.ativo
    db.session.commit()
    flash("Pedido ativado." if empresa.ativo else "Pedido inativado.", "success")
    return redirect(url_for("pedido_tiquete.index", aba="empresas"))


def _dados_unidade_form(unidade=None):
    empresa_id = request.form.get("empresa_id", type=int)
    empresa = db.session.get(PedidoTicketContrato, empresa_id) if empresa_id else None
    dados = {campo: request.form.get(campo, "").strip() for campo in (
        "codigo_unidade", "nome_unidade", "tipo_logradouro", "logradouro", "numero",
        "complemento", "bairro", "estado", "cidade", "cep", "interlocutor", "cpf_interlocutor",
        "rg_interlocutor", "ddd", "telefone", "ramal",
    )}
    dados["estado"] = dados["estado"].upper()
    if not empresa or (not empresa.ativo and (unidade is None or empresa.cnpj != unidade.cnpj)):
        raise ValueError("Selecione uma empresa ou contrato ativo.")
    limites = {"codigo_unidade": 6, "nome_unidade": 26, "tipo_logradouro": 4, "logradouro": 50,
               "numero": 6, "complemento": 10, "bairro": 15, "cidade": 25, "cep": 8,
               "interlocutor": 50, "cpf_interlocutor": 11, "rg_interlocutor": 10, "ddd": 3,
               "telefone": 9, "ramal": 5}
    for campo, limite in limites.items():
        if len(dados[campo]) > limite:
            raise ValueError(f"O campo {campo} excede o limite da planilha.")
    obrigatorios = ("codigo_unidade", "nome_unidade", "tipo_logradouro", "logradouro", "numero", "bairro", "cidade", "cep", "interlocutor")
    if any(not dados[campo] for campo in obrigatorios):
        raise ValueError("Preencha os campos obrigatórios.")
    if not dados["codigo_unidade"].isalnum() or dados["estado"] not in ESTADOS or len(_digitos(dados["cep"])) != 8:
        raise ValueError("Confira o código da unidade, o estado e o CEP.")
    duplicada = PedidoTicketUnidadeEntrega.query.filter_by(cnpj=empresa.cnpj, codigo_unidade=dados["codigo_unidade"])
    if unidade:
        duplicada = duplicada.filter(PedidoTicketUnidadeEntrega.id != unidade.id)
    if duplicada.first():
        raise ValueError("Já existe uma unidade com esse código para a empresa.")
    for campo, tamanho in (("cpf_interlocutor", 11), ("ddd", 2)):
        if dados[campo] and len(_digitos(dados[campo])) != tamanho:
            raise ValueError(f"Confira o formato do campo {campo}.")
    if dados["telefone"] and len(_digitos(dados["telefone"])) not in (8, 9):
        raise ValueError("Confira o telefone do interlocutor.")
    dados["cnpj"] = empresa.cnpj
    dados["ativo"] = request.form.get("ativo") == "on" if unidade else True
    dados["cep"] = _digitos(dados["cep"])
    for campo in ("cpf_interlocutor", "ddd", "telefone", "rg_interlocutor", "ramal", "numero"):
        if dados[campo]:
            dados[campo] = _digitos(dados[campo])
    return dados


@pedido_tiquete_bp.route("/unidades", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_unidade():
    _exigir_feature_ativa()
    try:
        db.session.add(PedidoTicketUnidadeEntrega(**_dados_unidade_form()))
        db.session.commit()
        flash("Unidade de entrega cadastrada com sucesso.", "success")
    except (ValueError, TypeError):
        db.session.rollback()
        flash("Não foi possível cadastrar. Confira a empresa, os campos e a unicidade do código.", "danger")
    return redirect(url_for("pedido_tiquete.index", aba="unidades"))


@pedido_tiquete_bp.route("/unidades/<int:unidade_id>/editar", methods=["GET", "POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def editar_unidade(unidade_id):
    _exigir_feature_ativa()
    unidade = db.session.get(PedidoTicketUnidadeEntrega, unidade_id)
    if not unidade:
        abort(404)
    if request.method == "GET":
        return redirect(url_for("pedido_tiquete.index", aba="unidades", editar_unidade=unidade.id))
    try:
        dados = _dados_unidade_form(unidade)
        chave_mudou = (
            dados["cnpj"] != unidade.cnpj
            or dados["codigo_unidade"] != unidade.codigo_unidade
            or dados["nome_unidade"] != unidade.nome_unidade
        )
        referencia_antiga = f"{unidade.codigo_unidade} - {unidade.nome_unidade}"
        beneficiario_vinculado = PedidoTicketBeneficiario.query.filter_by(unidade_entrega=referencia_antiga).first()
        if unidade.ativo and not dados["ativo"] and beneficiario_vinculado:
            raise ValueError("Esta unidade está vinculada a beneficiários e não pode ser desativada.")
        if chave_mudou and beneficiario_vinculado:
            raise ValueError("Não altere empresa, código ou nome: há beneficiários vinculados a esta unidade.")
        for campo, valor in dados.items():
            setattr(unidade, campo, valor)
        db.session.commit()
        flash("Unidade de entrega atualizada com sucesso.", "success")
    except (ValueError, TypeError):
        db.session.rollback()
        flash("Não foi possível atualizar. Confira os dados, os vínculos e a unicidade do código.", "danger")
    return redirect(url_for("pedido_tiquete.index", aba="unidades"))


@pedido_tiquete_bp.route("/unidades/<int:unidade_id>/status", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def alternar_status_unidade(unidade_id):
    _exigir_feature_ativa()
    unidade = db.session.get(PedidoTicketUnidadeEntrega, unidade_id)
    if not unidade:
        abort(404)
    if unidade.ativo:
        referencia = f"{unidade.codigo_unidade} - {unidade.nome_unidade}"
        if PedidoTicketBeneficiario.query.filter_by(unidade_entrega=referencia).first():
            flash("Esta unidade está vinculada a beneficiários e não pode ser desativada.", "warning")
            return redirect(url_for("pedido_tiquete.index", aba="unidades"))
    unidade.ativo = not unidade.ativo
    db.session.commit()
    flash("Unidade ativada." if unidade.ativo else "Unidade desativada.", "success")
    return redirect(url_for("pedido_tiquete.index", aba="unidades"))


@pedido_tiquete_bp.route("/pedidos", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_pedido_rascunho():
    _exigir_feature_ativa()
    pedido = None
    try:
        empresa_id = request.form.get("empresa_id", type=int)
        unidade_id = request.form.get("unidade_id", type=int)
        empresa = db.session.get(PedidoTicketEmpresa, empresa_id) if empresa_id else None
        unidade = db.session.get(PedidoTicketUnidadeEntrega, unidade_id) if unidade_id else None
        if not empresa or not empresa.ativo:
            raise ValueError("Selecione uma empresa ou contrato ativo.")
        if not unidade or not unidade.ativo or unidade.cnpj != empresa.cnpj:
            raise ValueError("Selecione uma unidade ativa vinculada à empresa escolhida.")

        ids_texto = request.form.getlist("colaborador_ids")
        if not ids_texto:
            raise ValueError("Selecione ao menos um colaborador.")
        try:
            ids_recebidos = [int(item) for item in ids_texto]
        except (ValueError, TypeError):
            raise ValueError("A seleção de colaboradores contém um identificador inválido.")
        if len(ids_recebidos) != len(set(ids_recebidos)):
            raise ValueError("Há colaboradores repetidos na seleção.")
        if len(ids_recebidos) > LIMITE_BENEFICIARIOS_PEDIDO:
            raise ValueError(f"O modelo aceita no máximo {LIMITE_BENEFICIARIOS_PEDIDO} beneficiários por pedido.")

        colaboradores = Colaborador.query.join(Equipe).filter(
            Colaborador.id.in_(ids_recebidos),
            Colaborador.ativo.is_(True),
            Equipe.ativo.is_(True),
        ).all()
        if len(colaboradores) != len(ids_recebidos):
            raise ValueError("Um ou mais colaboradores não estão ativos ou não existem mais no cadastro.")

        registros_beneficio = PedidoTicketCadastroBeneficiario.query.filter(
            PedidoTicketCadastroBeneficiario.colaborador_id.in_(ids_recebidos),
            PedidoTicketCadastroBeneficiario.tipo_beneficio == empresa.produto,
            PedidoTicketCadastroBeneficiario.ativo.is_(True),
        ).all()
        cadastro_por_colaborador = {item.colaborador_id: item for item in registros_beneficio}
        if set(cadastro_por_colaborador) != set(ids_recebidos):
            raise ValueError(
                f"Todos os colaboradores selecionados precisam ter cadastro ativo para o benefício {empresa.produto}."
            )

        tabela_valor = None
        if any(item.tipo_calculo in CALCULOS_COM_DIARIA or item.tipo_calculo in CALCULOS_COM_CESTA for item in registros_beneficio):
            tabela_valor = PedidoTicketTabelaValor.query.filter_by(
                cnpj=empresa.cnpj,
                numero_contrato=empresa.numero_contrato,
                tipo_beneficio=empresa.produto,
                ativo=True,
            ).filter(
                PedidoTicketTabelaValor.data_inicio <= empresa.data_credito,
                or_(
                    PedidoTicketTabelaValor.data_fim.is_(None),
                    PedidoTicketTabelaValor.data_fim >= empresa.data_credito,
                ),
            ).order_by(PedidoTicketTabelaValor.data_inicio.desc()).first()

        pedido_id = request.form.get("pedido_id", type=int)
        rascunho_existente = False
        if pedido_id:
            pedido = db.session.get(PedidoTicketPedido, pedido_id)
            if not pedido or pedido.status != "rascunho":
                raise ValueError("O rascunho não existe ou não está mais aberto.")
            if pedido.numero_pedido != empresa.numero_pedido:
                raise ValueError("A empresa selecionada não pertence ao número deste rascunho.")
            rascunho_existente = True
        else:
            pedido = PedidoTicketPedido.query.filter_by(numero_pedido=empresa.numero_pedido).first()
            if pedido and pedido.status != "rascunho":
                raise ValueError("Este pedido já foi encerrado e não pode receber novos beneficiários.")
            rascunho_existente = pedido is not None

        ja_vinculados = PedidoTicketBeneficiario.query.filter_by(
            numero_pedido=empresa.numero_pedido
        ).with_entities(PedidoTicketBeneficiario.cpf).all()
        cpfs_existentes = {cpf for (cpf,) in ja_vinculados}
        novos_itens = []
        for colaborador in colaboradores:
            matricula = (colaborador.matricula or "").strip()
            cpf = _digitos(colaborador.cpf or "")
            nome = (colaborador.nome or "").strip()
            departamento = (colaborador.equipe.nome or "").strip()
            if not (1 <= len(matricula) <= 12 and matricula.isalnum()):
                raise ValueError(f"Corrija a matrícula de {nome or 'um colaborador'} no cadastro antes de continuar.")
            if len(cpf) != 11 or not (1 <= len(nome) <= 60):
                raise ValueError(f"Corrija CPF ou nome de {nome or 'um colaborador'} no cadastro antes de continuar.")
            if not departamento or len(departamento) > 50:
                raise ValueError(f"A equipe de {nome} precisa ter um nome de até 50 caracteres.")
            if cpf in cpfs_existentes:
                raise ValueError(f"{nome} já está incluído no pedido {empresa.numero_pedido}.")
            try:
                nascimento = date.fromisoformat(request.form.get(f"data_nascimento_{colaborador.id}", ""))
            except ValueError:
                raise ValueError(f"Informe a data de nascimento de {nome}.")
            if nascimento > date.today():
                raise ValueError(f"A data de nascimento de {nome} não pode estar no futuro.")
            cadastro_beneficio = cadastro_por_colaborador[colaborador.id]
            tipo_calculo = cadastro_beneficio.tipo_calculo
            if tipo_calculo not in FORMAS_CALCULO_IDS:
                raise ValueError(f"Configure a forma de cálculo do benefício de {nome} no Cadastro de Beneficiários.")

            usa_diaria = tipo_calculo in CALCULOS_COM_DIARIA
            usa_cesta = tipo_calculo in CALCULOS_COM_CESTA
            quantidade_diarias = 0
            valor_diaria = Decimal("0.00")
            valor_cesta = Decimal("0.00")
            valor_fixo_aplicado = Decimal("0.00")
            tabela_valor_id = None

            if tipo_calculo in CALCULOS_COM_FIXO:
                valor_fixo_aplicado = cadastro_beneficio.valor_fixo_mensal or Decimal("0.00")
                if valor_fixo_aplicado <= 0:
                    raise ValueError(f"Informe o valor fixo mensal individual de {nome} no Cadastro de Beneficiários.")
            if usa_diaria or usa_cesta:
                if not tabela_valor:
                    raise ValueError(
                        "Não há tabela de diária/cesta vigente para o contrato e benefício selecionados."
                    )
                tabela_valor_id = tabela_valor.id
                if usa_diaria:
                    valor_diaria = tabela_valor.valor_diaria
                    if valor_diaria <= 0:
                        raise ValueError(f"Cadastre um valor de diária positivo para {nome}.")
                    quantidade_texto = request.form.get(f"quantidade_diarias_{colaborador.id}", "").strip()
                    if not quantidade_texto.isdigit():
                        raise ValueError(f"Informe a quantidade de diárias de {nome}.")
                    quantidade_diarias = int(quantidade_texto)
                    if not 0 <= quantidade_diarias <= 31:
                        raise ValueError(f"A quantidade de diárias de {nome} deve estar entre 0 e 31.")
                if usa_cesta:
                    valor_cesta = tabela_valor.valor_cesta
                    if valor_cesta <= 0:
                        raise ValueError(f"Cadastre um valor de cesta positivo para {nome}.")

            valor_centavos = (
                valor_diaria * quantidade_diarias
                + valor_cesta
                + valor_fixo_aplicado
            ).quantize(Decimal("0.01"))
            if valor_centavos < 0 or valor_centavos > Decimal("9999999999.99"):
                raise ValueError(f"O valor mensal calculado para {nome} precisa estar dentro do limite.")

            parcelas_texto = request.form.get(f"numero_parcelas_{colaborador.id}", "").strip()
            if parcelas_texto and not parcelas_texto.isdigit():
                raise ValueError(f"Confira o número de parcelas de {nome}.")
            parcelas = int(parcelas_texto) if parcelas_texto else None
            if parcelas is not None and parcelas < 1:
                raise ValueError(f"Confira o número de parcelas de {nome}.")
            novos_itens.append({
                "pedido_id": None,
                "colaborador_id": colaborador.id,
                "numero_pedido": empresa.numero_pedido,
                "matricula": matricula,
                "cpf": cpf,
                "nome": nome,
                "data_nascimento": nascimento,
                "departamento": departamento,
                "unidade_entrega": f"{unidade.codigo_unidade} - {unidade.nome_unidade}",
                "valor_mensal": valor_centavos,
                "tipo_calculo": tipo_calculo,
                "quantidade_diarias": quantidade_diarias,
                "valor_diaria": valor_diaria,
                "valor_cesta": valor_cesta,
                "valor_fixo_mensal_aplicado": valor_fixo_aplicado,
                "tabela_valor_id": tabela_valor_id,
                "contrato_produto": f"{empresa.numero_contrato} - {empresa.produto}",
                "numero_parcelas": parcelas,
            })

        if pedido:
            quantidade_atual = PedidoTicketBeneficiario.query.filter_by(pedido_id=pedido.id).count()
            if quantidade_atual + len(novos_itens) > LIMITE_BENEFICIARIOS_PEDIDO:
                raise ValueError(f"O pedido ultrapassaria o limite de {LIMITE_BENEFICIARIOS_PEDIDO} beneficiários do modelo.")
        else:
            pedido = PedidoTicketPedido(
                numero_pedido=empresa.numero_pedido,
                status="rascunho",
                criado_por_usuario_id=current_user.id,
            )
            db.session.add(pedido)
            db.session.flush()

        for dados in novos_itens:
            dados["pedido_id"] = pedido.id
            db.session.add(PedidoTicketBeneficiario(**dados))
        db.session.flush()
        itens = PedidoTicketBeneficiario.query.filter_by(pedido_id=pedido.id).all()
        pedido.quantidade_beneficiarios = len(itens)
        pedido.valor_total = sum((item.valor_mensal for item in itens), Decimal("0.00"))
        _registrar_evento(
            pedido.numero_pedido,
            "rascunho_atualizado" if rascunho_existente else "rascunho_criado",
            f"Rascunho {'atualizado' if rascunho_existente else 'criado'} com {pedido.quantidade_beneficiarios} beneficiário(s).",
            pedido=pedido,
            status_anterior="rascunho" if rascunho_existente else None,
            status_novo="rascunho",
            quantidade_beneficiarios=pedido.quantidade_beneficiarios,
            valor_total=pedido.valor_total,
        )
        db.session.commit()
        flash("Rascunho salvo. Confira colaboradores, quantidade e valor total antes da próxima etapa.", "success")
        return redirect(url_for("pedido_tiquete.index", aba="pedidos", ver_pedido=pedido.id))
    except (ValueError, TypeError, InvalidOperation) as erro:
        db.session.rollback()
        flash(str(erro) or "Não foi possível salvar o rascunho. Confira os dados selecionados.", "danger")
    except IntegrityError:
        db.session.rollback()
        flash("O pedido mudou durante o salvamento. Atualize a tela e tente novamente.", "danger")
    destino = {"aba": "novo_pedido"}
    if pedido and pedido.id:
        destino["pedido_id"] = pedido.id
    return redirect(url_for("pedido_tiquete.index", **destino))


@pedido_tiquete_bp.route("/cadastro-beneficiarios", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_cadastro_beneficiario():
    _exigir_feature_ativa()
    colaborador_id = request.form.get("colaborador_id", type=int)
    tipo_beneficio = request.form.get("tipo_beneficio", "").strip().upper()
    tipo_calculo = request.form.get("tipo_calculo", "").strip().upper()
    colaborador = db.session.get(Colaborador, colaborador_id) if colaborador_id else None
    if not colaborador or not colaborador.ativo:
        flash("Selecione um colaborador ativo do Cadastro de Colaboradores.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))
    if tipo_beneficio not in PRODUTOS:
        flash("Selecione um tipo de benefício válido.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))
    if tipo_calculo not in FORMAS_CALCULO_IDS:
        flash("Selecione a forma de cálculo do benefício.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))

    valor_fixo = None
    if tipo_calculo in CALCULOS_COM_FIXO:
        try:
            valor_fixo = _valor_monetario_form("valor_fixo_mensal", "valor fixo mensal")
            if valor_fixo <= 0:
                raise ValueError("O valor fixo mensal individual precisa ser maior que zero.")
        except ValueError as erro:
            flash(str(erro), "danger")
            return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))

    cadastro = PedidoTicketCadastroBeneficiario.query.filter_by(
        colaborador_id=colaborador.id,
        tipo_beneficio=tipo_beneficio,
    ).first()
    if cadastro:
        flash("Este colaborador já possui cadastro para esse benefício. Reative o existente se estiver inativo.", "warning")
        return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))

    db.session.add(PedidoTicketCadastroBeneficiario(
        colaborador_id=colaborador.id,
        tipo_beneficio=tipo_beneficio,
        tipo_calculo=tipo_calculo,
        valor_fixo_mensal=valor_fixo,
    ))
    try:
        db.session.commit()
        flash("Beneficiário cadastrado com a forma de cálculo.", "success")
    except IntegrityError:
        db.session.rollback()
        flash("O cadastro já existe. Atualize a página e confira a lista.", "warning")
    return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))


@pedido_tiquete_bp.route("/cadastro-beneficiarios/<int:cadastro_id>/calculo", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def atualizar_calculo_cadastro_beneficiario(cadastro_id):
    _exigir_feature_ativa()
    cadastro = db.session.get(PedidoTicketCadastroBeneficiario, cadastro_id)
    if not cadastro:
        abort(404)
    tipo_calculo = request.form.get("tipo_calculo", "").strip().upper()
    if tipo_calculo not in FORMAS_CALCULO_IDS:
        flash("Selecione uma forma de cálculo válida.", "danger")
        return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))

    valor_fixo = None
    if tipo_calculo in CALCULOS_COM_FIXO:
        try:
            valor_fixo = _valor_monetario_form("valor_fixo_mensal", "valor fixo mensal")
            if valor_fixo <= 0:
                raise ValueError("O valor fixo mensal individual precisa ser maior que zero.")
        except ValueError as erro:
            flash(str(erro), "danger")
            return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))

    cadastro.tipo_calculo = tipo_calculo
    cadastro.valor_fixo_mensal = valor_fixo
    db.session.commit()
    flash("Forma de cálculo do beneficiário atualizada.", "success")
    return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))


@pedido_tiquete_bp.route("/cadastro-beneficiarios/<int:cadastro_id>/status", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def alternar_status_cadastro_beneficiario(cadastro_id):
    _exigir_feature_ativa()
    cadastro = db.session.get(PedidoTicketCadastroBeneficiario, cadastro_id)
    if not cadastro:
        abort(404)
    cadastro.ativo = not cadastro.ativo
    db.session.commit()
    flash("Cadastro de benefício ativado." if cadastro.ativo else "Cadastro de benefício inativado.", "success")
    return redirect(url_for("pedido_tiquete.index", aba="cadastro_beneficiarios"))


@pedido_tiquete_bp.route("/valores", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_tabela_valor():
    _exigir_feature_ativa()
    try:
        chave = request.form.get("contrato_produto", "")
        partes = chave.split("|")
        if len(partes) != 3:
            raise ValueError("Selecione um contrato e produto válidos.")
        cnpj, numero_contrato, tipo_beneficio = partes
        if tipo_beneficio not in PRODUTOS:
            raise ValueError("Selecione um tipo de benefício válido.")
        contrato = PedidoTicketContrato.query.filter_by(
            cnpj=cnpj,
            numero_contrato=numero_contrato,
            produto=tipo_beneficio,
            ativo=True,
        ).first()
        if not contrato:
            raise ValueError("O contrato selecionado não está ativo.")

        data_inicio = date.fromisoformat(request.form.get("data_inicio", ""))
        fim_texto = request.form.get("data_fim", "").strip()
        data_fim = date.fromisoformat(fim_texto) if fim_texto else None
        if data_fim and data_fim < data_inicio:
            raise ValueError("A data final da vigência não pode ser anterior à data inicial.")
        valor_diaria = _valor_monetario_form("valor_diaria", "valor da diária")
        valor_cesta = _valor_monetario_form("valor_cesta", "valor da cesta")
        if valor_diaria == 0 and valor_cesta == 0:
            raise ValueError("Informe ao menos um valor positivo: diária ou cesta.")

        fim_intervalo = data_fim or date.max
        sobreposicoes = PedidoTicketTabelaValor.query.filter_by(
            cnpj=cnpj,
            numero_contrato=numero_contrato,
            tipo_beneficio=tipo_beneficio,
            ativo=True,
        ).filter(
            PedidoTicketTabelaValor.data_inicio <= fim_intervalo,
            or_(
                PedidoTicketTabelaValor.data_fim.is_(None),
                PedidoTicketTabelaValor.data_fim >= data_inicio,
            ),
        ).all()
        for tabela_existente in sobreposicoes:
            if tabela_existente.data_inicio >= data_inicio:
                raise ValueError("A vigência se sobrepõe a um valor já cadastrado. Confira as datas ou inative a tabela anterior.")
            if tabela_existente.data_fim is None:
                tabela_existente.data_fim = data_inicio - timedelta(days=1)
            else:
                raise ValueError("A vigência se sobrepõe a um valor já cadastrado. Confira as datas da tabela anterior.")

        db.session.add(PedidoTicketTabelaValor(
            cnpj=cnpj,
            numero_contrato=numero_contrato,
            tipo_beneficio=tipo_beneficio,
            data_inicio=data_inicio,
            data_fim=data_fim,
            valor_diaria=valor_diaria,
            valor_cesta=valor_cesta,
            criado_por_usuario_id=current_user.id,
        ))
        db.session.commit()
        flash("Tabela de valores cadastrada com vigência.", "success")
    except (ValueError, TypeError, InvalidOperation) as erro:
        db.session.rollback()
        flash(str(erro) or "Confira os valores e o período informado.", "danger")
    except IntegrityError:
        db.session.rollback()
        flash("Já existe uma tabela com estes dados e data inicial.", "warning")
    return redirect(url_for("pedido_tiquete.index", aba="valores"))


@pedido_tiquete_bp.route("/valores/<int:tabela_id>/status", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "editar")
def alternar_status_tabela_valor(tabela_id):
    _exigir_feature_ativa()
    tabela = db.session.get(PedidoTicketTabelaValor, tabela_id)
    if not tabela:
        abort(404)
    if not tabela.ativo:
        sobreposicao = PedidoTicketTabelaValor.query.filter(
            PedidoTicketTabelaValor.id != tabela.id,
            PedidoTicketTabelaValor.cnpj == tabela.cnpj,
            PedidoTicketTabelaValor.numero_contrato == tabela.numero_contrato,
            PedidoTicketTabelaValor.tipo_beneficio == tabela.tipo_beneficio,
            PedidoTicketTabelaValor.ativo.is_(True),
            PedidoTicketTabelaValor.data_inicio <= (tabela.data_fim or date.max),
            or_(
                PedidoTicketTabelaValor.data_fim.is_(None),
                PedidoTicketTabelaValor.data_fim >= tabela.data_inicio,
            ),
        ).first()
        if sobreposicao:
            flash("Não é possível ativar: existe outra tabela ativa com vigência sobreposta.", "warning")
            return redirect(url_for("pedido_tiquete.index", aba="valores"))
    tabela.ativo = not tabela.ativo
    db.session.commit()
    flash("Tabela de valores ativada." if tabela.ativo else "Tabela de valores inativada.", "success")
    return redirect(url_for("pedido_tiquete.index", aba="valores"))


@pedido_tiquete_bp.route("/beneficiarios", methods=["POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "criar")
def criar_beneficiario():
    _exigir_feature_ativa()
    flash("Os beneficiários agora são selecionados do cadastro de colaboradores na aba Novo Pedido.", "warning")
    return redirect(url_for("pedido_tiquete.index", aba="novo_pedido"))

@pedido_tiquete_bp.route("/pedidos/<int:pedido_id>/historico", methods=["GET", "POST"])
@module_permission_required("departamento_pessoal", "pedido_tiquete", "visualizar")
def historico_pedido(pedido_id):
    _exigir_feature_ativa()
    pedido = db.session.get(PedidoTicketPedido, pedido_id)
    if not pedido:
        abort(404)
    if request.method == "POST":
        if not _pode("editar"):
            abort(403)
        status_novo = request.form.get("status", "").strip().lower()
        protocolo = request.form.get("protocolo", "").strip() or None
        descricao = request.form.get("descricao", "").strip()
        if status_novo not in TRANSICOES_HISTORICO.get(pedido.status, set()):
            flash("A atualização não é permitida a partir do status atual do pedido.", "warning")
        elif status_novo == "rascunho" and request.form.get("portal_sem_processamento") != "sim":
            flash("Para reabrir o envio, confirme que o pedido não foi processado no Portal Ticket.", "warning")
        elif len(descricao) > 255 or (protocolo and len(protocolo) > 100):
            flash("Confira a descrição (até 255 caracteres) e o protocolo (até 100 caracteres).", "danger")
        else:
            status_anterior = pedido.status
            pedido.status = status_novo
            _registrar_evento(
                pedido.numero_pedido,
                "retorno_portal" if status_novo != "cancelado" else "pedido_cancelado",
                descricao or f"Status atualizado manualmente para {status_novo}.",
                pedido=pedido,
                status_anterior=status_anterior,
                status_novo=status_novo,
                protocolo=protocolo,
                quantidade_beneficiarios=pedido.quantidade_beneficiarios,
                valor_total=pedido.valor_total,
            )
            db.session.commit()
            flash("Histórico do pedido atualizado.", "success")
        return redirect(url_for("pedido_tiquete.historico_pedido", pedido_id=pedido_id))
    tipo_filtro = request.args.get("tipo", "").strip()[:30]
    status_filtro = request.args.get("status", "").strip()[:20]
    consulta = PedidoTicketEvento.query.filter_by(pedido_id=pedido.id)
    if tipo_filtro:
        consulta = consulta.filter_by(tipo=tipo_filtro)
    if status_filtro:
        consulta = consulta.filter(
            (PedidoTicketEvento.status_anterior == status_filtro)
            | (PedidoTicketEvento.status_novo == status_filtro)
        )
    eventos = consulta.order_by(
        PedidoTicketEvento.criado_em.desc(), PedidoTicketEvento.id.desc()
    ).limit(200).all()
    return render_template(
        "departamento_pessoal/pedido_tiquete/historico.html",
        pedido=pedido,
        eventos=eventos,
        pode_editar=_pode("editar"),
        status_opcoes=TRANSICOES_HISTORICO.get(pedido.status, set()),
        tipo_filtro=tipo_filtro,
        status_filtro=status_filtro,
    )
