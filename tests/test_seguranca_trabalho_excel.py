from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from openpyxl import load_workbook

from app.services.seguranca_trabalho_excel_service import gerar_excel_entregas_epi


def test_excel_entregas_epi():
    colaborador = SimpleNamespace(id=1, matricula="1078", nome="Colaborador")
    item = SimpleNamespace(id=2, codigo_interno="002544", descricao="=Protetor",
                           unidade_medida=SimpleNamespace(sigla="UN"))
    entrega = SimpleNamespace(
        data_entrega=date(2026, 12, 22), colaborador=colaborador, item=item,
        tipo_material="EPI", quantidade=Decimal("1.250"), motivo_entrega="Desgaste",
        movimentacao_estoque=SimpleNamespace(documento_numero="ENT-EPI-001"),
        status="Ativa", entregue_por=None,
    )
    wb = load_workbook(gerar_excel_entregas_epi(
        [entrega], {"colaborador_id": "1", "item_id": "2", "tipo_material": "EPI"},
        [colaborador], [item],
    ))
    ws = wb["Entregas"]
    assert ws["A5"].value.date() == date(2026, 12, 22)
    assert ws["E5"].value == 1.25
    assert ws["F5"].value == "UN"
    assert ws["H5"].value == "ENT-EPI-001"
    assert ws.auto_filter.ref == "A4:J5"
    assert wb["Resumo"]["B6"].value == 1
    assert wb["Resumo"]["B7"].value == 1


def test_excel_entregas_epi_vazio():
    wb = load_workbook(gerar_excel_entregas_epi([], {}, [], []))
    assert wb["Entregas"].auto_filter.ref == "A4:J4"
    assert wb["Resumo"]["B6"].value == 0
