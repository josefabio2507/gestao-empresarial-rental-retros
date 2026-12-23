from flask import Blueprint, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm.attributes import set_committed_value

from app.decorators import module_permission_required
from app.models import OperacaoAbastecimento, OperacaoAbastecimentoCustoExtra, OperacaoMultaTransito, OperacaoVeiculoEquipamento, OperacaoVeiculoResponsavel
from app.services.logs_service import registrar_log
from app.services.operacao_central_custos_service import (
    STATUS_CENTRAL_CUSTOS,
    buscar_veiculos_central_custos,
    periodo_filtros,
    relatorio_custos_ativos,
    relatorio_custos_veiculo,
)
from app.services.operacao_central_custos_excel_service import gerar_excel_custos_ativos, nome_excel_custos_ativos
from app.services.operacao_central_custos_pdf_service import gerar_pdf_consolidado, gerar_pdf_descritivo, nome_pdf
from app.services.operacao_abastecimento_service import (
    CATEGORIAS_CUSTO_EXTRA,
    TIPOS_COMBUSTIVEL,
    buscar_abastecimento_usuario,
    cancelar_custo_extra_abastecimento,
    colaborador_do_usuario,
    data_padrao_form,
    excluir_abastecimento,
    listar_abastecimentos_veiculo_usuario,
    listar_abastecimentos_usuario,
    listar_veiculos_abastecimento_usuario,
    salvar_abastecimento,
    vinculo_ativo_veiculo,
    vinculo_ativo_usuario_veiculo,
)
from app.services.permissoes_service import usuario_eh_administrador
from app.services.operacao_impostos_taxas_service import (
    PARCELAS_IMPOSTO_TAXA,
    TIPOS_IMPOSTO_TAXA,
    buscar_imposto_taxa,
    listar_impostos_taxas,
    salvar_impostos_taxas,
    veiculos_para_impostos_taxas,
)
from app.services.operacao_multa_financeiro_service import fornecedores_multas, gerar_titulos_multa, salvar_codigos_multa
from app.services.operacao_multas_transito_service import (
    CIDADES_MULTA,
    GRAVIDADES_MULTA,
    buscar_multa,
    colaboradores_para_indicacao,
    data_form,
    hora_form,
    listar_multas_transito,
    listar_motoristas_vinculados_multas,
    motorista_vinculado_na_data,
    salvar_multa_transito,
    salvar_boleto_multa,
    veiculos_para_multas,
)
from app.services.operacao_pool_service import (
    STATUS_DISPONIVEL,
    STATUS_EM_USO,
    STATUS_INDISPONIVEL,
    TIPOS_LEITURA,
    TIPOS_VEICULO,
    alterar_indisponibilidade_veiculo,
    buscar_colaboradores_ativos,
    buscar_centros_custo_ativos,
    buscar_equipes_ativas,
    buscar_por_id,
    buscar_veiculos_pool,
    corrigir_vinculo,
    leitura_final_anterior_sugerida,
    encerrar_vinculo,
    salvar_veiculo_equipamento,
    tipo_leitura_padrao_veiculo,
    vincular_responsavel,
)
from app.services.operacao_permissoes_service import (
    MODULO_ABASTECIMENTO,
    MODULO_CENTRAL_CUSTOS,
    MODULO_IMPOSTOS_TAXAS,
    MODULO_MULTAS_TRANSITO,
    MODULO_POOL_VEICULOS,
    MODULO_VEICULOS_EQUIPAMENTOS,
    permissoes_cards_gestao,
    usuario_tem_permissao_operacao,
)
from app.services.suprimentos_service import formatar_moeda_brl

operacao_bp = Blueprint("operacao", __name__)
STATUS_POOL = [STATUS_DISPONIVEL, STATUS_EM_USO, STATUS_INDISPONIVEL]


@operacao_bp.route("/")
@login_required
def index():
    """Ponto único do departamento Operação.

    O menu consolidado em /departamentos/operacao é a tela oficial; este
    endereço permanece como atalho compatível para links antigos.
    """
    return redirect(url_for("departamentos.detalhe_departamento", slug_departamento="operacao"))


@operacao_bp.route("/status")
@login_required
def status():
    return "Operação online."


