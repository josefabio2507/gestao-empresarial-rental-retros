from datetime import datetime
from decimal import Decimal, InvalidOperation
import re

from sqlalchemy import or_

from app.extensions import db
from app.models import (
    Colaborador,
    Equipe,
    FeriasColaborador,
    LinhaOnibus,
    ValeTransporteColaboradorLinha,
    ValeTransportePedido,
    ValeTransportePedidoItem,
)
from app.departamento_pessoal.vale_transporte.operadoras import (
    CITY_TRANSPORTES,
    codigo_operadora_por_nome,
)


TIPOS_PAGAMENTO = {
    "dinheiro": "Dinheiro",
    "cartao_transporte": "Cartão Transporte",
}

PERIODICIDADES_PAGAMENTO = {
    "mensal": "Mensal",
    "semanal": "Semanal",
}

STATUS_PEDIDO_RASCUNHO = "Rascunho"
STATUS_PEDIDO_GERADO = "Gerado"
STATUS_PEDIDO_CANCELADO = "Cancelado"

STATUS_PEDIDOS = {
    STATUS_PEDIDO_RASCUNHO: STATUS_PEDIDO_RASCUNHO,
    STATUS_PEDIDO_GERADO: STATUS_PEDIDO_GERADO,
    STATUS_PEDIDO_CANCELADO: STATUS_PEDIDO_CANCELADO,
}

FILTRO_TODOS = "todos"
CITY_APLICACOES = {
    "400": "Guarujá",
    "410": "Bertioga",
}


def normalizar_dados_city(empresa_transporte, city_aplicacao=None, city_design_cartao=None):
    if codigo_operadora_por_nome(empresa_transporte) != CITY_TRANSPORTES:
        return None, None

    aplicacao = str(city_aplicacao or "").strip()
    design = re.sub(r"\D", "", str(city_design_cartao or ""))
    return aplicacao or None, design or None


def formatar_moeda_brl(valor):
    if valor is None:
        return "R$ 0,00"

    valor_decimal = Decimal(valor).quantize(Decimal("0.01"))
    texto = f"{valor_decimal:,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def parse_decimal_brasileiro(valor):
    texto = (valor or "").strip()

    if not texto:
        raise ValueError("Valor da tarifa por dia é obrigatório.")

    texto = texto.replace("R$", "").replace(" ", "")

    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = texto.replace(",", ".")

    try:
        valor_decimal = Decimal(texto)
    except (InvalidOperation, ValueError):
        raise ValueError("Informe um valor de tarifa válido.")

    if valor_decimal <= 0:
        raise ValueError("O valor da tarifa deve ser maior que zero.")

    return valor_decimal.quantize(Decimal("0.01"))


def parse_decimal_brasileiro_nao_negativo(valor, nome_campo):
    texto = (valor or "").strip()

    if not texto:
        return Decimal("0.00")

    texto = texto.replace("R$", "").replace(" ", "")

    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = texto.replace(",", ".")

    try:
        valor_decimal = Decimal(texto)
    except (InvalidOperation, ValueError):
        raise ValueError(f"Informe um valor válido para {nome_campo}.")

    if valor_decimal < 0:
        raise ValueError(f"{nome_campo} não pode ser negativo.")

    return valor_decimal.quantize(Decimal("0.01"))


def formatar_data_brl(data):
    if not data:
        return "-"

    return data.strftime("%d/%m/%Y")


def converter_data_iso(data_texto, nome_campo):
    texto = (data_texto or "").strip()

    if not texto:
        raise ValueError(f"{nome_campo} é obrigatória.")

    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{nome_campo} inválida.")


def validar_competencia(competencia):
    competencia = (competencia or "").strip()

    if not competencia:
        raise ValueError("Competência é obrigatória.")

    if not re.match(r"^(0[1-9]|1[0-2])\.\d{4}$", competencia):
        raise ValueError("Competência deve estar no formato MM.AAAA. Exemplo: 05.2026.")

    return competencia


