from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import OperacaoMultaTituloPagar, OperacaoMultaTransito, SuprimentosFornecedor
from app.services.financeiro_contas_pagar_service import normalizar_codigo_barras, salvar_titulo


def fornecedores_multas():
    return SuprimentosFornecedor.query.filter_by(ativo=True).order_by(SuprimentosFornecedor.razao_social).all()


def dados_cobranca_multa(multa, numero):
    if numero == 1:
        return multa.valor_multa, multa.data_vencimento
    if numero == 2:
        return multa.valor_segunda_cobranca, multa.data_vencimento_segunda_cobranca
    return None, None


def gerar_titulos_multa(multa_id, numeros, fornecedor_id, usuario):
    multa = OperacaoMultaTransito.query.filter_by(id=multa_id).with_for_update().first()
    fornecedor = SuprimentosFornecedor.query.filter_by(id=fornecedor_id, ativo=True).first() if fornecedor_id else None
    if not multa:
        return False, "Multa não encontrada."
    if not fornecedor:
        return False, "Selecione o fornecedor ou órgão credor cadastrado."
    if not numeros or any(n not in (1, 2) for n in numeros):
        return False, "Selecione ao menos uma cobrança válida."
    existentes = {v.numero_cobranca for v in multa.titulos_financeiros}
    pendentes = sorted(set(numeros) - existentes)
    if not pendentes:
        return False, "As cobranças selecionadas já possuem títulos."
    for numero in pendentes:
        valor, vencimento = dados_cobranca_multa(multa, numero)
        if valor is None or valor <= 0 or not vencimento:
            return False, f"Informe valor positivo e vencimento da {numero}ª cobrança."

    placa = multa.veiculo.placa or multa.veiculo.identificacao
    try:
        for numero in pendentes:
            valor, vencimento = dados_cobranca_multa(multa, numero)
            descricao = (
                f"Multa de trânsito | {placa} | Auto {multa.numero_auto_infracao} | "
                f"{numero}ª cobrança | {multa.descricao_infracao} | "
                f"{multa.data_infracao.strftime('%d/%m/%Y')} {multa.hora_infracao.strftime('%H:%M')} | "
                f"{multa.local_infracao}, {multa.cidade}"
            )
            dados = {
                "fornecedor_id": str(fornecedor.id),
                "descricao": descricao[:220],
                "codigo_barras": (multa.codigo_barras_primeira_cobranca if numero == 1 else multa.codigo_barras_segunda_cobranca) or "",
                "numero_documento": f"{multa.numero_auto_infracao}/{numero}"[:80],
                "tipo_pagamento": "Faturado",
                "forma_pagamento": "Boleto",
                "data_vencimento": vencimento.isoformat(),
                "valor_original": f"{valor:.2f}".replace(".", ","),
                "status": "Aguardando conferencia",
                "parcela_numero": "1",
                "total_parcelas": "1",
                "observacoes": descricao + "\nConferir se a cobrança é alternativa à outra antes de pagar.",
            }
            sucesso, mensagem, titulo = salvar_titulo(dados, usuario=usuario, commit=False)
            if not sucesso:
                db.session.rollback()
                return False, mensagem
            titulo.sub_centro_custo_veiculo_id = multa.veiculo_id
            db.session.add(OperacaoMultaTituloPagar(multa_id=multa.id, numero_cobranca=numero, titulo_id=titulo.id))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return False, "Não foi possível vincular os títulos. Confira se a cobrança já foi enviada."
    return True, f"{len(pendentes)} título(s) enviado(s) ao Financeiro para conferência."


def salvar_codigos_multa(multa_id, dados):
    multa = OperacaoMultaTransito.query.filter_by(id=multa_id).with_for_update().first()
    if not multa:
        return False, "Multa não encontrada."
    try:
        codigos = {
            1: normalizar_codigo_barras(dados.get("codigo_barras_primeira_cobranca")),
            2: normalizar_codigo_barras(dados.get("codigo_barras_segunda_cobranca")),
        }
        for vinculo in multa.titulos_financeiros:
            titulo = vinculo.titulo
            codigo = codigos[vinculo.numero_cobranca]
            if titulo.codigo_barras != codigo and titulo.status in ("Pago", "Pago parcialmente", "Cancelado", "Estornado"):
                return False, f"O título #{titulo.id} já foi encerrado ou possui pagamento. O código não foi alterado."
        multa.codigo_barras_primeira_cobranca = codigos[1]
        multa.codigo_barras_segunda_cobranca = codigos[2]
        for vinculo in multa.titulos_financeiros:
            vinculo.titulo.codigo_barras = codigos[vinculo.numero_cobranca]
        db.session.commit()
    except ValueError as erro:
        db.session.rollback()
        return False, str(erro)
    except IntegrityError:
        db.session.rollback()
        return False, "Não foi possível salvar os códigos de barras."
    return True, "Códigos de barras salvos e sincronizados com os títulos vinculados."
