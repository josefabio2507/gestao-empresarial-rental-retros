import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.models import (
    CentroCusto,
    Departamento,
    Equipe,
    FinanceiroCartaoCredito,
    Modulo,
    NivelAcesso,
    PermissaoUsuarioModulo,
    SuprimentosAlcadaAprovacao,
    SuprimentosCategoriaItem,
    SuprimentosCotacao,
    SuprimentosCotacaoProposta,
    SuprimentosFornecedor,
    SuprimentosFornecedorItem,
    SuprimentosItem,
    SuprimentosUnidadeMedida,
    Usuario,
)
from app.services.suprimentos_service import (
    STATUS_COTACAO_ABERTA,
    STATUS_COTACAO_APROVADA,
    STATUS_COTACAO_CANCELADA,
    STATUS_COTACAO_EM_APROVACAO,
    STATUS_COTACAO_ENCERRADA,
    STATUS_COTACAO_REPROVADA,
    STATUS_REQUISICAO_APROVADA,
    STATUS_REQUISICAO_CANCELADA,
    STATUS_REQUISICAO_ENVIADA,
    adicionar_item_requisicao,
    aprovar_cotacao,
    cancelar_cotacao,
    encerrar_cotacao,
    enviar_cotacao_para_aprovacao,
    enviar_email_solicitacao_cotacao_fornecedor,
    formatar_moeda_brl,
    fornecedores_disponiveis_para_cotacao,
    gerar_link_whatsapp_aprovacao_cotacao,
    gerar_link_whatsapp_solicitacao_cotacao_fornecedor,
    gerar_mensagem_whatsapp_aprovacao_cotacao,
    gerar_mensagem_solicitacao_cotacao_fornecedor,
    enviar_requisicao_compra,
    grupos_propostas_detalhes_cotacao,
    montar_mapa_comparativo_cotacao,
    reprovar_cotacao,
    salvar_cotacao,
    cotacao_pode_editar_pagamento,
    salvar_pagamento_cotacao,
    salvar_proposta_cotacao,
    salvar_propostas_cotacao,
    salvar_requisicao_compra,
    selecionar_proposta_vencedora,
    valor_total_propostas_selecionadas,
)


class SuprimentosCotacoesTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config.update(
            SECRET_KEY="test",
            TESTING=True,
            OUTLOOK_CLASSIC_EMAIL_ENABLED="false",
            SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
        )

        self.contexto = self.app.app_context()
        self.contexto.push()
        db.drop_all()
        db.create_all()

        admin = NivelAcesso(nome="Administrador", slug="administrador", ativo=True)
        comum = NivelAcesso(nome="Usuario", slug="usuario", ativo=True)
        db.session.add_all([admin, comum])
        db.session.flush()

        self.admin = Usuario(
            nome="Admin",
            email="admin@teste.com",
            nivel_acesso=admin,
            ativo=True,
            precisa_trocar_senha=False,
        )
        self.usuario = Usuario(
            nome="Comum",
            email="comum@teste.com",
            nivel_acesso=comum,
            ativo=True,
            precisa_trocar_senha=False,
        )
        self.admin.definir_senha("teste")
        self.usuario.definir_senha("teste")
        db.session.add_all([self.admin, self.usuario])

        departamento = Departamento(
            nome="Suprimentos",
            slug="suprimentos",
            ativo=True,
            ordem=2,
        )
        db.session.add(departamento)
        db.session.flush()

        self.modulo = Modulo(
            departamento_id=departamento.id,
            nome="Cotacoes",
            slug="cotacoes",
            ativo=True,
            ordem=8,
        )
        db.session.add(self.modulo)

        self.centro = CentroCusto(codigo="MAN", nome="MANUTENCAO", ativo=True)
        self.equipe = Equipe(nome="Equipe Demo", slug="equipe-demo", ativo=True)
        self.categoria = SuprimentosCategoriaItem(nome="PECAS", slug="pecas", ativo=True)
        self.unidade = SuprimentosUnidadeMedida(nome="UNIDADE", sigla="UN", ativo=True)
        db.session.add_all([self.centro, self.equipe, self.categoria, self.unidade])
        db.session.flush()

        self.item = SuprimentosItem(
            codigo_interno="PEC-001",
            descricao="FILTRO DE OLEO",
            categoria_id=self.categoria.id,
            unidade_medida_id=self.unidade.id,
            centro_custo_padrao_id=self.centro.id,
            tipo="peca",
            item_estocavel=True,
            ativo=True,
        )
        self.fornecedor = SuprimentosFornecedor(
            razao_social="FORNECEDOR TESTE LTDA",
            tipo_pessoa="juridica",
            cnpj_cpf="11222333000181",
            email="fornecedor@teste.com",
            telefone="5513999998888",
            ativo=True,
        )
        self.fornecedor_b = SuprimentosFornecedor(
            razao_social="FORNECEDOR B LTDA",
            tipo_pessoa="juridica",
            cnpj_cpf="11444777000161",
            email="fornecedorb@teste.com",
            telefone="551388887777",
            ativo=True,
        )
        db.session.add_all([self.item, self.fornecedor, self.fornecedor_b])
        db.session.flush()

        self.vinculo = SuprimentosFornecedorItem(
            fornecedor_id=self.fornecedor.id,
            item_id=self.item.id,
            ativo=True,
            fornecedor_preferencial=True,
        )
        self.vinculo_b = SuprimentosFornecedorItem(
            fornecedor_id=self.fornecedor_b.id,
            item_id=self.item.id,
            ativo=True,
            fornecedor_preferencial=False,
        )
        db.session.add_all([self.vinculo, self.vinculo_b])
        db.session.commit()

        self.alcada = SuprimentosAlcadaAprovacao(
            usuario_aprovador_id=self.admin.id,
            valor_minimo=Decimal("0.00"),
            valor_maximo=None,
            telefone_whatsapp="5513999990001",
            ativo=True,
        )
        db.session.add(self.alcada)
        db.session.commit()

        _, _, self.requisicao = salvar_requisicao_compra(
            {
                "centro_custo_id": str(self.centro.id),
                "equipe_id": str(self.equipe.id),
                "veiculo_placa": "ABC1D23",
                "justificativa": "Comprar filtros",
                "observacoes": "Manutencao preventiva",
            },
            self.admin,
        )
        adicionar_item_requisicao(
            {"item_id": str(self.item.id), "quantidade": "2"},
            self.requisicao,
        )
        enviar_requisicao_compra(self.requisicao)
        db.session.refresh(self.requisicao)
        self.requisicao_item = self.requisicao.itens[0]

        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.contexto.pop()

    def _definir_pagamento_cotacao(
        self, cotacao, tipo="Faturado", forma="Boleto", modalidade="À vista", parcelas=None
    ):
        cotacao.tipo_pagamento_financeiro = tipo
        cotacao.forma_pagamento_financeiro = forma
        cotacao.modalidade_pagamento = modalidade
        cotacao.quantidade_parcelas = parcelas
        db.session.commit()

    def _autenticar(self, usuario):
        with self.client.session_transaction() as sessao:
            sessao["_user_id"] = str(usuario.id)
            sessao["_fresh"] = True

    def _liberar_usuario(self, **acoes):
        permissao = PermissaoUsuarioModulo(
            usuario_id=self.usuario.id,
            modulo_id=self.modulo.id,
            pode_visualizar=acoes.get("visualizar", False),
            pode_criar=acoes.get("criar", False),
            pode_editar=acoes.get("editar", False),
            pode_excluir=acoes.get("excluir", False),
            pode_aprovar=acoes.get("aprovar", False),
            ativo=True,
        )
        permissao.garantir_visualizacao()
        db.session.add(permissao)
        db.session.commit()

    def test_usuario_sem_permissao_nao_acessa_cotacoes(self):
        self._autenticar(self.usuario)

        resposta = self.client.get("/suprimentos/cotacoes/")

        self.assertEqual(302, resposta.status_code)
        self.assertIn("/acesso-negado", resposta.headers["Location"])

    def test_usuario_com_visualizar_acessa_listagem(self):
        self._liberar_usuario(visualizar=True)
        self._autenticar(self.usuario)

        resposta = self.client.get("/suprimentos/cotacoes/")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"Cotacoes", resposta.data)
        self.assertIn(b"cotacoes-listbox", resposta.data)
        self.assertIn(b"cotacoes-table", resposta.data)

    def test_cria_cotacao_apenas_para_requisicao_enviada(self):
        self.assertEqual(STATUS_REQUISICAO_ENVIADA, self.requisicao.status)

        sucesso, mensagem, cotacao = salvar_cotacao(
            {
                "requisicao_id": str(self.requisicao.id),
                "observacoes": " rodada inicial ",
            },
            self.admin,
        )

        self.assertTrue(sucesso)
        self.assertEqual("Cotacao salva com sucesso.", mensagem)
        self.assertEqual(STATUS_COTACAO_ABERTA, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_ENVIADA, self.requisicao.status)
        self.assertEqual("RODADA INICIAL", cotacao.observacoes)
        self.assertTrue(cotacao.numero.startswith("COT-"))

    def test_nova_cotacao_exibe_apenas_requisicoes_enviadas_para_analise(self):
        _, _, rascunho = salvar_requisicao_compra(
            {"justificativa": "Requisicao em rascunho"},
            self.admin,
        )
        _, _, aprovada = salvar_requisicao_compra(
            {"justificativa": "Requisicao aprovada"},
            self.admin,
        )
        _, _, cancelada = salvar_requisicao_compra(
            {"justificativa": "Requisicao cancelada"},
            self.admin,
        )
        aprovada.status = STATUS_REQUISICAO_APROVADA
        cancelada.status = STATUS_REQUISICAO_CANCELADA
        db.session.commit()

        self._liberar_usuario(criar=True)
        self._autenticar(self.usuario)

        resposta = self.client.get("/suprimentos/cotacoes/nova")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(self.requisicao.numero.encode(), resposta.data)
        self.assertNotIn(rascunho.numero.encode(), resposta.data)
        self.assertNotIn(aprovada.numero.encode(), resposta.data)
        self.assertNotIn(cancelada.numero.encode(), resposta.data)

    def test_nao_cria_cotacao_para_requisicao_rascunho(self):
        _, _, rascunho = salvar_requisicao_compra(
            {"justificativa": "Ainda em rascunho"},
            self.admin,
        )

        sucesso, mensagem, cotacao = salvar_cotacao(
            {"requisicao_id": str(rascunho.id)},
            self.admin,
        )

        self.assertFalse(sucesso)
        self.assertEqual("Somente requisicoes enviadas para analise podem iniciar cotacao.", mensagem)
        self.assertIsNone(cotacao)

    def test_registra_proposta_com_fornecedor_vinculado_e_bloqueia_duplicado(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        dados = {
            "requisicao_item_id": str(self.requisicao_item.id),
            "fornecedor_id": str(self.fornecedor.id),
            "preco_unitario": "R$ 15,50",
            "prazo_entrega_dias": "3",
            "condicao_pagamento": "30 dias",
            "observacoes": "entrega parcial",
        }
        sucesso, mensagem, proposta = salvar_proposta_cotacao(dados, cotacao)

        self.assertTrue(sucesso)
        self.assertEqual("Proposta registrada com sucesso.", mensagem)
        self.assertEqual("FORNECEDOR TESTE LTDA", proposta.fornecedor_razao_social_snapshot)
        self.assertEqual("FILTRO DE OLEO", proposta.item_descricao_snapshot)
        self.assertEqual("R$ 15,50", formatar_moeda_brl(proposta.preco_unitario))
        self.assertEqual("R$ 31,00", formatar_moeda_brl(proposta.valor_total))
        self.assertEqual("30 DIAS", proposta.condicao_pagamento)
        self.assertEqual("ENTREGA PARCIAL", proposta.observacoes)

        sucesso, mensagem, _ = salvar_proposta_cotacao(dados, cotacao)

        self.assertFalse(sucesso)
        self.assertEqual("Ja existe proposta deste fornecedor para este item.", mensagem)
        self.assertEqual(1, SuprimentosCotacaoProposta.query.count())

    def test_frete_da_proposta_e_unico_por_fornecedor(self):
        item_2 = SuprimentosItem(
            codigo_interno="PEC-002",
            descricao="FILTRO DE AR",
            categoria_id=self.categoria.id,
            unidade_medida_id=self.unidade.id,
            centro_custo_padrao_id=self.centro.id,
            tipo="peca",
            item_estocavel=True,
            ativo=True,
        )
        db.session.add(item_2)
        db.session.flush()
        db.session.add(
            SuprimentosFornecedorItem(
                fornecedor_id=self.fornecedor.id,
                item_id=item_2.id,
                ativo=True,
                fornecedor_preferencial=True,
            )
        )
        db.session.commit()

        _, _, requisicao = salvar_requisicao_compra(
            {"centro_custo_id": str(self.centro.id), "justificativa": "Comprar filtros"},
            self.admin,
        )
        adicionar_item_requisicao({"item_id": str(self.item.id), "quantidade": "2"}, requisicao)
        adicionar_item_requisicao({"item_id": str(item_2.id), "quantidade": "3"}, requisicao)
        enviar_requisicao_compra(requisicao)
        _, _, cotacao = salvar_cotacao({"requisicao_id": str(requisicao.id)}, self.admin)
        item_a, item_b = requisicao.itens

        _, _, proposta_a = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(item_a.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "10,00",
                "valor_frete": "25,00",
            },
            cotacao,
        )
        _, _, proposta_b = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(item_b.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "20,00",
                "valor_frete": "30,00",
            },
            cotacao,
        )

        self.assertEqual(Decimal("30.00"), proposta_a.valor_frete)
        self.assertEqual(Decimal("0.00"), proposta_b.valor_frete)

        selecionar_proposta_vencedora({"proposta_id": str(proposta_a.id)}, cotacao, self.admin)
        selecionar_proposta_vencedora({"proposta_id": str(proposta_b.id)}, cotacao, self.admin)

        self.assertEqual(Decimal("110.00"), valor_total_propostas_selecionadas(cotacao))

    def test_cria_vinculo_automatico_para_fornecedor_sem_vinculo_com_item(self):
        fornecedor_sem_vinculo = SuprimentosFornecedor(
            razao_social="SEM VINCULO LTDA",
            tipo_pessoa="juridica",
            cnpj_cpf="50873397000156",
            email="sem@vinculo.com",
            telefone="551388887777",
            ativo=True,
        )
        db.session.add(fornecedor_sem_vinculo)
        db.session.commit()
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        sucesso, mensagem, _ = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(fornecedor_sem_vinculo.id),
                "preco_unitario": "10",
            },
            cotacao,
        )

        self.assertTrue(sucesso, mensagem)
        vinculo = SuprimentosFornecedorItem.query.filter_by(
            fornecedor_id=fornecedor_sem_vinculo.id,
            item_id=self.item.id,
        ).first()
        self.assertIsNotNone(vinculo)
        self.assertTrue(vinculo.ativo)

    def test_registra_proposta_em_lote_e_cria_vinculos_ausentes(self):
        item_2 = SuprimentosItem(
            codigo_interno="PEC-002",
            descricao="FILTRO DE AR",
            categoria_id=self.categoria.id,
            unidade_medida_id=self.unidade.id,
            centro_custo_padrao_id=self.centro.id,
            tipo="peca",
            item_estocavel=True,
            ativo=True,
        )
        db.session.add(item_2)
        db.session.flush()
        requisicao = salvar_requisicao_compra(
            {
                "centro_custo_id": str(self.centro.id),
                "justificativa": "Comprar filtros em lote",
            },
            self.admin,
        )[2]
        adicionar_item_requisicao({"item_id": str(self.item.id), "quantidade": "2"}, requisicao)
        adicionar_item_requisicao({"item_id": str(item_2.id), "quantidade": "3"}, requisicao)
        enviar_requisicao_compra(requisicao)
        _, _, cotacao = salvar_cotacao({"requisicao_id": str(requisicao.id)}, self.admin)
        item_a, item_b = requisicao.itens

        sucesso, mensagem, propostas = salvar_propostas_cotacao(
            {
                "fornecedor_id": str(self.fornecedor.id),
                f"preco_unitario_{item_a.id}": "10,00",
                f"preco_unitario_{item_b.id}": "20,00",
                "valor_frete": "25,00",
                "prazo_entrega_dias": "5",
                "condicao_pagamento": "30 dias",
            },
            cotacao,
        )

        self.assertTrue(sucesso, mensagem)
        self.assertEqual(2, len(propostas))
        self.assertEqual(2, SuprimentosCotacaoProposta.query.filter_by(cotacao_id=cotacao.id).count())
        self.assertEqual(Decimal("25.00"), propostas[0].valor_frete)
        self.assertEqual(Decimal("0.00"), propostas[1].valor_frete)
        self.assertIsNotNone(
            SuprimentosFornecedorItem.query.filter_by(
                fornecedor_id=self.fornecedor.id,
                item_id=item_2.id,
            ).first()
        )

    def test_registro_em_lote_bloqueia_propostas_abertas_sem_aprovacao(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        dados = {
            "fornecedor_id": str(self.fornecedor.id),
            f"preco_unitario_{self.requisicao_item.id}": "10,00",
        }
        sucesso, mensagem, _ = salvar_propostas_cotacao(dados, cotacao)
        self.assertTrue(sucesso, mensagem)

        sucesso, mensagem, _ = salvar_propostas_cotacao(dados, cotacao)

        self.assertFalse(sucesso)
        self.assertIn("Ja existe proposta deste fornecedor", mensagem)
        self.assertEqual(1, SuprimentosCotacaoProposta.query.filter_by(cotacao_id=cotacao.id).count())

    def test_pagamento_e_cadastrado_na_cotacao_e_nao_nas_propostas(self):
        cartao = FinanceiroCartaoCredito(
            nome="Cartao Compras",
            banco="Banco Teste",
            ultimos_4_digitos="4321",
            dia_fechamento=10,
            dia_vencimento=20,
            ativo=True,
        )
        db.session.add(cartao)
        db.session.commit()

        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        sucesso, mensagem = salvar_pagamento_cotacao(
            cotacao,
            {
                "tipo_pagamento_financeiro": "Cartao de Credito",
                "forma_pagamento_financeiro": "Boleto",
                "modalidade_pagamento": "À vista",
                "cartao_credito_id": str(cartao.id),
            },
        )
        self.assertTrue(sucesso, mensagem)
        sucesso, mensagem, propostas = salvar_propostas_cotacao(
            {
                "fornecedor_id": str(self.fornecedor.id),
                f"preco_unitario_{self.requisicao_item.id}": "15,00",
                "forma_pagamento": "Cartao de Credito",
                "cartao_credito_id": str(cartao.id),
            },
            cotacao,
        )

        self.assertTrue(sucesso, mensagem)
        self.assertEqual("Cartao de Credito", cotacao.tipo_pagamento_financeiro)
        self.assertEqual("Cartao de Credito", cotacao.forma_pagamento_financeiro)
        self.assertEqual(cartao.id, cotacao.cartao_credito_id)
        self.assertEqual("À vista", cotacao.modalidade_pagamento)
        self.assertIsNone(propostas[0].forma_pagamento)
        self.assertIsNone(propostas[0].cartao_credito_id)


    def test_cotacao_aprovada_sem_oc_permite_complementar_pagamento(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        cotacao.status = STATUS_COTACAO_APROVADA
        db.session.commit()

        self.assertTrue(cotacao_pode_editar_pagamento(cotacao))
        sucesso, mensagem = salvar_pagamento_cotacao(
            cotacao,
            {
                "tipo_pagamento_financeiro": "Faturado",
                "forma_pagamento_financeiro": "Boleto",
                "modalidade_pagamento": "À vista",
            },
        )

        self.assertTrue(sucesso, mensagem)
        self.assertEqual(STATUS_COTACAO_APROVADA, cotacao.status)
        self.assertEqual("Faturado", cotacao.tipo_pagamento_financeiro)
        self.assertEqual("Boleto", cotacao.forma_pagamento_financeiro)
        self.assertEqual("À vista", cotacao.modalidade_pagamento)


    def test_pagamento_parcelado_exige_quantidade_e_informa_valores_na_aprovacao(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)

        sucesso, mensagem = salvar_pagamento_cotacao(
            cotacao,
            {
                "tipo_pagamento_financeiro": "Faturado",
                "forma_pagamento_financeiro": "Boleto",
                "modalidade_pagamento": "Parcelado",
                "quantidade_parcelas": "1",
            },
        )
        self.assertFalse(sucesso)
        self.assertEqual("Informe pelo menos 2 parcelas para pagamento parcelado.", mensagem)

        sucesso, mensagem = salvar_pagamento_cotacao(
            cotacao,
            {
                "tipo_pagamento_financeiro": "Faturado",
                "forma_pagamento_financeiro": "Boleto",
                "modalidade_pagamento": "Parcelado",
                "quantidade_parcelas": "3",
            },
        )
        self.assertTrue(sucesso, mensagem)
        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)
        self.assertTrue(sucesso, mensagem)

        mensagem_aprovacao = gerar_mensagem_whatsapp_aprovacao_cotacao(cotacao)
        self.assertIn("Modalidade de pagamento: Parcelado", mensagem_aprovacao)
        self.assertIn("Quantidade de parcelas: 3", mensagem_aprovacao)
        self.assertIn(
            "Valor das parcelas: 2x de R$ 10,33; ultima parcela de R$ 10,34",
            mensagem_aprovacao,
        )

    def test_registro_em_lote_substitui_proposta_selecionada_sem_bloquear(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        dados = {
            "fornecedor_id": str(self.fornecedor.id),
            f"preco_unitario_{self.requisicao_item.id}": "10,00",
        }
        _, _, propostas = salvar_propostas_cotacao(dados, cotacao)
        proposta = propostas[0]
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)

        sucesso, mensagem, propostas_atualizadas = salvar_propostas_cotacao(
            {
                **dados,
                f"preco_unitario_{self.requisicao_item.id}": "12,00",
            },
            cotacao,
        )

        self.assertTrue(sucesso, mensagem)
        self.assertEqual(1, len(propostas_atualizadas))
        self.assertEqual(Decimal("12.00"), propostas_atualizadas[0].preco_unitario)
        self.assertFalse(propostas_atualizadas[0].selecionada)

    def test_nao_encerra_sem_proposta_e_encerra_com_proposta(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        sucesso, mensagem = encerrar_cotacao(cotacao)

        self.assertFalse(sucesso)
        self.assertEqual("Registre ao menos uma proposta antes de encerrar.", mensagem)

        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15",
            },
            cotacao,
        )
        sucesso, mensagem = encerrar_cotacao(cotacao)

        self.assertTrue(sucesso)
        self.assertEqual("Cotacao encerrada com sucesso.", mensagem)
        self.assertEqual(STATUS_COTACAO_ENCERRADA, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_APROVADA, cotacao.requisicao.status)

    def test_cancela_cotacao(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        sucesso, mensagem = cancelar_cotacao(cotacao)

        self.assertTrue(sucesso)
        self.assertEqual("Cotacao cancelada com sucesso.", mensagem)
        self.assertEqual(STATUS_COTACAO_CANCELADA, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_CANCELADA, cotacao.requisicao.status)

    def test_detalhes_mostra_preco_unitario_com_simbolo_real(self):
        self._liberar_usuario(visualizar=True, editar=True)
        self._autenticar(self.usuario)
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"R$", resposta.data)
        self.assertIn(b"R$ 15,50", resposta.data)
        self.assertIn(b"R$ 31,00", resposta.data)

    def test_detalhes_exibe_frete_como_item_e_total_por_fornecedor(self):
        self._liberar_usuario(visualizar=True, editar=True)
        self._autenticar(self.usuario)
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,00",
                "valor_frete": "25,00",
            },
            cotacao,
        )

        grupos = grupos_propostas_detalhes_cotacao(cotacao)
        self.assertEqual(1, len(grupos))
        self.assertEqual("Frete", grupos[0]["linhas"][-1]["descricao"])
        self.assertEqual(Decimal("1"), grupos[0]["linhas"][-1]["quantidade"])
        self.assertEqual(Decimal("55.00"), grupos[0]["total"])

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"<th>Total da proposta</th>", resposta.data)
        self.assertNotIn(b"<h2>Frete por fornecedor</h2>", resposta.data)
        self.assertNotIn(b"<th>Frete da proposta</th>", resposta.data)
        self.assertIn(b">Frete</td>", resposta.data)
        self.assertIn(b">1 UN</td>", resposta.data)
        self.assertIn(b"R$ 55,00", resposta.data)

    def test_detalhes_mostra_envio_para_fornecedores(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        self._autenticar(self.admin)

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"Enviar requisicao aos fornecedores", resposta.data)
        self.assertIn(b"Enviar WhatsApp", resposta.data)
        self.assertIn(b"Enviar e-mail", resposta.data)
        self.assertIn(b"FORNECEDOR TESTE LTDA", resposta.data)

    def test_detalhes_exibe_fornecedor_ativo_no_registro_da_proposta(self):
        fornecedor_sem_vinculo = SuprimentosFornecedor(
            razao_social="FORNECEDOR CADASTRADO LTDA",
            tipo_pessoa="juridica",
            cnpj_cpf="50873397000156",
            ativo=True,
        )
        db.session.add(fornecedor_sem_vinculo)
        db.session.commit()
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        self._autenticar(self.admin)

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"FORNECEDOR CADASTRADO LTDA", resposta.data)

    def test_gera_mensagem_whatsapp_para_fornecedor_receber_proposta(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        fornecedores = fornecedores_disponiveis_para_cotacao(cotacao)
        mensagem = gerar_mensagem_solicitacao_cotacao_fornecedor(cotacao, self.fornecedor)
        sucesso, texto_mensagem, link = gerar_link_whatsapp_solicitacao_cotacao_fornecedor(
            cotacao,
            self.fornecedor,
        )

        self.assertIn(self.fornecedor, fornecedores)
        self.assertIn(f"Cotacao: {cotacao.numero}", mensagem)
        self.assertIn(f"Requisicao: {self.requisicao.numero}", mensagem)
        self.assertIn("FILTRO DE OLEO", mensagem)
        self.assertIn("preco unitario", mensagem)
        self.assertTrue(sucesso)
        self.assertEqual("Link do WhatsApp gerado com sucesso.", texto_mensagem)
        self.assertTrue(link.startswith("https://wa.me/5513999998888?text="))

    def test_rota_whatsapp_fornecedor_abre_link(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        self._autenticar(self.admin)

        resposta = self.client.post(
            f"/suprimentos/cotacoes/{cotacao.id}/fornecedor/whatsapp",
            data={"fornecedor_id": str(self.fornecedor.id)},
        )

        self.assertEqual(302, resposta.status_code)
        self.assertTrue(resposta.headers["Location"].startswith("https://wa.me/5513999998888?text="))

    def test_rota_email_fornecedor_abre_outlook_sem_smtp(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        self._autenticar(self.admin)

        resposta = self.client.post(
            f"/suprimentos/cotacoes/{cotacao.id}/fornecedor/email",
            data={"fornecedor_id": str(self.fornecedor.id)},
        )

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"Abrir e-mail no Outlook", resposta.data)
        self.assertIn(b"mailto:fornecedor@teste.com?", resposta.data)

    def test_envia_email_fornecedor_automaticamente_quando_smtp_configurado(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        import app.services.suprimentos_service as service

        smtp_original = service.smtp_configurado
        enviar_original = service.enviar_email
        chamados = []
        service.smtp_configurado = lambda: True
        service.enviar_email = lambda destinatario, assunto, corpo: chamados.append(
            (destinatario, assunto, corpo)
        ) or (True, None)

        try:
            sucesso, mensagem, link = enviar_email_solicitacao_cotacao_fornecedor(cotacao, self.fornecedor)
        finally:
            service.smtp_configurado = smtp_original
            service.enviar_email = enviar_original

        self.assertTrue(sucesso)
        self.assertEqual("E-mail enviado automaticamente ao fornecedor.", mensagem)
        self.assertIsNone(link)
        self.assertEqual("fornecedor@teste.com", chamados[0][0])
        self.assertIn(cotacao.numero, chamados[0][1])
        self.assertIn("FILTRO DE OLEO", chamados[0][2])

    def test_monta_mapa_comparativo_destacando_melhores_criterios(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
                "prazo_entrega_dias": "5",
            },
            cotacao,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor_b.id),
                "preco_unitario": "14,00",
                "prazo_entrega_dias": "8",
            },
            cotacao,
        )

        mapa = montar_mapa_comparativo_cotacao(cotacao)
        grupo = mapa["grupos"][0]

        self.assertEqual(1, mapa["totais"]["itens"])
        self.assertEqual(1, mapa["totais"]["itens_com_proposta"])
        self.assertEqual(2, mapa["totais"]["propostas"])
        self.assertEqual(Decimal("14.00"), grupo["menor_preco"])
        self.assertEqual(Decimal("28.00000"), grupo["menor_total"])
        self.assertEqual(5, grupo["menor_prazo"])

        linha_fornecedor_b = next(
            linha
            for linha in grupo["propostas"]
            if linha["proposta"].fornecedor_id == self.fornecedor_b.id
        )
        linha_fornecedor_a = next(
            linha
            for linha in grupo["propostas"]
            if linha["proposta"].fornecedor_id == self.fornecedor.id
        )

        self.assertTrue(linha_fornecedor_b["menor_preco"])
        self.assertTrue(linha_fornecedor_b["menor_total"])
        self.assertFalse(linha_fornecedor_b["menor_prazo"])
        self.assertTrue(linha_fornecedor_a["menor_prazo"])

    def test_mapa_comparativo_renderiza_destaques_sem_escolher_vencedor(self):
        self._liberar_usuario(visualizar=True)
        self._autenticar(self.usuario)
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
                "prazo_entrega_dias": "5",
            },
            cotacao,
        )

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}/mapa-comparativo")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"Mapa comparativo", resposta.data)
        self.assertIn(b"Menor preco", resposta.data)
        self.assertIn(b"Menor subtotal", resposta.data)
        self.assertIn(b"Enviar via WhatsApp para aprovacao", resposta.data)

    def test_mapa_comparativo_exibe_e_seleciona_frete(self):
        self._liberar_usuario(visualizar=True, editar=True)
        self._autenticar(self.usuario)
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
                "valor_frete": "25,00",
            },
            cotacao,
        )
        salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor_b.id),
                "preco_unitario": "14,00",
                "valor_frete": "10,00",
            },
            cotacao,
        )

        mapa = montar_mapa_comparativo_cotacao(cotacao)
        self.assertEqual(Decimal("10.00"), mapa["frete"]["menor_frete"])
        self.assertEqual(2, len(mapa["frete"]["linhas"]))

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}/mapa-comparativo")

        self.assertEqual(200, resposta.status_code)
        self.assertIn(b"<h2>Frete</h2>", resposta.data)
        self.assertIn(b"Quantidade: 1 UN", resposta.data)
        self.assertIn(b"Menor frete", resposta.data)
        self.assertIn(b"name=\"frete_fornecedor_id\"", resposta.data)

        resposta = self.client.post(
            f"/suprimentos/cotacoes/{cotacao.id}/selecionar-vencedor",
            data={"frete_fornecedor_id": str(self.fornecedor_b.id)},
        )

        self.assertEqual(302, resposta.status_code)
        db.session.refresh(cotacao)
        self.assertEqual(self.fornecedor_b.id, cotacao.frete_fornecedor_id)

        resposta = self.client.get(f"/suprimentos/cotacoes/{cotacao.id}/mapa-comparativo")
        self.assertIn(b"Frete selecionado com sucesso", resposta.data)
        self.assertIn(b"Selecionada", resposta.data)

    def test_seleciona_vencedor_e_exige_justificativa_quando_nao_e_menor_preco(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta_a = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        _, _, proposta_b = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor_b.id),
                "preco_unitario": "14,00",
            },
            cotacao,
        )

        sucesso, mensagem, _ = selecionar_proposta_vencedora(
            {"proposta_id": str(proposta_a.id)},
            cotacao,
            self.admin,
        )

        self.assertFalse(sucesso)
        self.assertEqual("Informe a justificativa para escolher proposta acima do menor preco.", mensagem)

        sucesso, mensagem, proposta = selecionar_proposta_vencedora(
            {
                "proposta_id": str(proposta_a.id),
                "justificativa_selecao": "melhor prazo de entrega",
            },
            cotacao,
            self.admin,
        )

        self.assertTrue(sucesso)
        self.assertEqual("Proposta vencedora selecionada com sucesso.", mensagem)
        self.assertTrue(proposta.selecionada)
        self.assertEqual("MELHOR PRAZO DE ENTREGA", proposta.justificativa_selecao)
        self.assertFalse(proposta_b.selecionada)

    def test_envia_para_aprovacao_somente_com_vencedor_em_todos_os_itens(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )

        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)

        self.assertFalse(sucesso)
        self.assertEqual(
            "Selecione uma proposta vencedora para todos os itens antes de enviar para aprovacao.",
            mensagem,
        )

        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)
        self.assertFalse(sucesso)
        self.assertEqual("Informe o tipo de pagamento da cotacao antes de enviar para aprovacao.", mensagem)
        cotacao.tipo_pagamento_financeiro = "Faturado"
        db.session.commit()
        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)
        self.assertFalse(sucesso)
        self.assertEqual("Informe a forma de pagamento da cotacao antes de enviar para aprovacao.", mensagem)
        cotacao.forma_pagamento_financeiro = "Boleto"
        db.session.commit()
        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)
        self.assertFalse(sucesso)
        self.assertEqual("Informe a modalidade de pagamento da cotacao antes de enviar para aprovacao.", mensagem)
        self._definir_pagamento_cotacao(cotacao)
        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)

        self.assertTrue(sucesso)
        self.assertEqual("Cotacao enviada para aprovacao com sucesso.", mensagem)
        self.assertEqual(STATUS_COTACAO_EM_APROVACAO, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_ENVIADA, cotacao.requisicao.status)
        self.assertIsNotNone(cotacao.enviada_aprovacao_em)
        self.assertEqual(self.admin.id, cotacao.aprovador_usuario_id)
        self.assertEqual(self.alcada.id, cotacao.alcada_aprovacao_id)

        mensagem_whatsapp = gerar_mensagem_whatsapp_aprovacao_cotacao(cotacao)
        sucesso_link, mensagem_link, link = gerar_link_whatsapp_aprovacao_cotacao(cotacao)

        self.assertIn(f"Cotacao: {cotacao.numero}", mensagem_whatsapp)
        self.assertIn("Valor total: R$ 31,00", mensagem_whatsapp)
        self.assertIn("Equipe: Equipe Demo", mensagem_whatsapp)
        self.assertIn("Placa do veiculo: ABC1D23", mensagem_whatsapp)
        self.assertIn("Justificativa: COMPRAR FILTROS", mensagem_whatsapp)
        self.assertIn("Observacoes: MANUTENCAO PREVENTIVA", mensagem_whatsapp)
        self.assertIn("Tipo de pagamento: Faturado", mensagem_whatsapp)
        self.assertIn("Forma de pagamento: Boleto", mensagem_whatsapp)
        self.assertIn("Modalidade de pagamento: À vista", mensagem_whatsapp)
        self.assertIn("Valor a vista: R$ 31,00", mensagem_whatsapp)
        self.assertIn("FORNECEDOR TESTE LTDA", mensagem_whatsapp)
        self.assertTrue(sucesso_link)
        self.assertEqual("Link do WhatsApp gerado com sucesso.", mensagem_link)
        self.assertTrue(link.startswith("https://wa.me/5513999990001?text="))

    def test_rota_whatsapp_envia_cotacao_para_aprovacao_e_abre_link(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        self._definir_pagamento_cotacao(cotacao)
        self._autenticar(self.admin)

        resposta_pagamento = self.client.post(
            f"/suprimentos/cotacoes/{cotacao.id}/pagamento",
            data={
                "tipo_pagamento_financeiro": "Faturado",
                "forma_pagamento_financeiro": "Boleto",
                "modalidade_pagamento": "À vista",
            },
        )
        self.assertEqual(302, resposta_pagamento.status_code)

        resposta = self.client.post(f"/suprimentos/cotacoes/{cotacao.id}/whatsapp-aprovacao")

        self.assertEqual(302, resposta.status_code)
        self.assertTrue(resposta.headers["Location"].startswith("https://wa.me/5513999990001?text="))
        db.session.refresh(cotacao)
        self.assertEqual(STATUS_COTACAO_EM_APROVACAO, cotacao.status)
        self.assertEqual(self.admin.id, cotacao.aprovador_usuario_id)

    def test_envio_para_aprovacao_exige_alcada_configurada(self):
        db.session.delete(self.alcada)
        db.session.commit()
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        self._definir_pagamento_cotacao(cotacao)

        sucesso, mensagem = enviar_cotacao_para_aprovacao(cotacao, self.admin)

        self.assertFalse(sucesso)
        self.assertEqual("Nao existe aprovador configurado para este valor de proposta.", mensagem)
        self.assertEqual(STATUS_COTACAO_ABERTA, cotacao.status)

    def test_aprova_cotacao_sem_gerar_ordem_de_compra(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        self._definir_pagamento_cotacao(cotacao)
        enviar_cotacao_para_aprovacao(cotacao, self.admin)

        sucesso, mensagem = aprovar_cotacao(
            cotacao,
            self.admin,
            {"observacoes_aprovacao": "aprovado dentro da alcada"},
        )

        self.assertTrue(sucesso)
        self.assertEqual("Cotacao aprovada com sucesso.", mensagem)
        self.assertEqual(STATUS_COTACAO_APROVADA, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_APROVADA, cotacao.requisicao.status)
        self.assertEqual(self.admin.id, cotacao.aprovada_por_usuario_id)
        self.assertEqual("APROVADO DENTRO DA ALCADA", cotacao.observacoes_aprovacao)

    def test_somente_aprovador_da_alcada_aprova_cotacao(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        self._definir_pagamento_cotacao(cotacao)
        enviar_cotacao_para_aprovacao(cotacao, self.admin)

        sucesso, mensagem = aprovar_cotacao(cotacao, self.usuario, {"observacoes_aprovacao": "aprovado"})

        self.assertFalse(sucesso)
        self.assertEqual("Somente o aprovador definido pela alcada pode aprovar esta cotacao.", mensagem)
        self.assertEqual(STATUS_COTACAO_EM_APROVACAO, cotacao.status)

    def test_reprova_cotacao_e_libera_para_ajustes(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        self._definir_pagamento_cotacao(cotacao)
        enviar_cotacao_para_aprovacao(cotacao, self.admin)

        sucesso, mensagem = reprovar_cotacao(cotacao, self.admin, {})

        self.assertFalse(sucesso)
        self.assertEqual("Informe a justificativa da reprovacao.", mensagem)

        sucesso, mensagem = reprovar_cotacao(
            cotacao,
            self.admin,
            {"observacoes_aprovacao": "negociar prazo"},
        )

        self.assertTrue(sucesso)
        self.assertEqual("Cotacao reprovada e liberada para ajustes.", mensagem)
        self.assertEqual(STATUS_COTACAO_REPROVADA, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_CANCELADA, cotacao.requisicao.status)
        self.assertTrue(cotacao.pode_editar)

    def test_requisicao_volta_para_enviada_quando_cotacao_reprovada_e_reaberta(self):
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )
        _, _, proposta = salvar_proposta_cotacao(
            {
                "requisicao_item_id": str(self.requisicao_item.id),
                "fornecedor_id": str(self.fornecedor.id),
                "preco_unitario": "15,50",
            },
            cotacao,
        )
        selecionar_proposta_vencedora({"proposta_id": str(proposta.id)}, cotacao, self.admin)
        self._definir_pagamento_cotacao(cotacao)
        enviar_cotacao_para_aprovacao(cotacao, self.admin)
        reprovar_cotacao(
            cotacao,
            self.admin,
            {"observacoes_aprovacao": "negociar prazo"},
        )

        self.assertEqual(STATUS_REQUISICAO_CANCELADA, cotacao.requisicao.status)

        sucesso, mensagem, _ = selecionar_proposta_vencedora(
            {"proposta_id": str(proposta.id)},
            cotacao,
            self.admin,
        )

        self.assertTrue(sucesso)
        self.assertEqual("Proposta vencedora selecionada com sucesso.", mensagem)
        self.assertEqual(STATUS_COTACAO_ABERTA, cotacao.status)
        self.assertEqual(STATUS_REQUISICAO_ENVIADA, cotacao.requisicao.status)

    def test_rota_aprovacao_exige_permissao_de_aprovar(self):
        self._liberar_usuario(visualizar=True, editar=True)
        self._autenticar(self.usuario)
        _, _, cotacao = salvar_cotacao(
            {"requisicao_id": str(self.requisicao.id)},
            self.admin,
        )

        resposta = self.client.post(f"/suprimentos/cotacoes/{cotacao.id}/aprovar")

        self.assertEqual(302, resposta.status_code)
        self.assertIn("/acesso-negado", resposta.headers["Location"])


if __name__ == "__main__":
    unittest.main()

