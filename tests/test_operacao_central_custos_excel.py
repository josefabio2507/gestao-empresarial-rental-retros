from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from openpyxl import load_workbook

from app.services.operacao_central_custos_excel_service import gerar_excel_custos_ativos


def test_excel_custos_ativos_preserva_valores_e_periodo():
    linha = {
        "veiculo": SimpleNamespace(identificacao="QXN5F52", descricao="=texto"),
        "indicadores": {
            "uso_periodo": Decimal("100"), "unidade_uso": "km",
            "consumo_por_litro": None, 
            "custo_por_unidade": Decimal("2.5"),
        },
        "abastecimento": Decimal("250"), "manutencao": Decimal("10"),
        "multas": Decimal("419.08"), "impostos_taxas": Decimal("0"),
        "total_geral": Decimal("679.08"),
    }
    dados = {
        "linhas": [linha],
        "totais": {k: linha[k] for k in ("abastecimento", "manutencao", "multas", "impostos_taxas")},
        "total_geral": linha["total_geral"],
    }
    arquivo = gerar_excel_custos_ativos(dados, date(2026, 9, 1), date(2026, 11, 30))
    ws = load_workbook(arquivo).active
    assert "01/09/2026 a 30/11/2026" in ws["A2"].value
    assert ws["A5"].value == "QXN5F52"
    assert ws["B5"].data_type == "s"
    assert ws["I5"].value == ws["I6"].value == 419.08
    assert ws["K6"].value == 679.08
    assert ws["F5"].value is None
    assert ws["G4"].value == "Custo por km/h"
    assert ws.max_column == 11
    assert ws.auto_filter.ref == "A4:K5"
    assert ws.freeze_panes == "C5"
