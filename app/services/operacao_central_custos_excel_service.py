from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.utils.datas import agora_brasil


def gerar_excel_custos_ativos(dados, inicio=None, fim=None):
    """Exporta os mesmos totais e indicadores do relatório geral da Central."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Custos dos ativos"
    ws.merge_cells("A1:L1")
    ws["A1"] = "Central de Custos | Veículos e equipamentos ativos"
    ws["A1"].font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="082C52")
    ws.row_dimensions[1].height = 28
    ws.merge_cells("A2:L2")
    periodo = f'{inicio.strftime("%d/%m/%Y") if inicio else "Início"} a {fim.strftime("%d/%m/%Y") if fim else "Atual"}'
    ws["A2"] = f"Período de referência: {periodo}"
    ws["A2"].font = Font(name="Calibri", italic=True, color="17324D")
    cabecalhos = (
        "Identificação", "Descrição", "Abastecimento", "Uso no período",
        "Unidade de uso", "Consumo", "Unidade de consumo", "Custo por km/h",
        "Manutenção", "Multas", "Impostos e taxas", "Total",
    )
    for coluna, titulo in enumerate(cabecalhos, 1):
        celula = ws.cell(4, coluna, titulo)
        celula.font = Font(name="Calibri", bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="082C52")
        celula.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[4].height = 30

    moeda = '"R$" #,##0.00'
    formatos_moeda = (3, 8, 9, 10, 11, 12)
    for linha_num, linha in enumerate(dados["linhas"], 5):
        veiculo = linha["veiculo"]
        ind = linha["indicadores"]
        valores = (
            str(veiculo.identificacao or ""), str(veiculo.descricao or ""),
            linha["abastecimento"], ind["uso_periodo"], ind["unidade_uso"],
            ind["consumo_por_litro"], ind["unidade_consumo"], ind["custo_por_unidade"],
            linha["manutencao"], linha["multas"], linha["impostos_taxas"], linha["total_geral"],
        )
        for coluna, valor in enumerate(valores, 1):
            celula = ws.cell(linha_num, coluna)
            if isinstance(valor, str):
                celula.value = valor
                celula.data_type = "s"
            else:
                celula.value = float(valor) if valor is not None else None
            if linha_num % 2 == 0:
                celula.fill = PatternFill("solid", fgColor="F1F5F9")
            if coluna in formatos_moeda:
                celula.number_format = moeda
            elif coluna in (4, 6):
                celula.number_format = '#,##0.00'

    ultima = 4 + len(dados["linhas"])
    ws.auto_filter.ref = f"A4:L{max(4, ultima)}"
    total_linha = ultima + 1
    ws.cell(total_linha, 1, "TOTAIS")
    for coluna, chave in ((3, "abastecimento"), (9, "manutencao"), (10, "multas"), (11, "impostos_taxas")):
        ws.cell(total_linha, coluna, float(dados["totais"][chave]))
    ws.cell(total_linha, 12, float(dados["total_geral"]))
    for celula in ws[total_linha]:
        celula.font = Font(name="Calibri", bold=True, color="082C52")
        celula.fill = PatternFill("solid", fgColor="DCE8F3")
        if celula.column in (3, 9, 10, 11, 12):
            celula.number_format = moeda
    for coluna, largura in enumerate((19, 36, 19, 17, 17, 15, 20, 19, 19, 19, 20, 20), 1):
        ws.column_dimensions[get_column_letter(coluna)].width = largura
    ws.freeze_panes = "C5"
    ws.sheet_view.showGridLines = False
    ws.print_title_rows = "1:4"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    arquivo = BytesIO()
    wb.save(arquivo)
    arquivo.seek(0)
    return arquivo


def nome_excel_custos_ativos():
    return f"custos_geral_ativos_{agora_brasil().strftime('%Y%m%d_%H%M%S')}.xlsx"
