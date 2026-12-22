from datetime import datetime, time
from decimal import Decimal
import unicodedata

from sqlalchemy import and_, case, or_

from app.models import (
    CentroCusto,
    OperacaoAbastecimento,
    OperacaoHistoricoManutencao,
    OperacaoImpostoTaxa,
    OperacaoMultaTransito,
    OperacaoVeiculoEquipamento,
    SuprimentosOrdemCompra,
    SuprimentosRequisicaoCompra,
)

STATUS_CENTRAL_CUSTOS = ["ativos", "inativos", "todos"]
TIPOS_CUSTO_CENTRAL = ["Abastecimento", "Manutenção", "Multas", "Impostos e Taxas"]
STATUS_ORDENS_COM_CUSTO = ("Gerada", "Parcialmente Recebida", "Recebida")


def texto(valor):
    return valor.strip() if valor else ""


def data_ou_none(valor):
    valor = texto(valor)
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y-%m-%d").date()
    except ValueError:
        return None


def decimal_zero(valor):
    return valor if valor is not None else Decimal("0")


def _chave_centro_custo(valor):
    texto_normalizado = unicodedata.normalize("NFKD", texto(valor))
    return "".join(caractere for caractere in texto_normalizado if caractere.isalnum()).upper()


def _centros_custo_equivalentes_veiculo(veiculo):
    """Aceita cadastros duplicados do mesmo centro de custo pelo nome exibido."""
    chaves = {
        _chave_centro_custo(veiculo.centro_custo),
        _chave_centro_custo(veiculo.centro_custo_ref.nome if veiculo.centro_custo_ref else None),
    }
    chaves.discard("")

    ids = {veiculo.centro_custo_id} if veiculo.centro_custo_id else set()
    if chaves:
        ids.update(
            centro.id
            for centro in CentroCusto.query.all()
            if _chave_centro_custo(centro.nome) in chaves
        )
    return ids


def periodo_filtros(args):
    return data_ou_none(args.get("data_inicio")), data_ou_none(args.get("data_fim"))


def buscar_veiculos_central_custos(filtros):
    status = texto(filtros.get("status")) or "ativos"
    if status not in STATUS_CENTRAL_CUSTOS:
        status = "ativos"

    query = OperacaoVeiculoEquipamento.query
    termo = texto(filtros.get("termo"))
    if termo:
        busca = f"%{termo}%"
        query = query.filter(
            or_(
                OperacaoVeiculoEquipamento.identificacao.ilike(busca),
                OperacaoVeiculoEquipamento.placa.ilike(busca),
                OperacaoVeiculoEquipamento.descricao.ilike(busca),
                OperacaoVeiculoEquipamento.centro_custo.ilike(busca),
            )
        )

    if status == "ativos":
        query = query.filter(OperacaoVeiculoEquipamento.ativo.is_(True))
    elif status == "inativos":
        query = query.filter(OperacaoVeiculoEquipamento.ativo.is_(False))

    return query.order_by(
        OperacaoVeiculoEquipamento.ativo.desc(),
        OperacaoVeiculoEquipamento.identificacao.asc(),
    ).all(), status


def _filtrar_data_abastecimento(query, inicio, fim):
    if inicio:
        query = query.filter(OperacaoAbastecimento.data_abastecimento >= inicio)
    if fim:
        query = query.filter(OperacaoAbastecimento.data_abastecimento <= fim)
    return query


def _filtrar_data_manutencao(query, inicio, fim):
    if inicio:
        query = query.filter(OperacaoHistoricoManutencao.realizada_em >= datetime.combine(inicio, time.min))
    if fim:
        query = query.filter(OperacaoHistoricoManutencao.realizada_em <= datetime.combine(fim, time.max))
    return query


def linhas_abastecimento(veiculo, inicio=None, fim=None):
    query = OperacaoAbastecimento.query.filter_by(veiculo_id=veiculo.id)
    query = _filtrar_data_abastecimento(query, inicio, fim)
    registros = query.order_by(OperacaoAbastecimento.data_abastecimento.desc(), OperacaoAbastecimento.id.desc()).all()

    linhas = []
    total = Decimal("0")
    for registro in registros:
        valor = decimal_zero(registro.valor_total_combustivel)
        total += valor
        linhas.append(
            {
                "id": registro.id,
                "data": registro.data_abastecimento,
                "descricao": f"{registro.tipo_combustivel} | {registro.qtd_litros} L",
                "leitura": registro.leitura_atual,
                "unidade_leitura": "h" if registro.tipo_leitura == "horimetro" else "km",
                "responsavel": registro.colaborador.nome if registro.colaborador else "-",
                "valor": valor,
                "registro": registro,
            }
        )
    return linhas, total


