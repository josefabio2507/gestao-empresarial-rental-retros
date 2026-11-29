import hashlib
from decimal import Decimal
from datetime import timedelta
from pathlib import Path

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import ValeTransporteIntegracaoCityTransportes, ValeTransportePedido
from app.utils.datas import agora_brasil
from app.departamento_pessoal.vale_transporte.city_transportes_arquivo import (
    gerar_arquivo_city_transportes,
    nome_arquivo_city_transportes,
)
from app.departamento_pessoal.vale_transporte.city_transportes_portal import (
    CityTransportesPortalErro,
    enviar_arquivo_city_transportes,
    consultar_pedido_city_transportes,
)


STATUS_BLOQUEADOS = {"ENVIANDO", "PROCESSADO", "ENVIO_INCERTO"}


def processar_pedido_city_transportes(pedido_id, *, criado_por_id=None, config=None):
    config = config or current_app.config
    documento = config.get("CITY_TRANSPORTES_DOCUMENTO", "").strip()
    senha = config.get("CITY_TRANSPORTES_SENHA", "")
    if not documento or not senha:
        raise ValueError(
            "Configure CITY_TRANSPORTES_DOCUMENTO e CITY_TRANSPORTES_SENHA no Render."
        )

    pedido = (
        ValeTransportePedido.query.filter_by(id=pedido_id).with_for_update().first()
    )
    if not pedido:
        raise ValueError("Pedido de Vale Transporte não encontrado.")
    if pedido.status == "Cancelado":
        raise ValueError("Pedido cancelado não pode ser enviado ao Portal City.")

    conteudo, validacao = gerar_arquivo_city_transportes(
        pedido,
        encoding=config.get("CITY_TRANSPORTES_ARQUIVO_ENCODING", "cp1252"),
    )
    hash_arquivo = hashlib.sha256(conteudo).hexdigest()
    base = Path(nome_arquivo_city_transportes(pedido))
    nome_arquivo = (
        f"{base.stem}_P{pedido.id}_{hash_arquivo[:8].upper()}{base.suffix}"
    )

    integracao = (
        ValeTransporteIntegracaoCityTransportes.query
        .filter_by(pedido_id=pedido.id)
        .with_for_update()
        .first()
    )
    if integracao and integracao.status_interno == "ENVIANDO":
        limite_tentativa = timedelta(minutes=2)
        atualizado_em = integracao.atualizado_em
        if atualizado_em and agora_brasil() - atualizado_em >= limite_tentativa:
            integracao.status_interno = "ENVIO_INCERTO"
            integracao.erro_mensagem = (
                "A conexão foi interrompida durante o envio. Não reenvie ainda: "
                "verifique Pedidos > Histórico de Pedidos no Portal City."
            )
            integracao.comentario_portal = (
                "Tentativa interrompida sem confirmação do Portal City."
            )
            db.session.commit()
        return integracao
    if integracao and integracao.status_interno in STATUS_BLOQUEADOS:
        return integracao

    if integracao:
        integracao.nome_arquivo = nome_arquivo
        integracao.hash_arquivo = hash_arquivo
        integracao.quantidade_colaboradores = validacao.quantidade_colaboradores
        integracao.valor_creditos = validacao.valor_total_creditos
        integracao.status_interno = "ENVIANDO"
        integracao.numero_pedido_portal = None
        integracao.status_portal = None
        integracao.comentario_portal = None
        integracao.erro_mensagem = None
        integracao.criado_por_id = criado_por_id
    else:
        integracao = ValeTransporteIntegracaoCityTransportes(
            pedido_id=pedido.id,
            nome_arquivo=nome_arquivo,
            hash_arquivo=hash_arquivo,
            quantidade_colaboradores=validacao.quantidade_colaboradores,
            valor_creditos=validacao.valor_total_creditos,
            status_interno="ENVIANDO",
            criado_por_id=criado_por_id,
        )
        db.session.add(integracao)

    try:
        db.session.commit()
    except IntegrityError as erro:
        db.session.rollback()
        raise ValueError(
            "Já existe uma tentativa de envio registrada para este pedido City."
        ) from erro

    integracao_id = integracao.id
    try:
        envio = enviar_arquivo_city_transportes(
            conteudo,
            nome_arquivo,
            validacao.valor_total_creditos,
            documento=documento,
            senha=senha,
            portal_url=config.get(
                "CITY_TRANSPORTES_PORTAL_URL",
                "https://webclient.citymais.com.br/wfm_Home.aspx",
            ),
            headless=config.get("CITY_TRANSPORTES_HEADLESS", True),
            timeout_ms=config.get("CITY_TRANSPORTES_TIMEOUT_MS", 20000),
            executable_path=(
                config.get("CITY_TRANSPORTES_BROWSER_EXECUTABLE_PATH") or None
            ),
        )
        integracao.status_interno = "PROCESSADO"
        integracao.numero_pedido_portal = envio.numero_pedido
        integracao.status_portal = envio.status_portal
        integracao.enviado_em = envio.enviado_em
        integracao.processado_em = agora_brasil()
        integracao.comentario_portal = (
            f"Arquivo processado no Portal City. Total conferido: "
            f"R$ {validacao.valor_total_creditos:.2f}."
        )
        integracao.erro_mensagem = None
    except CityTransportesPortalErro as erro:
        integracao.status_interno = (
            "ENVIO_INCERTO" if erro.envio_iniciado else "ERRO_ENVIO"
        )
        integracao.erro_mensagem = str(erro)
    except Exception as erro:
        db.session.rollback()
        integracao = db.session.get(ValeTransporteIntegracaoCityTransportes, integracao_id)
        integracao.status_interno = "ENVIO_INCERTO"
        integracao.erro_mensagem = (
            "Não foi possível confirmar se o Portal City criou o pedido. "
            "Verifique Pedidos > Histórico de Pedidos antes de reenviar."
        )
    db.session.commit()
    return integracao


