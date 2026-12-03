from datetime import date
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError

from app.services import ferias_notificacoes_service as service


def registro(id=12):
    return SimpleNamespace(id=id)


class QueryFake:
    def filter(self, *args):
        return self

    def all(self):
        return [registro()]


class SessionFake:
    def __init__(self, duplicate=False):
        self.duplicate = duplicate
        self.commits = 0
        self.rollbacks = 0

    def execute(self, *args, **kwargs):
        if self.duplicate:
            raise IntegrityError("insert", {}, Exception("unique"))
        return None

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def remove(self):
        pass


def preparar(monkeypatch, session, enviar):
    monkeypatch.setenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "true")
    monkeypatch.setattr(service, "FeriasColaborador", SimpleNamespace(
        query=QueryFake(),
        fim_ferias=object(),
        aprovacao_status=object(),
        status=SimpleNamespace(__ne__=lambda self, other: object()),
    ))
    monkeypatch.setattr(service, "db", SimpleNamespace(session=session))
    monkeypatch.setattr(service, "enviar_aviso_ultimo_dia_ferias", enviar)


def test_processa_aviso_e_grava_resultado(monkeypatch):
    session = SessionFake()
    enviados = []
    preparar(monkeypatch, session, lambda item: (enviados.append(item.id) or (True, None)))

    resultado = service.processar_avisos_ultimo_dia_ferias(date(2026, 3, 30))

    assert resultado == {"enviados": 1, "falhas": 0, "ignorados": 0}
    assert enviados == [12]
    assert session.commits == 2


def test_pula_aviso_ja_reservado(monkeypatch):
    session = SessionFake(duplicate=True)
    preparar(monkeypatch, session, lambda item: (_ for _ in ()).throw(AssertionError()))

    resultado = service.processar_avisos_ultimo_dia_ferias(date(2026, 3, 30))

    assert resultado == {"enviados": 0, "falhas": 0, "ignorados": 1}
    assert session.rollbacks == 1
