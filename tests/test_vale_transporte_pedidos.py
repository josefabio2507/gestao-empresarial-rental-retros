from decimal import Decimal
import unittest

from app import create_app
from app.extensions import db
from app.models import Colaborador, Equipe, LinhaOnibus, ValeTransportePedido
from app.departamento_pessoal.vale_transporte.services import (
    STATUS_PEDIDO_CANCELADO,
    cancelar_pedido_vale_transporte,
    criar_pedido_vale_transporte,
    atualizar_rascunho_pedido_vale_transporte,
    gerar_pedido_vale_transporte,
    montar_previa_pedido_vale_transporte,
    salvar_vinculo_colaborador_linha,
)


class ValeTransportePedidosTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
            WTF_CSRF_ENABLED=False,
            AUTO_MIGRATE_ON_START=False,
        )
        self.contexto = self.app.app_context()
        self.contexto.push()
        db.create_all()

        self.equipe = Equipe(nome="Operacao", slug="operacao", ativo=True)
        outra_equipe = Equipe(nome="Administrativo", slug="administrativo", ativo=True)
        self.colaborador = Colaborador(
            matricula="100",
            nome="Colaborador Teste",
            cpf="12345678901",
            cargo="Operador",
            equipe=self.equipe,
            vale_transporte_optante=True,
            ativo=True,
        )
        self.colaborador_fora_filtro = Colaborador(
            matricula="200",
            nome="Colaborador Fora",
            cpf="12345678902",
            cargo="Auxiliar",
            equipe=outra_equipe,
            vale_transporte_optante=True,
            ativo=True,
        )
        self.colaborador_inativo = Colaborador(
            matricula="300",
            nome="Colaborador Inativo",
            cpf="12345678903",
            cargo="Operador",
            equipe=self.equipe,
            vale_transporte_optante=True,
            ativo=False,
        )
        self.colaborador_nao_optante = Colaborador(
            matricula="400",
            nome="Colaborador Nao Optante",
            cpf="12345678904",
            cargo="Operador",
            equipe=self.equipe,
            vale_transporte_optante=False,
            ativo=True,
        )
        self.colaborador_sem_linha = Colaborador(
            matricula="500",
            nome="Colaborador Sem Linha",
            cpf="12345678905",
            cargo="Operador",
            equipe=self.equipe,
            vale_transporte_optante=True,
            ativo=True,
        )
        self.linha = LinhaOnibus(
            nome="Centro",
            codigo="001",
            empresa_transporte="Transporte Teste",
            valor_tarifa_dia=Decimal("10.00"),
            ativo=True,
        )
        self.outra_linha = LinhaOnibus(
            nome="Bairro",
            codigo="002",
            empresa_transporte="Outra Empresa",
            valor_tarifa_dia=Decimal("8.50"),
            ativo=True,
        )
        db.session.add_all([
            self.equipe,
            outra_equipe,
            self.colaborador,
            self.colaborador_fora_filtro,
            self.colaborador_inativo,
            self.colaborador_nao_optante,
            self.colaborador_sem_linha,
            self.linha,
            self.outra_linha,
        ])
        db.session.commit()

        sucesso, mensagem = salvar_vinculo_colaborador_linha(
            colaborador=self.colaborador,
            linha_onibus_id=self.linha.id,
            tipo_pagamento="dinheiro",
            periodicidade_pagamento="mensal",
        )
        self.assertTrue(sucesso, mensagem)

        sucesso, mensagem = salvar_vinculo_colaborador_linha(
            colaborador=self.colaborador_fora_filtro,
            linha_onibus_id=self.outra_linha.id,
            tipo_pagamento="cartao_transporte",
            periodicidade_pagamento="semanal",
        )
        self.assertTrue(sucesso, mensagem)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.contexto.pop()

    def test_edita_rascunho_adiciona_remove_e_ajusta_vinculo(self):
        primeiro = self.colaborador.linhas_vale_transporte[0]
        segundo = self.colaborador_fora_filtro.linhas_vale_transporte[0]
        segundo.periodicidade_pagamento = "mensal"
        db.session.commit()
        ok, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="05.2026", data_inicial="2026-05-01",
            data_final="2026-05-31", quantidade_dias="22",
            colaboradores_manuais_ids=[str(self.colaborador.id)],
            prazo_pagamento="mensal", salvar_rascunho=True,
        )
        self.assertTrue(ok, mensagem)
        cabecalho = dict(competencia="05.2026", data_inicial="2026-05-01",
                         data_final="2026-05-31", quantidade_dias="22",
                         prazo_pagamento="mensal")
        ok, mensagem = atualizar_rascunho_pedido_vale_transporte(
            pedido, **cabecalho, vinculos_ids=[str(primeiro.id), str(segundo.id)],
            pagamentos={str(segundo.id): "dinheiro"},
            ajustes_itens={f"vinculo-{segundo.id}": {
                "quantidade_dias": "20", "valor_acrescimo": "5,00",
                "valor_desconto": "2,00", "observacao": "Ajuste",
            }},
        )
        self.assertTrue(ok, mensagem)
        self.assertEqual(2, len(pedido.itens))
        item = next(i for i in pedido.itens if i.colaborador_id == self.colaborador_fora_filtro.id)
        self.assertEqual("dinheiro", item.forma_pagamento)
        self.assertEqual(Decimal("173.00"), item.valor_total)
        ok, mensagem = atualizar_rascunho_pedido_vale_transporte(
            pedido, **cabecalho, vinculos_ids=[str(segundo.id)],
            pagamentos={str(segundo.id): "dinheiro"},
        )
        self.assertTrue(ok, mensagem)
        self.assertEqual([self.colaborador_fora_filtro.id], [i.colaborador_id for i in pedido.itens])
        ok, mensagem = gerar_pedido_vale_transporte(pedido)
        self.assertTrue(ok, mensagem)
        ok, _ = atualizar_rascunho_pedido_vale_transporte(pedido, **cabecalho, vinculos_ids=[])
        self.assertFalse(ok)

    def test_rascunho_rejeita_vinculo_invalido_sem_perder_itens(self):
        ok, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="05.2026", data_inicial="2026-05-01",
            data_final="2026-05-31", quantidade_dias="22",
            colaboradores_manuais_ids=[str(self.colaborador.id)],
            prazo_pagamento="mensal", salvar_rascunho=True,
        )
        self.assertTrue(ok, mensagem)
        ok, _ = atualizar_rascunho_pedido_vale_transporte(
            pedido, competencia="05.2026", data_inicial="2026-05-01",
            data_final="2026-05-31", quantidade_dias="22",
            prazo_pagamento="mensal", vinculos_ids=["999999"],
        )
        self.assertFalse(ok)
        self.assertEqual(1, len(pedido.itens))

    def test_monta_previa_filtrando_por_equipe_forma_empresa_e_prazo(self):
        previa = montar_previa_pedido_vale_transporte(
            competencia="05.2026",
            data_inicial="2026-05-01",
            data_final="2026-05-31",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
        )

        self.assertEqual(1, len(previa["itens"]))
        item = previa["itens"][0]
        self.assertEqual("100", item["matricula"])
        self.assertEqual(Decimal("220.00"), item["valor_total"])

    def test_normaliza_id_textual_da_equipe_antes_da_consulta(self):
        previa = montar_previa_pedido_vale_transporte(
            competencia="09.2026",
            data_inicial="2026-09-01",
            data_final="2026-09-30",
            quantidade_dias="22",
            equipe_id=f" {self.equipe.id} ",
            prazo_pagamento="mensal",
        )

        self.assertEqual(1, len(previa["itens"]))

    def test_cria_pedido_com_snapshot_e_recalculo_backend(self):
        vinculo = self.colaborador.linhas_vale_transporte[0]

        sucesso, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="05.2026",
            data_inicial="2026-05-01",
            data_final="2026-05-31",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
            ajustes_itens={
                str(vinculo.id): {
                    "quantidade_dias": "20",
                    "valor_acrescimo": "5,50",
                    "valor_desconto": "2,00",
                    "observacao": "Ajuste manual",
                }
            },
        )

        self.assertTrue(sucesso, mensagem)
        self.assertIsNotNone(pedido.id)
        self.assertEqual(1, len(pedido.itens))

        item = pedido.itens[0]
        self.assertEqual("Colaborador Teste", item.nome_colaborador_snapshot)
        self.assertEqual("Centro - 001", item.linha_transporte_snapshot)
        self.assertEqual(Decimal("200.00"), item.valor_base)
        self.assertEqual(Decimal("203.50"), item.valor_total)
        self.assertEqual("Ajuste manual", item.observacao)

    def test_monta_previa_individual_por_matricula(self):
        previa = montar_previa_pedido_vale_transporte(
            competencia="09.2026",
            data_inicial="2026-09-01",
            data_final="2026-09-30",
            quantidade_dias="22",
            colaborador="100",
            prazo_pagamento="mensal",
        )

        self.assertEqual(self.colaborador.id, previa["colaborador"].id)
        self.assertEqual(1, len(previa["itens"]))
        self.assertEqual("100", previa["itens"][0]["matricula"])

    def test_monta_previa_apenas_com_colaborador_manual_sem_disparar_massa(self):
        previa = montar_previa_pedido_vale_transporte(
            competencia="03.2027",
            data_inicial="2027-03-01",
            data_final="2027-03-31",
            quantidade_dias="22",
            prazo_pagamento="semanal",
            colaboradores_manuais_ids=[str(self.colaborador_fora_filtro.id)],
        )

        self.assertEqual(1, len(previa["colaboradores_manuais"]))
        self.assertEqual(1, len(previa["itens"]))
        self.assertEqual("200", previa["itens"][0]["matricula"])

    def test_colaborador_manual_ignora_filtros_de_equipe_forma_e_empresa(self):
        previa = montar_previa_pedido_vale_transporte(
            competencia="04.2027",
            data_inicial="2027-04-01",
            data_final="2027-04-30",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="semanal",
            colaboradores_manuais_ids=[str(self.colaborador_fora_filtro.id)],
        )

        self.assertEqual(1, len(previa["itens"]))
        self.assertEqual("200", previa["itens"][0]["matricula"])
        self.assertEqual("Cartão Transporte", previa["itens"][0]["forma_pagamento"])
        self.assertEqual("Outra Empresa", previa["itens"][0]["empresa_transporte"])

    def test_colaborador_manual_nao_duplica_vinculo_ja_filtrado(self):
        previa = montar_previa_pedido_vale_transporte(
            competencia="05.2027",
            data_inicial="2027-05-01",
            data_final="2027-05-31",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
            colaboradores_manuais_ids=[str(self.colaborador.id)],
        )

        self.assertEqual(1, len(previa["itens"]))
        self.assertEqual("100", previa["itens"][0]["matricula"])

    def test_bloqueia_colaborador_manual_repetido(self):
        with self.assertRaises(ValueError) as contexto:
            montar_previa_pedido_vale_transporte(
                competencia="06.2027",
                data_inicial="2027-06-01",
                data_final="2027-06-30",
                quantidade_dias="22",
                prazo_pagamento="mensal",
                colaboradores_manuais_ids=[
                    str(self.colaborador.id),
                    str(self.colaborador.id),
                ],
            )

        self.assertEqual(
            "Este colaborador já foi incluído na seleção manual.",
            str(contexto.exception),
        )

    def test_cria_pedido_com_colaboradores_manuais(self):
        sucesso, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="07.2027",
            data_inicial="2027-07-01",
            data_final="2027-07-31",
            quantidade_dias="22",
            prazo_pagamento="semanal",
            colaboradores_manuais_ids=[str(self.colaborador_fora_filtro.id)],
        )

        self.assertTrue(sucesso, mensagem)
        self.assertIsNone(pedido.colaborador_id)
        self.assertEqual(1, len(pedido.itens))
        self.assertEqual("Colaborador Fora", pedido.itens[0].nome_colaborador_snapshot)

    def test_monta_previa_individual_por_parte_do_nome_com_filtro_pagamento(self):
        sucesso, mensagem = salvar_vinculo_colaborador_linha(
            colaborador=self.colaborador,
            linha_onibus_id=self.outra_linha.id,
            tipo_pagamento="cartao_transporte",
            periodicidade_pagamento="mensal",
        )
        self.assertTrue(sucesso, mensagem)

        previa = montar_previa_pedido_vale_transporte(
            competencia="10.2026",
            data_inicial="2026-10-01",
            data_final="2026-10-31",
            quantidade_dias="22",
            colaborador="Teste",
            forma_pagamento="dinheiro",
            prazo_pagamento="mensal",
        )

        self.assertEqual(1, len(previa["itens"]))
        self.assertEqual("Dinheiro", previa["itens"][0]["forma_pagamento"])
        self.assertEqual("Transporte Teste", previa["itens"][0]["empresa_transporte"])

    def test_cria_pedido_individual_salvando_colaborador_no_cabecalho(self):
        sucesso, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="11.2026",
            data_inicial="2026-11-01",
            data_final="2026-11-30",
            quantidade_dias="22",
            colaborador="100 - Colaborador Teste",
            prazo_pagamento="mensal",
        )

        self.assertTrue(sucesso, mensagem)
        self.assertEqual(self.colaborador.id, pedido.colaborador_id)
        self.assertEqual(1, len(pedido.itens))

    def test_bloqueia_colaborador_inativo_no_pedido_individual(self):
        with self.assertRaises(ValueError) as contexto:
            montar_previa_pedido_vale_transporte(
                competencia="12.2026",
                data_inicial="2026-12-01",
                data_final="2026-12-31",
                quantidade_dias="22",
                colaborador="300",
                prazo_pagamento="mensal",
            )

        self.assertEqual("Este colaborador está inativo.", str(contexto.exception))

    def test_bloqueia_colaborador_nao_optante_no_pedido_individual(self):
        with self.assertRaises(ValueError) as contexto:
            montar_previa_pedido_vale_transporte(
                competencia="01.2027",
                data_inicial="2027-01-01",
                data_final="2027-01-31",
                quantidade_dias="22",
                colaborador="400",
                prazo_pagamento="mensal",
            )

        self.assertEqual(
            "Este colaborador não está marcado como optante de Vale Transporte.",
            str(contexto.exception),
        )

    def test_bloqueia_colaborador_sem_linha_ativa_no_pedido_individual(self):
        with self.assertRaises(ValueError) as contexto:
            montar_previa_pedido_vale_transporte(
                competencia="02.2027",
                data_inicial="2027-02-01",
                data_final="2027-02-28",
                quantidade_dias="22",
                colaborador="500",
                prazo_pagamento="mensal",
            )

        self.assertEqual(
            "Este colaborador não possui linhas de transporte ativas vinculadas.",
            str(contexto.exception),
        )

    def test_bloqueia_desconto_maior_que_base_mais_acrescimo(self):
        vinculo = self.colaborador.linhas_vale_transporte[0]

        sucesso, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="06.2026",
            data_inicial="2026-06-01",
            data_final="2026-06-30",
            quantidade_dias="1",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
            ajustes_itens={
                str(vinculo.id): {
                    "valor_acrescimo": "0,00",
                    "valor_desconto": "11,00",
                }
            },
        )

        self.assertFalse(sucesso)
        self.assertIsNone(pedido)
        self.assertIn("Valor a descontar", mensagem)

    def test_nao_permite_duplicar_pedido_ativo_mesmo_filtro(self):
        sucesso, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="07.2026",
            data_inicial="2026-07-01",
            data_final="2026-07-31",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
        )
        self.assertTrue(sucesso, mensagem)

        sucesso, mensagem, duplicado = criar_pedido_vale_transporte(
            competencia="07.2026",
            data_inicial="2026-07-01",
            data_final="2026-07-31",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
        )

        self.assertFalse(sucesso)
        self.assertEqual(pedido.id, duplicado.id)
        self.assertIn("Já existe pedido ativo", mensagem)

    def test_cancela_pedido_sem_excluir_historico(self):
        sucesso, mensagem, pedido = criar_pedido_vale_transporte(
            competencia="08.2026",
            data_inicial="2026-08-01",
            data_final="2026-08-31",
            quantidade_dias="22",
            equipe_id=str(self.equipe.id),
            forma_pagamento="dinheiro",
            empresa_transporte="Transporte Teste",
            prazo_pagamento="mensal",
        )
        self.assertTrue(sucesso, mensagem)

        sucesso, mensagem = cancelar_pedido_vale_transporte(pedido)

        self.assertTrue(sucesso, mensagem)
        self.assertEqual(STATUS_PEDIDO_CANCELADO, pedido.status)
        self.assertEqual(1, ValeTransportePedido.query.count())
        self.assertEqual(1, len(pedido.itens))


if __name__ == "__main__":
    unittest.main()
