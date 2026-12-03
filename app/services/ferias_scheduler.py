import os
import threading
import time
from datetime import datetime, time as horario
from zoneinfo import ZoneInfo

from app.extensions import db
from app.services.logs_service import registrar_log


FUSO_BRASIL = ZoneInfo("America/Sao_Paulo")


def contar_alertas_prazo():
    from datetime import date, timedelta

    from app.models import FeriasColaborador

    hoje = date.today()
    limite = hoje + timedelta(days=90)
    registros = FeriasColaborador.query.filter(
        FeriasColaborador.status.notin_(["concluida", "cancelada"])
    ).all()
    vencidos = 0
    proximos = 0
    for registro in registros:
        prazo = registro.periodo_aquisitivo_fim + timedelta(days=365)
        if prazo < hoje:
            vencidos += 1
        elif prazo <= limite:
            proximos += 1
    return vencidos, proximos


def verificar_alertas_ferias():
    vencidos, proximos = contar_alertas_prazo()
    total = vencidos + proximos
    if total:
        registrar_log(
            "ferias_alertas_prazo",
            f"Verificação automática: {vencidos} vencido(s) e {proximos} próximo(s) do vencimento.",
        )
    return vencidos, proximos


def _ciclo(app, parar):
    intervalo_alertas = max(
        300,
        app.config.get("FERIAS_ALERTAS_INTERVALO_SEGUNDOS", 86400),
    )
    email_habilitado = (
        os.getenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "false").strip().lower()
        == "true"
    )
    intervalo_ciclo = min(intervalo_alertas, 300) if email_habilitado else intervalo_alertas
    ultimo_ciclo_alertas = time.monotonic()

    while not parar.wait(intervalo_ciclo):
        with app.app_context():
            try:
                agora = time.monotonic()
                if (
                    app.config.get("FERIAS_ALERTAS_AUTOMATICOS_ENABLED", False)
                    and agora - ultimo_ciclo_alertas >= intervalo_alertas
                ):
                    verificar_alertas_ferias()
                    ultimo_ciclo_alertas = agora

                local = datetime.now(FUSO_BRASIL)
                if (
                    email_habilitado
                    and local.time() >= horario(8, 0)
                ):
                    from app.services.ferias_notificacoes_service import (
                        processar_avisos_ultimo_dia_ferias,
                    )

                    resultado = processar_avisos_ultimo_dia_ferias(local.date())
                    if resultado["enviados"] or resultado["falhas"]:
                        app.logger.info(
                            "Avisos de férias: %s enviado(s), %s falha(s), %s ignorado(s).",
                            resultado["enviados"],
                            resultado["falhas"],
                            resultado["ignorados"],
                        )
            except Exception:
                db.session.rollback()
                app.logger.exception("Falha na verificação automática de férias.")
            finally:
                db.session.remove()


def iniciar_verificacao_automatica_ferias(app):
    alertas_habilitados = app.config.get(
        "FERIAS_ALERTAS_AUTOMATICOS_ENABLED",
        False,
    )
    email_habilitado = (
        os.getenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "false").strip().lower()
        == "true"
    )
    if not alertas_habilitados and not email_habilitado:
        return None

    parar = threading.Event()
    thread = threading.Thread(
        target=_ciclo,
        args=(app, parar),
        name="ferias-alertas-automaticos",
        daemon=True,
    )
    thread.start()
    app.extensions["ferias_alertas_automaticos"] = {
        "thread": thread,
        "parar": parar,
    }
    return thread