def indicadores_abastecimento(veiculo, inicio=None, fim=None):
    """Calcula uso, consumo e custo conforme odômetro ou horímetro do ativo."""
    query = OperacaoAbastecimento.query.filter_by(veiculo_id=veiculo.id)
    registros_periodo = _filtrar_data_abastecimento(query, inicio, fim).order_by(
        OperacaoAbastecimento.data_abastecimento.asc(), OperacaoAbastecimento.id.asc()
    ).all()
    tipo_leitura = "horimetro" if (veiculo.tipo or "").upper() in {"MAQUINA", "EQUIPAMENTO"} else "odometro"
    registros = [item for item in registros_periodo if item.tipo_leitura == tipo_leitura]

    ordens = []
    centros_custo_ids = _centros_custo_equivalentes_veiculo(veiculo)
    if centros_custo_ids:
        candidatas = (
            SuprimentosOrdemCompra.query
            .join(SuprimentosRequisicaoCompra)
            .filter(
                SuprimentosOrdemCompra.status == "Recebida",
                SuprimentosOrdemCompra.tipo_custo == "Abastecimento",
                SuprimentosOrdemCompra.tipo_leitura_abastecimento == tipo_leitura,
                SuprimentosOrdemCompra.leitura_abastecimento.isnot(None),
                SuprimentosRequisicaoCompra.sub_centro_custo_veiculo_id.in_(centros_custo_ids),
            )
            .all()
        )
        for ordem in candidatas:
            data_recebimento = _data_recebimento_ordem(ordem)
            if inicio and (not data_recebimento or data_recebimento < inicio):
                continue
            if fim and (not data_recebimento or data_recebimento > fim):
                continue
            ordens.append(ordem)

    leituras = [decimal_zero(item.leitura_atual) for item in registros if item.leitura_atual is not None]
    leituras.extend(decimal_zero(ordem.leitura_abastecimento) for ordem in ordens)
    uso_periodo = max(leituras) - min(leituras) if len(leituras) >= 2 else Decimal("0")
    litros = sum((decimal_zero(item.qtd_litros) for item in registros), start=Decimal("0"))
    litros += sum(
        (sum((decimal_zero(item.quantidade) for item in ordem.itens), start=Decimal("0")) for ordem in ordens),
        start=Decimal("0"),
    )
    custo = sum((decimal_zero(item.valor_total_combustivel) for item in registros), start=Decimal("0"))
    custo += sum((decimal_zero(ordem.valor_total) for ordem in ordens), start=Decimal("0"))
    horimetro = tipo_leitura == "horimetro"
    consumo = (
        (litros / uso_periodo if horimetro else uso_periodo / litros)
        if litros > 0 and uso_periodo > 0
        else None
    )
    return {
        "tipo_leitura": tipo_leitura,
        "unidade_uso": "h" if horimetro else "km",
        "rotulo_uso": "Horas trabalhadas no período" if horimetro else "Km rodados no período",
        "rotulo_consumo": "Consumo por hora trabalhada" if horimetro else "Consumo por km rodado",
        "unidade_consumo": "l/h" if horimetro else "km/l",
        "rotulo_custo": "Custo por hora trabalhada" if horimetro else "Custo por km rodado",
        "uso_periodo": uso_periodo,
        "km_rodados": uso_periodo if not horimetro else Decimal("0"),
        "litros": litros,
        "consumo_por_litro": consumo,
        "custo_por_unidade": (custo / uso_periodo) if uso_periodo > 0 else None,
        "consumo_km_litro": (uso_periodo / litros) if not horimetro and litros > 0 and uso_periodo > 0 else None,
        "custo_por_km": (custo / uso_periodo) if not horimetro and uso_periodo > 0 else None,
        "leituras_suficientes": len(leituras) >= 2,
    }


def linhas_manutencao(veiculo, inicio=None, fim=None):
    query = OperacaoHistoricoManutencao.query.filter_by(veiculo_id=veiculo.id)
    query = _filtrar_data_manutencao(query, inicio, fim)
    registros = query.order_by(OperacaoHistoricoManutencao.realizada_em.desc(), OperacaoHistoricoManutencao.id.desc()).all()

    linhas = []
    total = Decimal("0")
    for registro in registros:
        ordem = registro.ordem_compra
        valor = decimal_zero(ordem.valor_total if ordem else None)
        total += valor
        linhas.append(
            {
                "id": registro.id,
                "data": registro.realizada_em.date() if registro.realizada_em else None,
                "descricao": registro.descricao,
                "documento": ordem.numero if ordem else "Sem OC vinculada",
                "valor": valor,
                "ordem_compra_id": ordem.id if ordem else None,
                "registro": registro,
            }
        )
    return linhas, total