@operacao_bp.route("/impostos-taxas")
@login_required
@module_permission_required("operacao", MODULO_IMPOSTOS_TAXAS, "visualizar")
def impostos_taxas():
    return render_template(
        "operacao/impostos_taxas.html",
        lancamentos=listar_impostos_taxas(),
        parcelas=dict(PARCELAS_IMPOSTO_TAXA),
        formatar_moeda_brl=formatar_moeda_brl,
    )


@operacao_bp.route("/impostos-taxas/novo", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_IMPOSTOS_TAXAS, "criar")
def novo_imposto_taxa():
    if request.method == "POST":
        sucesso, mensagem, lancamentos = salvar_impostos_taxas(request.form, current_user)
        if sucesso:
            registrar_log("operacao_impostos_taxas_criados", f"Impostos e taxas criados. Quantidade: {len(lancamentos)}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.impostos_taxas"))
        flash(mensagem, "danger")

    return render_template(
        "operacao/imposto_taxa_form.html",
        veiculos=veiculos_para_impostos_taxas(),
        tipos_custo=TIPOS_IMPOSTO_TAXA,
        parcelas=PARCELAS_IMPOSTO_TAXA,
        dados=request.form,
    )


@operacao_bp.route("/impostos-taxas/<int:lancamento_id>/ver")
@login_required
@module_permission_required("operacao", MODULO_IMPOSTOS_TAXAS, "visualizar")
def ver_imposto_taxa(lancamento_id):
    lancamento = buscar_imposto_taxa(lancamento_id)
    if not lancamento:
        flash("Imposto ou taxa nao encontrado.", "warning")
        return redirect(url_for("operacao.impostos_taxas"))

    return render_template(
        "operacao/imposto_taxa_detalhes.html",
        lancamento=lancamento,
        parcelas=dict(PARCELAS_IMPOSTO_TAXA),
        formatar_moeda_brl=formatar_moeda_brl,
    )

@operacao_bp.route("/central-custos")
@login_required
@module_permission_required("operacao", MODULO_CENTRAL_CUSTOS, "visualizar")
def central_custos():
    veiculos, status_filtro = buscar_veiculos_central_custos(request.args)
    return render_template(
        "operacao/central_custos.html",
        veiculos=veiculos,
        filtros=request.args,
        status_filtro=status_filtro,
        status_opcoes=STATUS_CENTRAL_CUSTOS,
    )


