from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.utils.datas import agora_brasil


def gerar_excel_entregas_epi(entregas, filtros, colaboradores, itens):
    wb = Workbook()
    ws = wb.active
    ws.title = "Entregas"
    ws.merge_cells("A1:J1")
    ws["A1"] = "Relatório de EPIs e Uniformes"
    ws["A1"].font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="082C52")
    ws.row_dimensions[1].height = 28
    ws["A2"] = "Histórico de entregas registradas aos colaboradores"
    ws["A2"].font = Font(name="Calibri", italic=True, color="17324D")
    cabecalhos = ("Data", "Colaborador", "Item", "Tipo", "Quantidade",
                  "Unidade", "Motivo", "Documento", "Status", "Entregue por")
    for coluna, titulo in enumerate(cabecalhos, 1):
        celula = ws.cell(4, coluna, titulo)
        celula.font = Font(name="Calibri", bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="082C52")
        celula.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[4].height = 28

    for numero, entrega in enumerate(entregas, 5):
        unidade = getattr(getattr(entrega.item, "unidade_medida", None), "sigla", "") or ""
        documento = getattr(getattr(entrega, "movimentacao_estoque", None), "documento_numero", "") or ""
        responsavel = getattr(getattr(entrega, "entregue_por", None), "nome", "") or ""
        valores = (
            entrega.data_entrega,
            f"{entrega.colaborador.matricula} - {entrega.colaborador.nome}",
            f"{entrega.item.codigo_interno or '-'} - {entrega.item.descricao}",
            entrega.tipo_material,
            float(entrega.quantidade) if entrega.quantidade is not None else None,
            unidade, entrega.motivo_entrega, documento, entrega.status, responsavel,
        )
        for coluna, valor in enumerate(valores, 1):
            celula = ws.cell(numero, coluna)
            celula.value = valor
            if isinstance(valor, str):
                celula.data_type = "s"
            if numero % 2 == 0:
                celula.fill = PatternFill("solid", fgColor="F1F5F9")
        ws.cell(numero, 1).number_format = "dd/mm/yyyy"
        ws.cell(numero, 5).number_format = "#,##0.000"

    ws.auto_filter.ref = f"A4:J{max(4, 4 + len(entregas))}"
    for coluna, largura in enumerate((15, 38, 46, 15, 17, 14, 24, 22, 17, 36), 1):
        ws.column_dimensions[get_column_letter(coluna)].width = largura
    ws.freeze_panes = "C5"
    ws.sheet_view.showGridLines = False

    resumo = wb.create_sheet("Resumo")
    colaborador = next((c for c in colaboradores if str(c.id) == str(filtros.get("colaborador_id"))), None)
    item = next((i for i in itens if str(i.id) == str(filtros.get("item_id"))), None)
    ativas = sum(1 for entrega in entregas if entrega.status == "Ativa")
    linhas_resumo = (
        ("Relatório", "EPIs e Uniformes"),
        ("Gerado em", agora_brasil().strftime("%d/%m/%Y %H:%M")),
        ("Colaborador", f"{colaborador.matricula} - {colaborador.nome}" if colaborador else filtros.get("colaborador_id") or "Todos"),
        ("Item", f"{item.codigo_interno or '-'} - {item.descricao}" if item else filtros.get("item_id") or "Todos"),
        ("Tipo", filtros.get("tipo_material") or "Todos"),
        ("Entregas", len(entregas)),
        ("Ativas", ativas),
        ("Canceladas", len(entregas) - ativas),
    )
    for numero, (rotulo, valor) in enumerate(linhas_resumo, 1):
        resumo.cell(numero, 1, rotulo).font = Font(name="Calibri", bold=True, color="082C52")
        celula = resumo.cell(numero, 2, valor)
        if isinstance(valor, str):
            celula.data_type = "s"
    resumo.column_dimensions["A"].width = 22
    resumo.column_dimensions["B"].width = 55
    resumo.sheet_view.showGridLines = False
    arquivo = BytesIO()
    wb.save(arquivo)
    arquivo.seek(0)
    return arquivo


def nome_arquivo_entregas_epi_excel():
    return f"relatorio_epis_uniformes_{agora_brasil().strftime('%Y%m%d_%H%M%S')}.xlsx"