def _data_recebimento_ordem(ordem):
    datas = [recebimento.recebido_em for recebimento in ordem.recebimentos if recebimento.recebido_em]
    if datas:
        return max(datas).date()
    return ordem.gerada_em.date() if ordem.gerada_em else None


def _ordens_recebidas_veiculo(veiculo, tipos_custo, inicio=None, fim=None, excluir_ids=None):
    centros_custo_ids = _centros_custo_equivalentes_veiculo(veiculo)
    if not centros_custo_ids:
        return [], Decimal("0")

    excluir_ids = set(excluir_ids or [])
    ordens = (
        SuprimentosOrdemCompra.query
        .join(
            SuprimentosRequisicaoCompra,
            SuprimentosOrdemCompra.requisicao_id == SuprimentosRequisicaoCompra.id,
        )
        .filter(
            SuprimentosOrdemCompra.status.in_(STATUS_ORDENS_COM_CUSTO),
            SuprimentosRequisicaoCompra.sub_centro_custo_veiculo_id.in_(centros_custo_ids),
            SuprimentosOrdemCompra.tipo_custo.in_(tipos_custo),
        )
        .order_by(SuprimentosOrdemCompra.id.desc())
        .all()
    )

    linhas = []
    total = Decimal("0")
    for ordem in ordens:
        if ordem.id in excluir_ids:
            continue
        data_recebimento = _data_recebimento_ordem(ordem)
        if inicio and (not data_recebimento or data_recebimento < inicio):
            continue
        if fim and (not data_recebimento or data_recebimento > fim):
            continue

        valor = decimal_zero(ordem.valor_total)
        total += valor
        itens = ", ".join(item.item_descricao_snapshot for item in ordem.itens)
        descricao = f"{ordem.tipo_custo} | {itens or 'Ordem de compra recebida'}"
        if ordem.tipo_custo == "Abastecimento":
            litros = sum((decimal_zero(item.quantidade) for item in ordem.itens), start=Decimal("0"))
            if litros > 0:
                descricao = f"{descricao} | {litros} L"
        linhas.append(
            {
                "id": ordem.id,
                "data": data_recebimento,
                "descricao": descricao,
                "leitura": ordem.leitura_abastecimento if ordem.tipo_custo == "Abastecimento" else None,
                "unidade_leitura": "h" if ordem.tipo_leitura_abastecimento == "horimetro" else "km",
                "documento": ordem.numero,
                "valor": valor,
                "ordem_compra_id": ordem.id,
                "origem": "ordem_compra",
                "registro": ordem,
            }
        )
    return linhas, total


def _data_referencia_multa():
    legado = and_(
        OperacaoMultaTransito.local_infracao == "Legado",
        OperacaoMultaTransito.numero_auto_infracao.startswith("0000000000-0-"),
    )
    return case(
        (legado, OperacaoMultaTransito.data_vencimento),
        else_=OperacaoMultaTransito.data_infracao,
    )


def _filtrar_data_multa(query, inicio, fim):
    data = _data_referencia_multa()
    if inicio:
        query = query.filter(data >= inicio)
    if fim:
        query = query.filter(data <= fim)
    return query


def linhas_multas(veiculo, inicio=None, fim=None):
    query = OperacaoMultaTransito.query.filter_by(veiculo_id=veiculo.id)
    query = _filtrar_data_multa(query, inicio, fim)
    registros = query.order_by(OperacaoMultaTransito.data_infracao.desc(), OperacaoMultaTransito.id.desc()).all()

    linhas = []
    total = Decimal("0")
    for registro in registros:
        valor = decimal_zero(registro.custo_total)
        total += valor
        linhas.append(
            {
                "id": registro.id,
                "data": (registro.data_vencimento if registro.local_infracao == "Legado"
                         and registro.numero_auto_infracao.startswith("0000000000-") else registro.data_infracao),
                "descricao": registro.descricao_infracao,
                "documento": registro.numero_auto_infracao,
                "valor": valor,
                "registro": registro,
            }
        )
    return linhas, total


def _filtrar_data_imposto_taxa(query, inicio, fim):
    if inicio:
        query = query.filter(OperacaoImpostoTaxa.data_vencimento >= inicio)
    if fim:
        query = query.filter(OperacaoImpostoTaxa.data_vencimento <= fim)
    return query


