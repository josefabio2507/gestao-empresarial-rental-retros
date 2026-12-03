"""Processamento único dos avisos de último dia de férias."""

import logging
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import FeriasColaborador
from app.services.ferias_email_service import enviar_aviso_ultimo_dia_ferias


logger = logging.getLogger(__name__)
FUSO_BRASIL = ZoneInfo("America/Sao_Paulo")


def processar_avisos_ultimo_dia_ferias(hoje=None):
    if os.getenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "false").strip().lower() != "true":
        return {"enviados": 0, "falhas": 0, "ignorados": 0}

    hoje = hoje or datetime.now(FUSO_BRASIL).date()
    registros = FeriasColaborador.query.filter(
        FeriasColaborador.fim_ferias == hoje,
        FeriasColaborador.aprovacao_status == "aprovada",
        FeriasColaborador.status != "cancelada",
    ).all()
    resultado = {"enviados": 0, "falhas": 0, "ignorados": 0}

    for registro in registros:
        try:
            db.session.execute(
                text(
                    "INSERT INTO ferias_email_notificacoes "
                    "(ferias_colaborador_id, status, tentativas) "
                    "VALUES (:ferias_id, 'processando', 1)"
                ),
                {"ferias_id": registro.id},
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            resultado["ignorados"] += 1
            continue
        except Exception:
            db.session.rollback()
            logger.exception(
                "Não foi possível reservar o aviso de férias %s.",
                registro.id,
            )
            resultado["falhas"] += 1
            continue

        try:
            enviado, erro = enviar_aviso_ultimo_dia_ferias(registro)
            if enviado:
                db.session.execute(
                    text(
                        "UPDATE ferias_email_notificacoes "
                        "SET status = 'enviado', enviado_em = CURRENT_TIMESTAMP, "
                        "atualizado_em = CURRENT_TIMESTAMP, erro = NULL WHERE ferias_colaborador_id = :ferias_id"
                    ),
                    {"ferias_id": registro.id},
                )
                db.session.commit()
                resultado["enviados"] += 1
            else:
                db.session.execute(
                    text(
                        "UPDATE ferias_email_notificacoes "
                        "SET status = 'falha', atualizado_em = CURRENT_TIMESTAMP, erro = :erro "
                        "WHERE ferias_colaborador_id = :ferias_id"
                    ),
                    {"ferias_id": registro.id, "erro": (erro or "Falha no envio.")[:255]},
                )
                db.session.commit()
                resultado["falhas"] += 1
        except Exception:
            db.session.rollback()
            logger.exception(
                "Falha ao enviar aviso de férias do registro %s.",
                registro.id,
            )
            try:
                db.session.execute(
                    text(
                        "UPDATE ferias_email_notificacoes "
                        "SET status = 'falha', atualizado_em = CURRENT_TIMESTAMP, "
                        "erro = 'Falha inesperada no envio.' WHERE ferias_colaborador_id = :ferias_id"
                    ),
                    {"ferias_id": registro.id},
                )
                db.session.commit()
            except Exception:
                db.session.rollback()
                logger.exception(
                    "Não foi possível registrar a falha do aviso de férias %s.",
                    registro.id,
                )
            resultado["falhas"] += 1

    return resultado