def converter_quantidade_dias(valor, nome_campo="Quantidade de dias"):
    try:
        quantidade = int(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{nome_campo} deve ser um número inteiro maior que zero.")

    if quantidade <= 0:
        raise ValueError(f"{nome_campo} deve ser maior que zero.")

    return quantidade


def buscar_linhas_onibus(filtro_texto=None):
    query = LinhaOnibus.query

    if filtro_texto:
        filtro = filtro_texto.strip()
        query = query.filter(
            or_(
                LinhaOnibus.nome.ilike(f"%{filtro}%"),
                LinhaOnibus.codigo.ilike(f"%{filtro}%"),
                LinhaOnibus.empresa_transporte.ilike(f"%{filtro}%"),
            )
        )

    return query.order_by(
        LinhaOnibus.nome.asc(),
        LinhaOnibus.empresa_transporte.asc(),
    ).all()


def buscar_linha_por_id(linha_id):
    return LinhaOnibus.query.get(linha_id)


def salvar_linha_onibus(
    linha,
    nome,
    codigo,
    empresa_transporte,
    valor_tarifa_dia,
    city_aplicacao=None,
):
    nome = (nome or "").strip()
    codigo = (codigo or "").strip()
    empresa_transporte = (empresa_transporte or "").strip()

    if not nome:
        return False, "Nome da linha é obrigatório."

    if not empresa_transporte:
        return False, "Empresa de transporte é obrigatória."

    aplicacao, _ = normalizar_dados_city(empresa_transporte, city_aplicacao)
    if codigo_operadora_por_nome(empresa_transporte) == CITY_TRANSPORTES:
        if aplicacao not in CITY_APLICACOES:
            return False, "Selecione a aplicação City Transportes da linha."

    try:
        valor_decimal = parse_decimal_brasileiro(valor_tarifa_dia)
    except ValueError as erro:
        return False, str(erro)

    if not linha:
        linha = LinhaOnibus()
        db.session.add(linha)

    linha.nome = nome
    linha.codigo = codigo
    linha.empresa_transporte = empresa_transporte
    linha.valor_tarifa_dia = valor_decimal
    linha.city_aplicacao = aplicacao

    db.session.commit()

    return True, "Linha de ônibus salva com sucesso."


def alternar_status_linha(linha):
    linha.ativo = not linha.ativo
    db.session.commit()

    if linha.ativo:
        return True, "Linha de ônibus reativada com sucesso."

    return True, "Linha de ônibus inativada com sucesso."


def listar_colaboradores_para_vinculo():
    return (
        Colaborador.query
        .filter(
            Colaborador.ativo.is_(True),
            Colaborador.vale_transporte_optante.is_(True),
        )
        .order_by(Colaborador.nome.asc())
        .all()
    )


def listar_colaboradores_para_filtro_pedido():
    return (
        Colaborador.query
        .order_by(Colaborador.nome.asc(), Colaborador.matricula.asc())
        .all()
    )


def listar_colaboradores_ativos_para_historico():
    return (
        Colaborador.query
        .filter(Colaborador.ativo.is_(True))
        .order_by(Colaborador.nome.asc(), Colaborador.matricula.asc())
        .all()
    )


def resolver_colaborador_ativo_para_historico(colaborador_texto=None, colaborador_id=None):
    colaborador_id = normalizar_id_opcional(colaborador_id, "Colaborador")
    texto = (colaborador_texto or "").strip()

    if colaborador_id:
        colaborador = Colaborador.query.filter_by(
            id=colaborador_id,
            ativo=True,
        ).first()
        if not colaborador:
            raise ValueError("Colaborador ativo não encontrado.")
        return colaborador

    if not texto:
        return None

    if " - " in texto:
        texto = texto.split(" - ", 1)[0].strip()

    colaborador = Colaborador.query.filter(
        Colaborador.ativo.is_(True),
        Colaborador.matricula == texto,
    ).first()
    if colaborador:
        return colaborador

    termo = texto.lower()
    colaboradores = listar_colaboradores_ativos_para_historico()
    exatos = [
        colaborador
        for colaborador in colaboradores
        if (colaborador.nome or "").strip().lower() == termo
    ]
    if len(exatos) == 1:
        return exatos[0]

    raise ValueError("Selecione um colaborador ativo disponível na lista.")


def buscar_historico_vale_transporte_colaborador(colaborador_id):
    return (
        ValeTransportePedidoItem.query
        .join(ValeTransportePedido)
        .filter(
            ValeTransportePedidoItem.colaborador_id == colaborador_id,
            ValeTransportePedidoItem.ativo.is_(True),
        )
        .order_by(
            ValeTransportePedido.criado_em.desc(),
            ValeTransportePedido.id.desc(),
            ValeTransportePedidoItem.id.asc(),
        )
        .all()
    )


def listar_linhas_ativas():
    return (
        LinhaOnibus.query
        .filter_by(ativo=True)
        .order_by(LinhaOnibus.nome.asc(), LinhaOnibus.empresa_transporte.asc())
        .all()
    )


def listar_equipes_ativas():
    return (
        Equipe.query
        .filter_by(ativo=True)
        .order_by(Equipe.nome.asc())
        .all()
    )


def listar_empresas_transporte_ativas():
    linhas = (
        LinhaOnibus.query
        .with_entities(LinhaOnibus.empresa_transporte)
        .filter_by(ativo=True)
        .order_by(LinhaOnibus.empresa_transporte.asc())
        .distinct()
        .all()
    )

    return [linha.empresa_transporte for linha in linhas if linha.empresa_transporte]


def buscar_colaborador_por_id(colaborador_id):
    try:
        colaborador_id = normalizar_id_opcional(colaborador_id, "Colaborador")
    except ValueError:
        return None

    return Colaborador.query.get(colaborador_id) if colaborador_id else None


def buscar_vinculo_por_id(vinculo_id):
    return ValeTransporteColaboradorLinha.query.get(vinculo_id)


def buscar_vinculos_colaborador(colaborador_id):
    return (
        ValeTransporteColaboradorLinha.query
        .join(LinhaOnibus)
        .filter(ValeTransporteColaboradorLinha.colaborador_id == colaborador_id)
        .order_by(
            ValeTransporteColaboradorLinha.ativo.desc(),
            LinhaOnibus.nome.asc(),
        )
        .all()
    )


def existe_vinculo_ativo(colaborador_id, linha_onibus_id, ignorar_vinculo_id=None):
    query = ValeTransporteColaboradorLinha.query.filter_by(
        colaborador_id=colaborador_id,
        linha_onibus_id=linha_onibus_id,
        ativo=True,
    )

    if ignorar_vinculo_id:
        query = query.filter(ValeTransporteColaboradorLinha.id != ignorar_vinculo_id)

    return query.first() is not None


def salvar_vinculo_colaborador_linha(
    colaborador,
    linha_onibus_id,
    tipo_pagamento,
    periodicidade_pagamento,
    city_design_cartao=None,
):
    if not colaborador:
        return False, "Colaborador não encontrado."

    if not colaborador.vale_transporte_optante:
        return False, "Este colaborador não está marcado como optante de Vale Transporte."

    try:
        linha_onibus_id = normalizar_id_opcional(
            linha_onibus_id,
            "Linha de ônibus",
        )
    except ValueError:
        return False, "Selecione uma linha de ônibus ativa."

    if not linha_onibus_id:
        return False, "Selecione uma linha de ônibus ativa."

    linha = LinhaOnibus.query.filter_by(
        id=linha_onibus_id,
        ativo=True,
    ).first()

    if not linha:
        return False, "Selecione uma linha de ônibus ativa."

    if tipo_pagamento not in TIPOS_PAGAMENTO:
        return False, "Tipo de pagamento inválido."

    if periodicidade_pagamento not in PERIODICIDADES_PAGAMENTO:
        return False, "Periodicidade do pagamento inválida."

    _, design = normalizar_dados_city(
        linha.empresa_transporte,
        city_design_cartao=city_design_cartao,
    )
    if codigo_operadora_por_nome(linha.empresa_transporte) == CITY_TRANSPORTES:
        if tipo_pagamento == "cartao_transporte" and len(design or "") != 2:
            return False, "Informe os 2 dígitos do design do cartão City Transportes."

    if existe_vinculo_ativo(colaborador.id, linha.id):
        return False, "Esta linha de ônibus já está vinculada a este colaborador."

    vinculo = ValeTransporteColaboradorLinha(
        colaborador_id=colaborador.id,
        linha_onibus_id=linha.id,
        tipo_pagamento=tipo_pagamento,
        periodicidade_pagamento=periodicidade_pagamento,
        city_design_cartao=design,
        ativo=True,
    )
    db.session.add(vinculo)
    db.session.commit()

    return True, "Linha vinculada ao colaborador com sucesso."


def atualizar_pagamento_vinculo(
    vinculo,
    tipo_pagamento,
    periodicidade_pagamento,
    city_design_cartao=None,
):
    if not vinculo:
        return False, "Vínculo não encontrado."

    if tipo_pagamento not in TIPOS_PAGAMENTO:
        return False, "Tipo de pagamento inválido."

    if periodicidade_pagamento not in PERIODICIDADES_PAGAMENTO:
        return False, "Periodicidade do pagamento inválida."

    _, design = normalizar_dados_city(
        vinculo.linha_onibus.empresa_transporte,
        city_design_cartao=city_design_cartao,
    )
    if codigo_operadora_por_nome(vinculo.linha_onibus.empresa_transporte) == CITY_TRANSPORTES:
        if tipo_pagamento == "cartao_transporte" and len(design or "") != 2:
            return False, "Informe os 2 dígitos do design do cartão City Transportes."

    vinculo.tipo_pagamento = tipo_pagamento
    vinculo.periodicidade_pagamento = periodicidade_pagamento
    vinculo.city_design_cartao = design
    db.session.commit()

    return True, "Dados de pagamento atualizados com sucesso."


def alternar_status_vinculo(vinculo):
    vinculo.ativo = not vinculo.ativo
    db.session.commit()

    if vinculo.ativo:
        return True, "Vínculo reativado com sucesso."

    return True, "Vínculo inativado com sucesso."


def normalizar_filtro_opcional(valor):
    texto = str(valor or "").strip()
    return None if not texto or texto == FILTRO_TODOS else texto


def normalizar_id_opcional(valor, nome_campo):
    valor = normalizar_filtro_opcional(valor)
    if valor is None:
        return None

    try:
        identificador = int(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{nome_campo} inválido.")

    if identificador <= 0:
        raise ValueError(f"{nome_campo} inválido.")

    return identificador


def texto_colaborador_filtro(colaborador):
    if not colaborador:
        return ""

    return f"{colaborador.matricula} - {colaborador.nome}"


def resolver_colaborador_filtro(colaborador_texto=None, colaborador_id=None):
    colaborador_id = normalizar_id_opcional(colaborador_id, "Colaborador")
    texto = (colaborador_texto or "").strip()

    if colaborador_id:
        colaborador = Colaborador.query.get(colaborador_id)
        if not colaborador:
            raise ValueError("Colaborador não encontrado.")
        return colaborador

    if not texto:
        return None

    if " - " in texto:
        texto = texto.split(" - ", 1)[0].strip()

    colaborador = Colaborador.query.filter(Colaborador.matricula == texto).first()
    if colaborador:
        return colaborador

    termo = texto.lower()
    colaboradores = Colaborador.query.order_by(Colaborador.nome.asc()).all()

    exatos = [
        colaborador
        for colaborador in colaboradores
        if (colaborador.nome or "").strip().lower() == termo
    ]
    if len(exatos) == 1:
        return exatos[0]

    encontrados = [
        colaborador
        for colaborador in colaboradores
        if termo in (colaborador.nome or "").strip().lower()
    ]

    if len(encontrados) == 1:
        return encontrados[0]

    if len(encontrados) > 1:
        raise ValueError(
            "Mais de um colaborador foi encontrado. Informe a matrícula ou refine a pesquisa."
        )

    raise ValueError("Colaborador não encontrado.")


def validar_colaborador_para_pedido(colaborador):
    if not colaborador:
        return

    if not colaborador.ativo:
        raise ValueError("Este colaborador está inativo.")

    if not colaborador.vale_transporte_optante:
        raise ValueError("Este colaborador não está marcado como optante de Vale Transporte.")

    possui_linha_ativa = (
        ValeTransporteColaboradorLinha.query
        .join(LinhaOnibus)
        .filter(
            ValeTransporteColaboradorLinha.colaborador_id == colaborador.id,
            ValeTransporteColaboradorLinha.ativo.is_(True),
            LinhaOnibus.ativo.is_(True),
        )
        .first()
        is not None
    )

    if not possui_linha_ativa:
        raise ValueError("Este colaborador não possui linhas de transporte ativas vinculadas.")


def resolver_colaboradores_manuais_pedido(colaboradores_ids=None):
    colaboradores = []
    vistos = set()

    for colaborador_id in colaboradores_ids or []:
        colaborador_id = normalizar_id_opcional(colaborador_id, "Colaborador")
        if not colaborador_id:
            continue

        if colaborador_id in vistos:
            raise ValueError("Este colaborador já foi incluído na seleção manual.")
        vistos.add(colaborador_id)

        colaborador = Colaborador.query.get(colaborador_id)
        if not colaborador:
            raise ValueError("Colaborador não encontrado.")

        validar_colaborador_para_pedido(colaborador)
        colaboradores.append(colaborador)

    return colaboradores


def montar_linha_snapshot(linha):
    if not linha:
        return "-"

    codigo = (linha.codigo or "").strip()
    if codigo:
        return f"{linha.nome} - {codigo}"

    return linha.nome


def validar_cabecalho_pedido(
    competencia,
    data_inicial,
    data_final,
    quantidade_dias,
    prazo_pagamento,
):
    competencia_validada = validar_competencia(competencia)
    data_inicio = converter_data_iso(data_inicial, "Data Inicial")
    data_fim = converter_data_iso(data_final, "Data Final")

    if data_inicio > data_fim:
        raise ValueError("Data Inicial não pode ser maior que a Data Final.")

    quantidade = converter_quantidade_dias(quantidade_dias, "Quantidade de dias")

    prazo = (prazo_pagamento or "").strip()
    if prazo not in PERIODICIDADES_PAGAMENTO:
        raise ValueError("Prazo de pagamento é obrigatório.")

    return competencia_validada, data_inicio, data_fim, quantidade, prazo


def buscar_vinculos_para_pedido(
    equipe_id=None,
    colaborador_id=None,
    forma_pagamento=None,
    empresa_transporte=None,
    prazo_pagamento=None,
):
    equipe_id = normalizar_id_opcional(equipe_id, "Equipe")
    colaborador_id = normalizar_id_opcional(colaborador_id, "Colaborador")
    forma_pagamento = normalizar_filtro_opcional(forma_pagamento)
    empresa_transporte = normalizar_filtro_opcional(empresa_transporte)
    prazo_pagamento = normalizar_filtro_opcional(prazo_pagamento)

    query = (
        ValeTransporteColaboradorLinha.query
        .join(Colaborador)
        .join(LinhaOnibus)
        .outerjoin(Equipe, Colaborador.equipe_id == Equipe.id)
        .filter(
            ValeTransporteColaboradorLinha.ativo.is_(True),
            Colaborador.ativo.is_(True),
            Colaborador.vale_transporte_optante.is_(True),
            LinhaOnibus.ativo.is_(True),
        )
    )

    if equipe_id:
        query = query.filter(Colaborador.equipe_id == equipe_id)

    if colaborador_id:
        query = query.filter(Colaborador.id == colaborador_id)

    if forma_pagamento:
        query = query.filter(ValeTransporteColaboradorLinha.tipo_pagamento == forma_pagamento)

    if empresa_transporte:
        query = query.filter(LinhaOnibus.empresa_transporte == empresa_transporte)

    if prazo_pagamento:
        query = query.filter(
            ValeTransporteColaboradorLinha.periodicidade_pagamento == prazo_pagamento
        )

    return (
        query
        .order_by(
            Equipe.nome.asc(),
            Colaborador.nome.asc(),
            LinhaOnibus.empresa_transporte.asc(),
            LinhaOnibus.nome.asc(),
        )
        .all()
    )


def calcular_valor_base(tarifa_diaria, quantidade_dias):
    return (Decimal(tarifa_diaria) * quantidade_dias).quantize(Decimal("0.01"))


def calcular_totais_item(tarifa_diaria, quantidade_dias, valor_acrescimo, valor_desconto):
    valor_base = calcular_valor_base(tarifa_diaria, quantidade_dias)
    total = (valor_base + valor_acrescimo - valor_desconto).quantize(Decimal("0.01"))

    if total < 0:
        raise ValueError(
            "Valor a descontar não pode ser maior que o valor base somado ao acréscimo."
        )

    return valor_base, total


def filtros_de_pedido_foram_informados(
    equipe_id=None,
    colaborador=None,
    colaborador_id=None,
    forma_pagamento=None,
    empresa_transporte=None,
):
    return any([
        normalizar_filtro_opcional(equipe_id),
        normalizar_filtro_opcional(colaborador),
        normalizar_filtro_opcional(colaborador_id),
        normalizar_filtro_opcional(forma_pagamento),
        normalizar_filtro_opcional(empresa_transporte),
    ])


def montar_vinculos_pedido_vale_transporte(
    equipe_id=None,
    colaborador=None,
    colaborador_id=None,
    forma_pagamento=None,
    empresa_transporte=None,
    prazo_pagamento=None,
    colaboradores_manuais_ids=None,
):
    colaborador_resolvido = resolver_colaborador_filtro(
        colaborador_texto=colaborador,
        colaborador_id=colaborador_id,
    )
    validar_colaborador_para_pedido(colaborador_resolvido)

    colaboradores_manuais = resolver_colaboradores_manuais_pedido(
        colaboradores_manuais_ids
    )
    possui_manuais = bool(colaboradores_manuais)
    possui_filtros = filtros_de_pedido_foram_informados(
        equipe_id=equipe_id,
        colaborador=colaborador,
        colaborador_id=colaborador_id,
        forma_pagamento=forma_pagamento,
        empresa_transporte=empresa_transporte,
    )

    vinculos = []
    if possui_filtros or not possui_manuais:
        vinculos.extend(
            buscar_vinculos_para_pedido(
                equipe_id=equipe_id,
                colaborador_id=colaborador_resolvido.id if colaborador_resolvido else None,
                forma_pagamento=forma_pagamento,
                empresa_transporte=empresa_transporte,
                prazo_pagamento=prazo_pagamento,
            )
        )

    for colaborador_manual in colaboradores_manuais:
        vinculos.extend(
            buscar_vinculos_para_pedido(
                colaborador_id=colaborador_manual.id,
                prazo_pagamento=prazo_pagamento,
            )
        )

    vinculos_unicos = []
    chaves = set()
    for vinculo in vinculos:
        chave = (vinculo.colaborador_id, vinculo.linha_onibus_id)
        if chave in chaves:
            continue
        chaves.add(chave)
        vinculos_unicos.append(vinculo)

    return vinculos_unicos, colaborador_resolvido, colaboradores_manuais


def montar_previa_pedido_vale_transporte(
    competencia,
    data_inicial,
    data_final,
    quantidade_dias,
    equipe_id=None,
    colaborador=None,
    colaborador_id=None,
    forma_pagamento=None,
    empresa_transporte=None,
    prazo_pagamento=None,
    colaboradores_manuais_ids=None,
):
    competencia, data_inicio, data_fim, quantidade, prazo = validar_cabecalho_pedido(
        competencia,
        data_inicial,
        data_final,
        quantidade_dias,
        prazo_pagamento,
    )
    vinculos, colaborador_resolvido, colaboradores_manuais = montar_vinculos_pedido_vale_transporte(
        equipe_id=equipe_id,
        colaborador=colaborador,
        colaborador_id=colaborador_id,
        forma_pagamento=forma_pagamento,
        empresa_transporte=empresa_transporte,
        prazo_pagamento=prazo,
        colaboradores_manuais_ids=colaboradores_manuais_ids,
    )

    colaboradores_ids = {vinculo.colaborador_id for vinculo in vinculos}
    ferias_por_colaborador = {}
    if colaboradores_ids:
        registros_ferias = (
            FeriasColaborador.query
            .filter(
                FeriasColaborador.colaborador_id.in_(colaboradores_ids),
                FeriasColaborador.status != "cancelada",
                FeriasColaborador.aprovacao_status != "reprovada",
                FeriasColaborador.inicio_ferias <= data_fim,
                FeriasColaborador.fim_ferias >= data_inicio,
            )
            .order_by(FeriasColaborador.inicio_ferias.asc())
            .all()
        )
        for ferias in registros_ferias:
            ferias_por_colaborador.setdefault(ferias.colaborador_id, []).append(
                f"{ferias.inicio_ferias.strftime('%d/%m/%Y')} a "
                f"{ferias.fim_ferias.strftime('%d/%m/%Y')}"
            )

    itens = []
    for vinculo in vinculos:
        linha = vinculo.linha_onibus
        colaborador = vinculo.colaborador
        tarifa = Decimal(linha.valor_tarifa_dia).quantize(Decimal("0.01"))
        valor_base = calcular_valor_base(tarifa, quantidade)

        itens.append({
            "vinculo": vinculo,
            "competencia": competencia,
            "matricula": colaborador.matricula,
            "nome_colaborador": colaborador.nome,
            "ferias_periodos": ferias_por_colaborador.get(colaborador.id, []),
            "equipe_id": colaborador.equipe_id,
            "equipe": colaborador.equipe.nome if colaborador.equipe else "-",
            "empresa_transporte": linha.empresa_transporte,
            "forma_pagamento": TIPOS_PAGAMENTO.get(vinculo.tipo_pagamento, vinculo.tipo_pagamento),
            "linha_transporte": montar_linha_snapshot(linha),
            "tarifa_diaria": tarifa,
            "quantidade_dias": quantidade,
            "valor_acrescimo": Decimal("0.00"),
            "valor_desconto": Decimal("0.00"),
            "valor_total": valor_base,
            "observacao": "",
        })

    return {
        "competencia": competencia,
        "data_inicial": data_inicio,
        "data_final": data_fim,
        "quantidade_dias": quantidade,
        "prazo_pagamento": prazo,
        "colaborador": colaborador_resolvido,
        "colaboradores_manuais": colaboradores_manuais,
        "itens": itens,
    }


def buscar_pedidos_vale_transporte(status=None):
    query = ValeTransportePedido.query

    status = normalizar_filtro_opcional(status)
    if status:
        query = query.filter(ValeTransportePedido.status == status)

    return (
        query
        .order_by(
            ValeTransportePedido.criado_em.desc(),
            ValeTransportePedido.id.desc(),
        )
        .all()
    )


def buscar_pedido_vale_transporte_por_id(pedido_id):
    return ValeTransportePedido.query.get(pedido_id)


def pedido_vale_transporte_pode_ser_cancelado(pedido):
    return bool(pedido and pedido.status != STATUS_PEDIDO_CANCELADO)


def buscar_pedido_duplicado(
    competencia,
    data_inicial,
    data_final,
    equipe_id,
    colaborador_id,
    forma_pagamento,
    empresa_transporte,
    prazo_pagamento,
):
    return (
        ValeTransportePedido.query
        .filter(
            ValeTransportePedido.status != STATUS_PEDIDO_CANCELADO,
            ValeTransportePedido.competencia == competencia,
            ValeTransportePedido.data_inicial == data_inicial,
            ValeTransportePedido.data_final == data_final,
            ValeTransportePedido.equipe_id == equipe_id,
            ValeTransportePedido.colaborador_id == colaborador_id,
            ValeTransportePedido.forma_pagamento_filtro == forma_pagamento,
            ValeTransportePedido.empresa_transporte_filtro == empresa_transporte,
            ValeTransportePedido.prazo_pagamento == prazo_pagamento,
        )
        .first()
    )


def montar_item_pedido(vinculo, quantidade_dias, valor_acrescimo, valor_desconto, observacao):
    colaborador = vinculo.colaborador
    linha = vinculo.linha_onibus
    tarifa = Decimal(linha.valor_tarifa_dia).quantize(Decimal("0.01"))
    valor_base, valor_total = calcular_totais_item(
        tarifa,
        quantidade_dias,
        valor_acrescimo,
        valor_desconto,
    )

    return ValeTransportePedidoItem(
        colaborador_id=colaborador.id,
        linha_onibus_id=linha.id,
        matricula_snapshot=colaborador.matricula,
        nome_colaborador_snapshot=colaborador.nome,
        equipe_snapshot=colaborador.equipe.nome if colaborador.equipe else "",
        empresa_transporte_snapshot=linha.empresa_transporte,
        linha_transporte_snapshot=montar_linha_snapshot(linha),
        forma_pagamento=vinculo.tipo_pagamento,
        tarifa_diaria=tarifa,
        quantidade_dias=quantidade_dias,
        valor_base=valor_base,
        valor_acrescimo=valor_acrescimo,
        valor_desconto=valor_desconto,
        valor_total=valor_total,
        observacao=(observacao or "").strip(),
        city_aplicacao_snapshot=linha.city_aplicacao,
        city_design_cartao_snapshot=vinculo.city_design_cartao,
        ativo=True,
    )


def criar_pedido_vale_transporte(
    competencia,
    data_inicial,
    data_final,
    quantidade_dias,
    equipe_id=None,
    colaborador=None,
    colaborador_id=None,
    forma_pagamento=None,
    empresa_transporte=None,
    prazo_pagamento=None,
    ajustes_itens=None,
    criado_por_id=None,
    colaboradores_manuais_ids=None,
    colaboradores_excluidos_ids=None,
    salvar_rascunho=False,
):
    try:
        competencia, data_inicio, data_fim, quantidade, prazo = validar_cabecalho_pedido(
            competencia,
            data_inicial,
            data_final,
            quantidade_dias,
            prazo_pagamento,
        )
    except ValueError as erro:
        return False, str(erro), None

    equipe_id = normalizar_filtro_opcional(equipe_id)
    try:
        vinculos, colaborador_resolvido, colaboradores_manuais = montar_vinculos_pedido_vale_transporte(
            equipe_id=equipe_id,
            colaborador=colaborador,
            colaborador_id=colaborador_id,
            forma_pagamento=forma_pagamento,
            empresa_transporte=empresa_transporte,
            prazo_pagamento=prazo,
            colaboradores_manuais_ids=colaboradores_manuais_ids,
        )
    except ValueError as erro:
        return False, str(erro), None

    try:
        ids_excluidos = {
            int(valor)
            for valor in (colaboradores_excluidos_ids or [])
            if str(valor).strip()
        }
        if any(identificador <= 0 for identificador in ids_excluidos):
            raise ValueError("A lista de colaboradores excluídos é inválida.")
    except (TypeError, ValueError):
        return False, "A lista de colaboradores excluídos é inválida.", None

    if ids_excluidos:
        vinculos = [
            vinculo for vinculo in vinculos
            if vinculo.colaborador_id not in ids_excluidos
        ]


    forma_pagamento = normalizar_filtro_opcional(forma_pagamento)
    empresa_transporte = normalizar_filtro_opcional(empresa_transporte)
    ajustes_itens = ajustes_itens or {}

    if not vinculos and not salvar_rascunho:
        return False, "Nenhum colaborador encontrado para os filtros informados.", None

    # Pedidos com mesma competência e período são permitidos: cada pedido recebe ID próprio.

    pedido = ValeTransportePedido(
        competencia=competencia,
        data_inicial=data_inicio,
        data_final=data_fim,
        quantidade_dias_padrao=quantidade,
        equipe_id=int(equipe_id) if equipe_id else None,
        colaborador_id=colaborador_resolvido.id if colaborador_resolvido else None,
        forma_pagamento_filtro=forma_pagamento,
        empresa_transporte_filtro=empresa_transporte,
        prazo_pagamento=prazo,
        status=STATUS_PEDIDO_RASCUNHO if salvar_rascunho else STATUS_PEDIDO_GERADO,
        criado_por_id=criado_por_id,
    )

    chaves_itens = set()

    try:
        for vinculo in vinculos:
            chave = (vinculo.colaborador_id, vinculo.linha_onibus_id)
            if chave in chaves_itens:
                raise ValueError(
                    "Mesmo colaborador e linha de transporte duplicados no pedido."
                )
            chaves_itens.add(chave)

            ajuste = ajustes_itens.get(str(vinculo.id), {})
            quantidade_item = converter_quantidade_dias(
                ajuste.get("quantidade_dias", quantidade),
                "Quantidade de dias do item",
            )
            acrescimo = parse_decimal_brasileiro_nao_negativo(
                ajuste.get("valor_acrescimo"),
                "Valor a Acrescentar",
            )
            desconto = parse_decimal_brasileiro_nao_negativo(
                ajuste.get("valor_desconto"),
                "Valor a Descontar",
            )
            item = montar_item_pedido(
                vinculo,
                quantidade_item,
                acrescimo,
                desconto,
                ajuste.get("observacao", ""),
            )
            pedido.itens.append(item)
    except ValueError as erro:
        db.session.rollback()
        return False, str(erro), None

    if not pedido.itens and not salvar_rascunho:
        return False, "Não é possível criar pedido vazio.", None

    db.session.add(pedido)
    db.session.commit()

    mensagem = "Rascunho salvo" if salvar_rascunho else "Pedido de Vale Transporte criado"
    return True, f"{mensagem} com sucesso.", pedido


def pedido_vale_transporte_pode_ser_editado(pedido):
    return bool(pedido and pedido.status == STATUS_PEDIDO_RASCUNHO)


def atualizar_rascunho_pedido_vale_transporte(
    pedido, competencia, data_inicial, data_final, quantidade_dias,
    empresa_transporte=None, prazo_pagamento=None, ajustes_itens=None,
    colaboradores_ids=None, vinculos_ids=None, pagamentos=None,
):
    if not pedido_vale_transporte_pode_ser_editado(pedido):
        return False, "Somente pedidos em rascunho podem ser editados."
    try:
        competencia, data_inicio, data_fim, quantidade, prazo = validar_cabecalho_pedido(
            competencia, data_inicial, data_final, quantidade_dias, prazo_pagamento
        )
        empresa_filtro = normalizar_filtro_opcional(empresa_transporte)
        if vinculos_ids is not None:
            ids = [normalizar_id_opcional(v, "Vínculo") for v in vinculos_ids]
            if any(not v for v in ids) or len(ids) != len(set(ids)):
                raise ValueError("Selecione vínculos de transporte válidos e sem duplicidade.")
            disponiveis = {
                v.id: v for v in buscar_vinculos_para_pedido(
                    empresa_transporte=empresa_filtro, prazo_pagamento=prazo
                )
            }
            if any(v not in disponiveis for v in ids):
                raise ValueError("Um vínculo não está ativo ou não corresponde à empresa e ao prazo selecionados.")
            vinculos = [disponiveis[v] for v in ids]
            for vinculo in vinculos:
                forma = (pagamentos or {}).get(str(vinculo.id), vinculo.tipo_pagamento)
                if forma not in TIPOS_PAGAMENTO:
                    raise ValueError("Forma de pagamento inválida.")
        else:
            vinculos, _, _ = montar_vinculos_pedido_vale_transporte(
                empresa_transporte=empresa_transporte, prazo_pagamento=prazo,
                colaboradores_manuais_ids=colaboradores_ids or [],
            )
            if empresa_filtro:
                vinculos = [v for v in vinculos if v.linha_onibus.empresa_transporte == empresa_filtro]
        if not vinculos and vinculos_ids is None:
            raise ValueError("Inclua ao menos um colaborador no rascunho.")
        ajustes_itens = ajustes_itens or {}
        anteriores = {(item.colaborador_id, item.linha_onibus_id): item for item in pedido.itens}
        chaves_atuais = {(v.colaborador_id, v.linha_onibus_id) for v in vinculos}
        for chave, item in anteriores.items():
            if chave not in chaves_atuais:
                pedido.itens.remove(item)
        # Exclui as linhas removidas antes de inserir novos vínculos com a mesma chave única.
        db.session.flush()

        campos_item = (
            "colaborador_id", "linha_onibus_id", "matricula_snapshot",
            "nome_colaborador_snapshot", "equipe_snapshot",
            "empresa_transporte_snapshot", "linha_transporte_snapshot",
            "forma_pagamento", "tarifa_diaria", "quantidade_dias",
            "valor_base", "valor_acrescimo", "valor_desconto", "valor_total",
            "observacao", "city_aplicacao_snapshot",
            "city_design_cartao_snapshot", "ativo",
        )
        for vinculo in vinculos:
            chave = (vinculo.colaborador_id, vinculo.linha_onibus_id)
            antigo = anteriores.get(chave)
            if vinculos_ids is not None:
                ajuste = dict(ajustes_itens.get(f"vinculo-{vinculo.id}", {}))
            else:
                ajuste = dict(ajustes_itens.get(str(antigo.id), {}) if antigo else {})
            if antigo:
                ajuste.setdefault("quantidade_dias", antigo.quantidade_dias)
                ajuste.setdefault("valor_acrescimo", str(antigo.valor_acrescimo))
                ajuste.setdefault("valor_desconto", str(antigo.valor_desconto))
                ajuste.setdefault("observacao", antigo.observacao or "")
            qtd = converter_quantidade_dias(ajuste.get("quantidade_dias", quantidade), "Quantidade de dias")
            acrescimo = parse_decimal_brasileiro_nao_negativo(ajuste.get("valor_acrescimo"), "Valor a Acrescentar")
            desconto = parse_decimal_brasileiro_nao_negativo(ajuste.get("valor_desconto"), "Valor a Descontar")
            novo = montar_item_pedido(vinculo, qtd, acrescimo, desconto, ajuste.get("observacao", ""))
            if vinculos_ids is not None:
                novo.forma_pagamento = (pagamentos or {}).get(str(vinculo.id), vinculo.tipo_pagamento)
            if antigo:
                for campo in campos_item:
                    setattr(antigo, campo, getattr(novo, campo))
            else:
                pedido.itens.append(novo)

        pedido.competencia = competencia
        pedido.data_inicial = data_inicio
        pedido.data_final = data_fim
        pedido.quantidade_dias_padrao = quantidade
        pedido.empresa_transporte_filtro = normalizar_filtro_opcional(empresa_transporte)
        pedido.prazo_pagamento = prazo
        db.session.commit()
        return True, "Rascunho atualizado com sucesso."
    except (ValueError, TypeError) as erro:
        db.session.rollback()
        return False, str(erro)


def gerar_pedido_vale_transporte(pedido):
    if not pedido_vale_transporte_pode_ser_editado(pedido):
        return False, "Somente pedidos em rascunho podem ser gerados."
    if not any(item.ativo for item in pedido.itens):
        return False, "Inclua ao menos um colaborador antes de gerar o pedido."
    pedido.status = STATUS_PEDIDO_GERADO
    db.session.commit()
    return True, "Pedido gerado com sucesso."


def cancelar_pedido_vale_transporte(pedido):
    if not pedido_vale_transporte_pode_ser_cancelado(pedido):
        return False, "Pedido de Vale Transporte não pode ser cancelado."

    pedido.status = STATUS_PEDIDO_CANCELADO
    db.session.commit()

    return True, "Pedido de Vale Transporte cancelado com sucesso."