def linhas_impostos_taxas(veiculo, inicio=None, fim=None):
    query = OperacaoImpostoTaxa.query.filter_by(veiculo_id=veiculo.id)
    query = _filtrar_data_imposto_taxa(query, inicio, fim)
    registros = query.order_by(OperacaoImpostoTaxa.data_vencimento.desc(), OperacaoImpostoTaxa.id.desc()).all()

    linhas = []
    total = Decimal("0")
    for registro in registros:
        valor = decimal_zero(registro.valor)
        total += valor
        linhas.append(
            {
                "id": registro.id,
                "data": registro.data_vencimento,
                "descricao": registro.tipo_custo,
                "documento": registro.numero_parcela,
                "valor": valor,
                "registro": registro,
            }
        )
    return linhas, total

def central_custos_veiculo(veiculo, inicio=None, fim=None):
    abastecimentos, total_abastecimento = linhas_abastecimento(veiculo, inicio, fim)
    manutencoes, total_manutencao = linhas_manutencao(veiculo, inicio, fim)
    ordens_abastecimento, total_ordens_abastecimento = _ordens_recebidas_veiculo(
        veiculo,
        ("Abastecimento",),
        inicio,
        fim,
    )
    ordens_manutencao, total_ordens_manutencao = _ordens_recebidas_veiculo(
        veiculo,
        ("Manutenção", "Diversos"),
        inicio,
        fim,
        excluir_ids={linha["ordem_compra_id"] for linha in manutencoes if linha.get("ordem_compra_id")},
    )
    abastecimentos.extend(ordens_abastecimento)
    manutencoes.extend(ordens_manutencao)
    abastecimentos.sort(key=lambda linha: (linha.get("data") is not None, linha.get("data")), reverse=True)
    manutencoes.sort(key=lambda linha: (linha.get("data") is not None, linha.get("data")), reverse=True)
    total_abastecimento += total_ordens_abastecimento
    total_manutencao += total_ordens_manutencao
    multas, total_multas = linhas_multas(veiculo, inicio, fim)
    impostos_taxas, total_impostos_taxas = linhas_impostos_taxas(veiculo, inicio, fim)

    grupos = {
        "abastecimento": {
            "titulo": "Abastecimento",
            "linhas": abastecimentos,
            "total": total_abastecimento,
            "mensagem_vazio": "Nenhum abastecimento no período.",
        },
        "manutencao": {
            "titulo": "Manutenção",
            "linhas": manutencoes,
            "total": total_manutencao,
            "mensagem_vazio": "Nenhuma manutenção no período.",
        },
        "multas": {
            "titulo": "Multas",
            "linhas": multas,
            "total": total_multas,
            "mensagem_vazio": "Nenhuma multa de trânsito no período.",
        },
        "impostos_taxas": {
            "titulo": "Impostos e Taxas",
            "linhas": impostos_taxas,
            "total": total_impostos_taxas,
            "mensagem_vazio": "Nenhum imposto ou taxa no período.",
        },
    }
    total_geral = sum((grupo["total"] for grupo in grupos.values()), start=Decimal("0"))
    return grupos, total_geral


def relatorio_custos_veiculo(veiculo, inicio=None, fim=None):
    grupos, total_geral = central_custos_veiculo(veiculo, inicio, fim)
    return {
        "veiculo": veiculo,
        "grupos": grupos,
        "total_geral": total_geral,
        "indicadores": indicadores_abastecimento(veiculo, inicio, fim),
    }


def relatorio_custos_ativos(inicio=None, fim=None):
    veiculos = OperacaoVeiculoEquipamento.query.filter(
        OperacaoVeiculoEquipamento.ativo.is_(True)
    ).order_by(OperacaoVeiculoEquipamento.identificacao.asc()).all()
    linhas = []
    totais = {chave: Decimal("0") for chave in ("abastecimento", "manutencao", "multas", "impostos_taxas")}
    total_geral = Decimal("0")
    for veiculo in veiculos:
        dados = relatorio_custos_veiculo(veiculo, inicio, fim)
        linha = {
            "veiculo": veiculo,
            "indicadores": dados["indicadores"],
            **{chave: dados["grupos"][chave]["total"] for chave in totais},
            "total_geral": dados["total_geral"],
        }
        linhas.append(linha)
        for chave in totais:
            totais[chave] += linha[chave]
        total_geral += linha["total_geral"]
    return {"linhas": linhas, "totais": totais, "total_geral": total_geral}