def reconciliar_pedido_city_transportes(pedido_id, numero_pedido_portal, *, config=None):
    """Confirma uma tentativa incerta pelo Histórico City, sem reenviar arquivo."""
    config = config or current_app.config
    numero = str(numero_pedido_portal or "").strip()
    if not numero.isdigit():
        raise ValueError("Informe um número de pedido City composto apenas por dígitos.")

    integracao = (
        ValeTransporteIntegracaoCityTransportes.query
        .filter_by(pedido_id=pedido_id)
        .with_for_update()
        .first()
    )
    if not integracao or integracao.status_interno != "ENVIO_INCERTO":
        raise ValueError("Só é possível reconciliar uma tentativa City marcada como incerta.")

    registro = consultar_pedido_city_transportes(
        numero,
        documento=config.get("CITY_TRANSPORTES_DOCUMENTO", "").strip(),
        senha=config.get("CITY_TRANSPORTES_SENHA", ""),
        portal_url=config.get(
            "CITY_TRANSPORTES_PORTAL_URL",
            "https://webclient.citymais.com.br/wfm_Home.aspx",
        ),
        headless=config.get("CITY_TRANSPORTES_HEADLESS", True),
        timeout_ms=config.get("CITY_TRANSPORTES_TIMEOUT_MS", 20000),
        executable_path=(
            config.get("CITY_TRANSPORTES_BROWSER_EXECUTABLE_PATH") or None
        ),
    )
    if not registro or registro.numero != numero:
        raise ValueError(
            f"O pedido {numero} não foi encontrado no Histórico atual da City. "
            "Nenhum dado foi alterado e nenhum arquivo foi enviado."
        )

    valor_portal = Decimal(str(registro.valor)).quantize(Decimal("0.01"))
    valor_local = Decimal(str(integracao.valor_creditos)).quantize(Decimal("0.01"))
    if valor_portal != valor_local:
        raise ValueError(
            f"O pedido {numero} consta na City, mas o valor do Portal "
            f"(R$ {valor_portal:.2f}) difere do valor local (R$ {valor_local:.2f}). "
            "Nenhum dado foi alterado."
        )
    if registro.status.strip().casefold() in {"excluído", "excluido"}:
        raise ValueError(
            f"O pedido {numero} consta como excluído no Portal City. "
            "A tentativa permanece incerta."
        )

    agora = agora_brasil()
    integracao.status_interno = "PROCESSADO"
    integracao.numero_pedido_portal = registro.numero
    integracao.status_portal = registro.status
    integracao.enviado_em = integracao.enviado_em or agora
    integracao.processado_em = agora
    integracao.comentario_portal = (
        f"Pedido confirmado no Histórico da City. Valor conferido: "
        f"R$ {valor_portal:.2f}."
    )
    integracao.erro_mensagem = None
    db.session.commit()
    return integracao