@operacao_bp.route("/central-custos/veiculos/<int:veiculo_id>")
@login_required
@module_permission_required("operacao", MODULO_CENTRAL_CUSTOS, "visualizar")
def central_custos_veiculo(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    if not veiculo:
        flash("Veiculo/equipamento nao encontrado.", "warning")
        return redirect(url_for("operacao.central_custos"))

    data_inicio, data_fim = periodo_filtros(request.args)
    dados_relatorio = relatorio_custos_veiculo(veiculo, data_inicio, data_fim)
    grupos, total_geral = dados_relatorio["grupos"], dados_relatorio["total_geral"]
    return render_template(
        "operacao/central_custos_veiculo.html",
        veiculo=veiculo,
        grupos=grupos,
        total_geral=total_geral,
        filtros=request.args,
        data_inicio=data_inicio,
        data_fim=data_fim,
        indicadores=dados_relatorio["indicadores"],
        formatar_moeda_brl=formatar_moeda_brl,
    )


@operacao_bp.route("/central-custos/veiculos/<int:veiculo_id>/relatorio.pdf")
@login_required
@module_permission_required("operacao", MODULO_CENTRAL_CUSTOS, "visualizar")
def relatorio_custos_veiculo_pdf(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    if not veiculo:
        flash("Veiculo/equipamento nao encontrado.", "warning")
        return redirect(url_for("operacao.central_custos"))
    data_inicio, data_fim = periodo_filtros(request.args)
    pdf = gerar_pdf_descritivo(relatorio_custos_veiculo(veiculo, data_inicio, data_fim), data_inicio, data_fim)
    registrar_log("operacao_central_custos_relatorio_veiculo", f"Relatorio de custos exportado. Veiculo: {veiculo.id}.")
    return send_file(pdf, mimetype="application/pdf", as_attachment=True, download_name=nome_pdf(f"custos_{veiculo.identificacao}"))


@operacao_bp.route("/central-custos/relatorio-geral.pdf")
@login_required
@module_permission_required("operacao", MODULO_CENTRAL_CUSTOS, "visualizar")
def relatorio_custos_geral_pdf():
    data_inicio, data_fim = periodo_filtros(request.args)
    pdf = gerar_pdf_consolidado(relatorio_custos_ativos(data_inicio, data_fim), data_inicio, data_fim)
    registrar_log("operacao_central_custos_relatorio_geral", "Relatorio geral de custos exportado.")
    return send_file(pdf, mimetype="application/pdf", as_attachment=True, download_name=nome_pdf("custos_geral_ativos"))

@operacao_bp.route("/central-custos/relatorio-geral.xlsx")
@login_required
@module_permission_required("operacao", MODULO_CENTRAL_CUSTOS, "visualizar")
def relatorio_custos_geral_excel():
    data_inicio, data_fim = periodo_filtros(request.args)
    arquivo = gerar_excel_custos_ativos(relatorio_custos_ativos(data_inicio, data_fim), data_inicio, data_fim)
    registrar_log("operacao_central_custos_relatorio_geral", "Relatorio geral de custos exportado em Excel.")
    return send_file(
        arquivo,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=nome_excel_custos_ativos(),
    )


@operacao_bp.route("/abastecimentos")
@login_required
@module_permission_required("operacao", MODULO_ABASTECIMENTO, "visualizar")
def abastecimentos():
    colaborador = colaborador_do_usuario(current_user)

    return render_template(
        "operacao/abastecimentos.html",
        colaborador=colaborador,
        veiculos=listar_veiculos_abastecimento_usuario(current_user),
        abastecimentos=listar_abastecimentos_usuario(current_user),
        pode_criar=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "criar"),
        pode_editar=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "editar"),
        pode_excluir=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "excluir"),
        formatar_moeda_brl=formatar_moeda_brl,
    )


@operacao_bp.route("/abastecimentos/veiculos/<int:veiculo_id>/novo", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_ABASTECIMENTO, "criar")
def novo_abastecimento(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    vinculo = vinculo_ativo_veiculo(veiculo_id)
    if not veiculo or not veiculo.ativo:
        flash("Veiculo/equipamento nao encontrado ou inativo.", "danger")
        return redirect(url_for("operacao.abastecimentos"))

    leitura_atual_form = ""
    if request.method == "POST":
        leitura_atual_form = request.form.get("leitura_atual", "")
        sucesso, mensagem, abastecimento = salvar_abastecimento(request.form, request.files, current_user, veiculo=veiculo)
        if sucesso:
            registrar_log("operacao_abastecimento_criado", f"Abastecimento registrado. ID: {abastecimento.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.abastecimentos"))
        flash(mensagem, "danger")

    return render_template(
        "operacao/abastecimento_form.html",
        abastecimento=None,
        veiculo=veiculo,
        vinculo=vinculo,
        colaborador=vinculo.colaborador if vinculo else None,
        equipe=(vinculo.equipe or vinculo.colaborador.equipe) if vinculo else None,
        tipo_leitura=(vinculo.tipo_leitura if vinculo else tipo_leitura_padrao_veiculo(veiculo)),
        colaboradores=buscar_colaboradores_ativos() if not vinculo else [],
        equipes=buscar_equipes_ativas() if not vinculo else [],
        colaborador_busca=request.form.get("colaborador_busca", ""),
        colaborador_id=request.form.get("colaborador_id", ""),
        equipe_busca=request.form.get("equipe_busca", ""),
        equipe_id=request.form.get("equipe_id", ""),
        tipos_combustivel=TIPOS_COMBUSTIVEL,
        categorias_custo_extra=CATEGORIAS_CUSTO_EXTRA,
        data_padrao=data_padrao_form(),
        leitura_atual_form=leitura_atual_form,
        historico_abastecimentos=listar_abastecimentos_veiculo_usuario(current_user, veiculo.id),
        pode_editar=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "editar"),
        pode_excluir=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "excluir"),
        modo="novo",
    )


