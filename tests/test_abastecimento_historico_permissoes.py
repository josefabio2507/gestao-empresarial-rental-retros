import unittest
from unittest.mock import patch

from app.services import operacao_abastecimento_service as service


class HistoricoAbastecimentoPermissaoTest(unittest.TestCase):
    def test_gestor_consulta_todo_historico_do_veiculo(self):
        with patch.object(service, "usuario_eh_administrador", return_value=False), \
             patch.object(service, "usuario_eh_gestor", return_value=True), \
             patch.object(service, "OperacaoAbastecimento") as model:
            service.listar_abastecimentos_veiculo_usuario(object(), 12)
            model.query.filter_by.assert_called_once_with(veiculo_id=12)

    def test_usuario_comum_mantem_filtro_por_colaborador(self):
        with patch.object(service, "usuario_eh_administrador", return_value=False), \
             patch.object(service, "usuario_eh_gestor", return_value=False), \
             patch.object(service, "colaborador_do_usuario") as colaborador, \
             patch.object(service, "OperacaoAbastecimento") as model:
            colaborador.return_value.id = 7
            service.listar_abastecimentos_veiculo_usuario(object(), 12)
            model.query.filter_by.return_value.filter_by.assert_called_once_with(colaborador_id=7)
