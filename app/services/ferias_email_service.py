"""Composição e envio dos avisos de último dia de férias."""

import os
from datetime import timedelta

from flask import current_app

from app.services.email_service import enviar_email, smtp_configurado


def _formatar_data(valor):
    return valor.strftime("%d/%m/%Y")


def construir_aviso_ultimo_dia_ferias(registro):
    colaborador = registro.colaborador
    ultimo_dia = registro.fim_ferias
    retorno = ultimo_dia + timedelta(days=1)
    assunto = f"Aviso: último dia de férias - {colaborador.nome}"
    corpo = (
        "Olá,\n\n"
        "Informamos que hoje é o último dia de férias do colaborador abaixo.\n\n"
        f"Colaborador: {colaborador.nome}\n"
        f"Matrícula: {colaborador.matricula}\n"
        "Período aquisitivo: "
        f"{_formatar_data(registro.periodo_aquisitivo_inicio)} a "
        f"{_formatar_data(registro.periodo_aquisitivo_fim)}\n"
        "Período de gozo: "
        f"{_formatar_data(registro.inicio_ferias)} a "
        f"{_formatar_data(ultimo_dia)}\n"
        f"Último dia de férias: {_formatar_data(ultimo_dia)}\n"
        f"Data prevista de retorno: {_formatar_data(retorno)}\n\n"
        "Esta é uma mensagem automática. Não é necessário responder.\n\n"
        "Atenciosamente,\n"
        "Departamento Pessoal - Rental Retros"
    )
    return assunto, corpo


def _destinatarios_configurados():
    valor = os.getenv("FERIAS_EMAIL_DESTINATARIOS", "")
    return [item.strip() for item in valor.replace(";", ",").split(",") if item.strip()]


def enviar_aviso_ultimo_dia_ferias(registro):
    """Envia uma mensagem por colaborador quando a automação está habilitada."""
    habilitado = os.getenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "false").strip().lower() == "true"
    if not habilitado:
        return False, "Avisos automáticos de férias desabilitados."

    if not smtp_configurado():
        return False, "SMTP não configurado."

    destinatarios = _destinatarios_configurados()
    if not destinatarios:
        return False, "Destinatários dos avisos de férias não configurados."

    assunto, corpo = construir_aviso_ultimo_dia_ferias(registro)
    return enviar_email(", ".join(destinatarios), assunto, corpo)