@operacao_bp.route("/abastecimentos/<int:abastecimento_id>/ver")
@login_required
@module_permission_required("operacao", MODULO_ABASTECIMENTO, "visualizar")
def ver_abastecimento(abastecimento_id):
    abastecimento = buscar_por_id(OperacaoAbastecimento, abastecimento_id)
    if not abastecimento:
        flash("Abastecimento nao encontrado.", "warning")
        return redirect(url_for("operacao.central_custos"))

    return render_template(
        "operacao/abastecimento_detalhes.html",
        abastecimento=abastecimento,
        formatar_moeda_brl=formatar_moeda_brl,
        pode_editar_extra=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "editar"),
        pode_cancelar_extra=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "excluir"),
    )

@operacao_bp.route("/abastecimentos/<int:abastecimento_id>/editar", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_ABASTECIMENTO, "editar")
def editar_abastecimento(abastecimento_id):
    abastecimento = buscar_abastecimento_usuario(abastecimento_id, current_user)
    if not abastecimento:
        flash("Abastecimento nao encontrado para o usuario logado.", "warning")
        return redirect(url_for("operacao.abastecimentos"))

    vinculo = abastecimento.vinculo

    leitura_atual_form = format(abastecimento.leitura_atual, "f").replace(".", ",") if abastecimento.leitura_atual is not None else ""
    if request.method == "POST":
        leitura_atual_form = request.form.get("leitura_atual", "")
        sucesso, mensagem, abastecimento = salvar_abastecimento(
            request.form,
            request.files,
            current_user,
            abastecimento=abastecimento,
        )
        if sucesso:
            registrar_log("operacao_abastecimento_atualizado", f"Abastecimento atualizado. ID: {abastecimento.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.abastecimentos"))
        flash(mensagem, "danger")

    return render_template(
        "operacao/abastecimento_form.html",
        abastecimento=abastecimento,
        veiculo=abastecimento.veiculo,
        vinculo=vinculo,
        colaborador=abastecimento.colaborador,
        equipe=abastecimento.equipe,
        tipo_leitura=abastecimento.tipo_leitura,
        tipos_combustivel=TIPOS_COMBUSTIVEL,
        categorias_custo_extra=CATEGORIAS_CUSTO_EXTRA,
        data_padrao=abastecimento.data_abastecimento.isoformat(),
        leitura_atual_form=leitura_atual_form,
        historico_abastecimentos=listar_abastecimentos_veiculo_usuario(current_user, abastecimento.veiculo_id),
        pode_editar=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "editar"),
        pode_excluir=usuario_tem_permissao_operacao(current_user, MODULO_ABASTECIMENTO, "excluir"),
        modo="editar",
    )


@operacao_bp.route("/abastecimentos/<int:abastecimento_id>/excluir", methods=["POST"])
@login_required
@module_permission_required("operacao", MODULO_ABASTECIMENTO, "excluir")
def excluir_abastecimento_route(abastecimento_id):
    abastecimento = buscar_abastecimento_usuario(abastecimento_id, current_user)
    if not abastecimento:
        flash("Abastecimento nao encontrado para o usuario logado.", "warning")
        return redirect(url_for("operacao.abastecimentos"))

    excluir_abastecimento(abastecimento)
    registrar_log("operacao_abastecimento_excluido", f"Abastecimento excluido. ID: {abastecimento_id}.")
    flash("Abastecimento excluido com sucesso.", "success")
    return redirect(url_for("operacao.abastecimentos"))


@operacao_bp.route("/abastecimentos/custos-extras/<int:custo_extra_id>/cancelar", methods=["POST"])
@login_required
@module_permission_required("operacao", MODULO_ABASTECIMENTO, "excluir")
def cancelar_custo_extra_abastecimento_route(custo_extra_id):
    custo = OperacaoAbastecimentoCustoExtra.query.get(custo_extra_id)
    if not custo:
        flash("Custo extra nao encontrado.", "warning")
        return redirect(url_for("operacao.abastecimentos"))

    abastecimento = buscar_abastecimento_usuario(custo.abastecimento_id, current_user)
    if not abastecimento:
        flash("Abastecimento nao encontrado para o usuario logado.", "danger")
        return redirect(url_for("operacao.abastecimentos"))

    sucesso, mensagem, custo = cancelar_custo_extra_abastecimento(custo_extra_id, current_user, request.form.get("motivo_cancelamento"))
    flash(mensagem, "success" if sucesso else "danger")
    return redirect(url_for("operacao.ver_abastecimento", abastecimento_id=abastecimento.id))

