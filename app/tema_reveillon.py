"""Janela do tema de Réveillon, com limites em horário de Brasília."""
from datetime import datetime, timezone

# Meia-noite em Brasília (UTC-03) nas datas solicitadas.
INICIO = datetime(2026, 12, 27, 3, tzinfo=timezone.utc)
FIM = datetime(2027, 1, 9, 3, tzinfo=timezone.utc)


def tema_reveillon_ativo(agora=None):
    """Ativa o tema no intervalo [início, fim)."""
    if agora is None:
        agora = datetime.now(timezone.utc)
    if agora.tzinfo is None or agora.utcoffset() is None:
        raise ValueError("Informe uma data com fuso horário.")
    return INICIO <= agora < FIM
