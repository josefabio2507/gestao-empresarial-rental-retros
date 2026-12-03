from datetime import date
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError

from app.services import ferias_notificacoes_service as service


class Coluna:
    def __init__(self, nome):
        self.nome = nome

    def __eq__(self, valor):
        return self.nome, "=", valor

    def __ne__(self, valor):
        return self.nome, "!=", valor


class Consulta:
    def __init__(self, registros):
        self.registros = registros
        self.condicoes = ()

    def filter(self, *condicoes):
        self.condicoes = condicoes
        return self

    def all(self):
        resultado = self.registros
        for nome, operador, valor in self.condicoes:
            if operador == "=":
                resultado = [r for r in resultado if getattr(r, nome) == valor]
            else:
                resultado = [r for r in resultado if getattr(r, nome) != valor]
        return resultado


class Sessao:
    def __init__(self):
        self.reservados = set()
        self.commits = 0
        self.rollbacks = 0
        self.atualizacoes = []

    def execute(self, comando, parametros):
        sql = str(comando)
        if sql.startswith("INSERT INTO ferias_email_notificacoes"):
            ferias_id = parametros["ferias_id"]
            if ferias_id in self.reservados:
                raise IntegrityError("insert", {}, Exception("unique"))
            self.reservados.add(ferias_id)
        else:
            self.atualizacoes.append((sql, parametros))

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def remove(self):
        pass


def registro(id, fim, aprovacao="aprovada", status="programada"):
    return SimpleNamespace(
        id=id,
        fim_ferias=fim,
        aprovacao_status=aprovacao,
        status=status,
    )


def configurar(monkeypatch, registros, sessao, enviar):
    consulta = Consulta(registros)
    monkeypatch.setenv("FERIAS_EMAIL_AUTOMATICO_ENABLED", "true")
    monkeypatch.setattr(
        service,
        "FeriasColaborador",
        SimpleNamespace(
            query=consulta,
            fim_ferias=Coluna("fim_ferias"),
            aprovacao_status=Coluna("aprovacao_status"),
            status=Coluna("status"),
        ),
    )
    monkeypatch.setattr(service, "db", SimpleNamespace(session=sessao))
    monkeypatch.setattr(service, "enviar_aviso_ultimo_dia_ferias", enviar)
    return consulta


def test_separa_emails_e_exclui_periodos_nao_elegiveis(monkeypatch):
    hoje = date(2026, 3, 30)
    registros = [
        registro(10, hoje),
        registro(11, hoje, status="concluida"),
        registro(12, hoje, aprovacao="pendente"),
        registro(13, hoje, status="cancelada"),
        registro(14, date(2026, 3, 31)),
    ]
    sessao = Sessao()
    enviados = []
    consulta = configurar(
        monkeypatch,
        registros,
        sessao,
        lambda item: (enviados.append(item.id) or (True, None)),
    )

    resultado = service.processar_avisos_ultimo_dia_ferias(hoje)

    assert enviados == [10, 11]
    assert resultado == {"enviados": 2, "falhas": 0, "ignorados": 0}
    assert len(sessao.reservados) == 2
    assert consulta.condicoes == (
        ("fim_ferias", "=", hoje),
        ("aprovacao_status", "=", "aprovada"),
        ("status", "!=", "cancelada"),
    )


def test_reexecucao_nao_duplica_mensagens_entregues(monkeypatch):
    hoje = date(2026, 3, 30)
    sessao = Sessao()
    registro_valido = registro(20, hoje)
    enviados = []
    configurar(
        monkeypatch,
        [registro_valido],
        sessao,
        lambda item: (enviados.append(item.id) or (True, None)),
    )

    primeira = service.processar_avisos_ultimo_dia_ferias(hoje)
    segunda = service.processar_avisos_ultimo_dia_ferias(hoje)

    assert primeira["enviados"] == 1
    assert segunda["ignorados"] == 1
    assert enviados == [20]


def test_falha_fica_registrada_e_nao_e_reenviada_automaticamente(monkeypatch):
    hoje = date(2026, 3, 30)
    sessao = Sessao()
    chamadas = []
    configurar(
        monkeypatch,
        [registro(30, hoje)],
        sessao,
        lambda item: (chamadas.append(item.id) or (False, "Falha SMTP.")),
    )

    primeira = service.processar_avisos_ultimo_dia_ferias(hoje)
    segunda = service.processar_avisos_ultimo_dia_ferias(hoje)

    assert primeira["falhas"] == 1
    assert segunda["ignorados"] == 1
    assert chamadas == [30]
    assert any("status = 'falha'" in sql for sql, _ in sessao.atualizacoes)