@operacao_bp.route("/multas-transito")
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "visualizar")
def multas_transito():
    return render_template(
        "operacao/multas_transito.html",
        multas=listar_multas_transito(request.args),
        filtros=request.args,
        motoristas_vinculados=listar_motoristas_vinculados_multas(),
        formatar_moeda_brl=formatar_moeda_brl,
    )


@operacao_bp.route("/multas-transito/nova", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "criar")
def nova_multa_transito():
    if request.method == "POST":
        sucesso, mensagem, multa = salvar_multa_transito(request.form, current_user)
        if sucesso:
            registrar_log("operacao_multa_transito_criada", f"Multa de transito criada. ID: {multa.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.cadastrar_boleto_multa", multa_id=multa.id))
        flash(mensagem, "danger")

    return render_template(
        "operacao/multa_transito_form.html",
        multa=None,
        veiculos=veiculos_para_multas(),
        colaboradores=colaboradores_para_indicacao(),
        cidades=CIDADES_MULTA,
        gravidades=GRAVIDADES_MULTA,
        dados=request.form,
    )


@operacao_bp.route("/multas-transito/<int:multa_id>/ver")
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "visualizar")
def ver_multa_transito(multa_id):
    multa = buscar_multa(multa_id)
    if not multa:
        flash("Multa de transito nao encontrada.", "warning")
        return redirect(url_for("operacao.multas_transito"))

    return render_template(
        "operacao/multa_transito_detalhes.html",
        multa=multa,
        cidades=dict(CIDADES_MULTA),
        gravidades=dict(GRAVIDADES_MULTA),
        formatar_moeda_brl=formatar_moeda_brl,
        fornecedores_multas=fornecedores_multas(),
        titulos_financeiros={v.numero_cobranca: v.titulo for v in multa.titulos_financeiros},
    )


@operacao_bp.route("/multas-transito/<int:multa_id>/boleto", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "criar")
def cadastrar_boleto_multa(multa_id):
    multa = buscar_multa(multa_id)
    if not multa:
        flash("Multa de transito nao encontrada.", "warning")
        return redirect(url_for("operacao.multas_transito"))

    if request.method == "POST":
        sucesso, mensagem = salvar_boleto_multa(request.form, multa)
        if sucesso:
            registrar_log("operacao_multa_transito_boleto_salvo", f"Boleto da multa salvo. ID: {multa.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.ver_multa_transito", multa_id=multa.id))
        flash(mensagem, "danger")

    return render_template(
        "operacao/multa_transito_boleto_form.html",
        multa=multa,
        dados=request.form,
        formatar_moeda_brl=formatar_moeda_brl,
    )


@operacao_bp.route("/multas-transito/<int:multa_id>/codigos-barras", methods=["POST"])
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "criar")
def salvar_codigos_barras_multa(multa_id):
    sucesso, mensagem = salvar_codigos_multa(multa_id, request.form)
    if sucesso:
        registrar_log("operacao_multa_codigos_barras_salvos", f"Códigos de barras da multa salvos. ID: {multa_id}.")
    flash(mensagem, "success" if sucesso else "warning")
    return redirect(url_for("operacao.ver_multa_transito", multa_id=multa_id))


@operacao_bp.route("/multas-transito/<int:multa_id>/enviar-financeiro", methods=["POST"])
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "criar")
def enviar_multa_financeiro(multa_id):
    sucesso, mensagem = gerar_titulos_multa(
        multa_id,
        request.form.getlist("numeros_cobranca", type=int),
        request.form.get("fornecedor_id", type=int),
        current_user,
    )
    if sucesso:
        registrar_log("operacao_multa_enviada_financeiro", f"Títulos da multa enviados. ID: {multa_id}.")
    flash(mensagem, "success" if sucesso else "warning")
    return redirect(url_for("operacao.ver_multa_transito", multa_id=multa_id))


