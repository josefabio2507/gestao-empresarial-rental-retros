from datetime import date
from types import SimpleNamespace

from app.services import ferias_email_service


def registro():
    return SimpleNamespace(
        colaborador=SimpleNamespace(nome="João da Silva", matricula="123"),
        periodo_aquisitivo_inicio=date(2025, 1, 1),
        periodo_aquisitivo_fim=date(2025, 12, 31),
        inicio_ferias=date(2026, 3, 1),
        fim_ferias=date(2026, 3, 30),
    )


def test_aviso_inclui_assunto_e_dados_dos_dois_periodos():
    assunto, corpo = ferias_email_service.construir_aviso_ultimo_dia_ferias(registro())

    assert assunto == "Aviso: último dia de férias - João da Silva"
    assert "Período aquisitivo: 01/01/2025 a 31/12/2025" in corpo
    assert "Período de gozo: 01/03/2026 a 30/03/2026" in corpo
    assert "Último dia de férias: 30/03/2026" in corpo
    assert "Data prevista de retorno: 31/03/2026" in corpo
    assert "Esta é uma mensagem automática. Não é necessário responder." in corpo


def test_envio_permanence_desabilitado_por_padrao(monkeypatch):
    monkeypatch.delenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", raising=False)
    monkeypatch.setattr(
        ferias_email_service,
        "smtp_configurado",
        lambda: True,
    )
    monkeypatch.setattr(
        ferias_email_service,
        "enviar_email",
        lambda *args: (_ for _ in ()).throw(AssertionError("Não deve enviar")),
    )

    enviado, erro = ferias_email_service.enviar_aviso_ultimo_dia_ferias(registro())

    assert enviado is False
    assert erro == "Avisos automáticos de férias desabilitados."


def test_envia_um_aviso_individual_para_todos_os_destinatarios(monkeypatch):
    monkeypatch.setenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "true")
    monkeypatch.setenv("FERIAS_EMAIL_DESTINATARIOS", "rh@example.com;gestao@example.com")
    monkeypatch.setattr(ferias_email_service, "smtp_configurado", lambda: True)
    chamadas = []
    monkeypatch.setattr(
        ferias_email_service,
        "enviar_email",
        lambda *args: (chamadas.append(args) or (True, None)),
    )

    resultado = ferias_email_service.enviar_aviso_ultimo_dia_ferias(registro())

    assert resultado == (True, None)
    assert len(chamadas) == 1
    assert chamadas[0][0] == "rh@example.com, gestao@example.com"
    assert chamadas[0][1] == "Aviso: último dia de férias - João da Silva"