@operacao_bp.route("/multas-transito/motorista-vinculado")
@login_required
@module_permission_required("operacao", MODULO_MULTAS_TRANSITO, "visualizar")
def motorista_vinculado_multa():
    data_infracao = data_form(request.args.get("data_infracao"))
    hora_infracao = hora_form(request.args.get("hora_infracao"))
    veiculo_id = request.args.get("veiculo_id", type=int)
    motorista = motorista_vinculado_na_data(veiculo_id, data_infracao, hora_infracao)
    return jsonify({"nome": motorista.nome if motorista else "Sem motorista vinculado na data"})

@operacao_bp.route("/pool-veiculos")
@login_required
@module_permission_required("operacao", MODULO_POOL_VEICULOS, "visualizar")
def pool():
    return render_template(
        "operacao/pool.html",
        veiculos=buscar_veiculos_pool(
            request.args.get("termo"),
            request.args.get("status"),
            request.args.get("tipo"),
        ),
        filtros=request.args,
        status_pool=STATUS_POOL,
        tipos_veiculo=TIPOS_VEICULO,
    )


@operacao_bp.route("/pool-veiculos/ativos/novo", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_VEICULOS_EQUIPAMENTOS, "criar")
def novo_veiculo():
    if request.method == "POST":
        sucesso, mensagem, veiculo = salvar_veiculo_equipamento(request.form)
        if sucesso:
            registrar_log("operacao_veiculo_criado", f"Veiculo/equipamento criado. ID: {veiculo.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.pool"))
        flash(mensagem, "danger")

    return render_template(
        "operacao/veiculo_form.html",
        veiculo=None,
        modo="novo",
        tipos_veiculo=TIPOS_VEICULO,
        centros_custo=buscar_centros_custo_ativos(),
    )


@operacao_bp.route("/pool-veiculos/ativos/<int:veiculo_id>/editar", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_VEICULOS_EQUIPAMENTOS, "editar")
def editar_veiculo(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    if not veiculo:
        flash("Veiculo/equipamento nao encontrado.", "warning")
        return redirect(url_for("operacao.pool"))

    if request.method == "POST":
        sucesso, mensagem, veiculo = salvar_veiculo_equipamento(request.form, veiculo)
        if sucesso:
            registrar_log("operacao_veiculo_atualizado", f"Veiculo/equipamento atualizado. ID: {veiculo.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.pool"))
        flash(mensagem, "danger")

    return render_template(
        "operacao/veiculo_form.html",
        veiculo=veiculo,
        modo="editar",
        tipos_veiculo=TIPOS_VEICULO,
        centros_custo=buscar_centros_custo_ativos(),
    )


@operacao_bp.route("/pool-veiculos/ativos/<int:veiculo_id>/vincular", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_POOL_VEICULOS, "editar")
def vincular_veiculo(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    if not veiculo:
        flash("Veiculo/equipamento nao encontrado.", "warning")
        return redirect(url_for("operacao.pool"))

    colaborador_logado = getattr(current_user, "colaborador", None)
    if not colaborador_logado or not colaborador_logado.ativo:
        flash("Usuario logado precisa estar vinculado a um colaborador ativo para assumir o ativo.", "danger")
        return redirect(url_for("operacao.pool"))

    tipo_leitura = tipo_leitura_padrao_veiculo(veiculo)
    leitura_inicial_form = ""
    observacoes_form = ""
    leitura_final_anterior = leitura_final_anterior_sugerida(veiculo)
    leitura_final_anterior_form = (
        format(leitura_final_anterior, "f").replace(".", ",")
        if leitura_final_anterior is not None
        else ""
    )

    if request.method == "POST":
        dados_vinculo = request.form.to_dict()
        leitura_inicial_form = request.form.get("leitura_inicial", "")
        observacoes_form = request.form.get("observacoes", "")
        dados_vinculo["colaborador_id"] = str(colaborador_logado.id)
        dados_vinculo["equipe_id"] = str(colaborador_logado.equipe_id)
        dados_vinculo["tipo_leitura"] = tipo_leitura
        if leitura_final_anterior is not None:
            dados_vinculo["leitura_final_anterior"] = leitura_final_anterior_form

        sucesso, mensagem, vinculo = vincular_responsavel(dados_vinculo, usuario=current_user, veiculo=veiculo)
        if sucesso:
            registrar_log("operacao_vinculo_criado", f"Vinculo operacional criado. ID: {vinculo.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.historico_veiculo", veiculo_id=veiculo.id))
        flash(mensagem, "danger")

    return render_template(
        "operacao/vinculo_form.html",
        veiculo=veiculo,
        colaborador=colaborador_logado,
        equipe=colaborador_logado.equipe,
        leitura_final_anterior=leitura_final_anterior_form,
        leitura_inicial_form=leitura_inicial_form,
        observacoes_form=observacoes_form,
        tipo_leitura=tipo_leitura,
    )


@operacao_bp.route("/pool-veiculos/vinculos/<int:vinculo_id>/encerrar", methods=["POST"])
@login_required
@module_permission_required("operacao", MODULO_POOL_VEICULOS, "editar")
def encerrar_vinculo_rota(vinculo_id):
    vinculo = buscar_por_id(OperacaoVeiculoResponsavel, vinculo_id)
    sucesso, mensagem = encerrar_vinculo(vinculo, request.form, usuario=current_user)
    if sucesso:
        registrar_log("operacao_vinculo_encerrado", f"Vinculo operacional encerrado. ID: {vinculo.id}.")
    flash(mensagem, "success" if sucesso else "danger")
    return redirect(url_for("operacao.historico_veiculo", veiculo_id=vinculo.veiculo_id if vinculo else 0))


@operacao_bp.route("/pool-veiculos/vinculos/<int:vinculo_id>/corrigir", methods=["GET", "POST"])
@login_required
@module_permission_required("operacao", MODULO_POOL_VEICULOS, "excluir")
def corrigir_vinculo_rota(vinculo_id):
    vinculo = buscar_por_id(OperacaoVeiculoResponsavel, vinculo_id)
    if not vinculo:
        flash("Vinculo nao encontrado.", "warning")
        return redirect(url_for("operacao.pool"))
    if not current_user.is_admin:
        flash("Correcao de vinculo restrita ao Administrador.", "danger")
        return redirect(url_for("main.acesso_negado"))

    if request.method == "POST":
        sucesso, mensagem, _ = corrigir_vinculo(vinculo, request.form, usuario=current_user)
        if sucesso:
            registrar_log("operacao_vinculo_corrigido", f"Vinculo operacional corrigido. ID: {vinculo.id}.")
            flash(mensagem, "success")
            return redirect(url_for("operacao.historico_veiculo", veiculo_id=vinculo.veiculo_id))
        flash(mensagem, "danger")

    return render_template(
        "operacao/correcao_vinculo.html",
        vinculo=vinculo,
        equipes=buscar_equipes_ativas(),
        tipos_leitura=TIPOS_LEITURA,
    )


@operacao_bp.route("/pool-veiculos/ativos/<int:veiculo_id>/indisponibilidade", methods=["POST"])
@login_required
@module_permission_required("operacao", MODULO_POOL_VEICULOS, "excluir")
def indisponibilidade_veiculo(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    indisponivel = request.form.get("acao") != "disponibilizar"
    sucesso, mensagem = alterar_indisponibilidade_veiculo(
        veiculo,
        indisponivel=indisponivel,
        motivo=request.form.get("motivo_indisponibilidade"),
    )
    if sucesso:
        registrar_log("operacao_veiculo_indisponibilidade", f"Status operacional alterado. ID: {veiculo.id}.")
    flash(mensagem, "success" if sucesso else "danger")
    return redirect(url_for("operacao.pool"))


@operacao_bp.route("/pool-veiculos/ativos/<int:veiculo_id>/historico")
@login_required
@module_permission_required("operacao", MODULO_POOL_VEICULOS, "visualizar")
def historico_veiculo(veiculo_id):
    veiculo = buscar_por_id(OperacaoVeiculoEquipamento, veiculo_id)
    if not veiculo:
        flash("Veiculo/equipamento nao encontrado.", "warning")
        return redirect(url_for("operacao.pool"))

    abastecimentos = (
        OperacaoAbastecimento.query
        .filter_by(veiculo_id=veiculo.id)
        .order_by(OperacaoAbastecimento.data_abastecimento.desc(), OperacaoAbastecimento.id.desc())
        .all()
    )
    set_committed_value(veiculo, "abastecimentos", abastecimentos)

    return render_template("operacao/historico.html", veiculo=veiculo)
