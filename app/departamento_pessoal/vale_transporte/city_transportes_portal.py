from dataclasses import dataclass
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from pathlib import Path
from zoneinfo import ZoneInfo


PORTAL_URL_PADRAO = "https://webclient.citymais.com.br/wfm_Home.aspx"
FUSO_BRASIL = ZoneInfo("America/Sao_Paulo")
logger = logging.getLogger(__name__)


class CityTransportesPortalErro(RuntimeError):
    """Erro controlado no login, importação ou conferência do Portal City."""

    def __init__(self, mensagem, *, envio_iniciado=False):
        super().__init__(mensagem)
        self.envio_iniciado = envio_iniciado


@dataclass(frozen=True)
class RegistroHistoricoCity:
    numero: str
    data_pedido: date
    valor: Decimal
    status: str


@dataclass(frozen=True)
class ResultadoEnvioCity:
    numero_pedido: str
    status_portal: str
    enviado_em: datetime


@dataclass(frozen=True)
class ArquivoPortalCity:
    conteudo: bytes
    nome_arquivo: str
    mime_type: str


def _contextos(page):
    yield page
    for frame in page.frames:
        if frame != page.main_frame:
            yield frame


def _visivel(page, seletores):
    for contexto in _contextos(page):
        for seletor in seletores:
            try:
                candidatos = contexto.locator(seletor)
                for indice in range(candidatos.count()):
                    candidato = candidatos.nth(indice)
                    if candidato.is_visible():
                        return candidato
            except Exception:
                continue
    return None


def _clicar(page, seletores, descricao):
    alvo = _visivel(page, seletores)
    if alvo is None:
        raise CityTransportesPortalErro(
            f"Não foi possível localizar {descricao} no Portal City."
        )
    alvo.click()


def _clicar_texto(page, texto, descricao=None):
    for contexto in _contextos(page):
        try:
            candidatos = contexto.get_by_text(texto, exact=True)
            for indice in range(candidatos.count()):
                alvo = candidatos.nth(indice)
                if alvo.is_visible():
                    alvo.click()
                    return
        except Exception:
            continue
    raise CityTransportesPortalErro(
        f"Não foi possível localizar {descricao or texto} no Portal City."
    )


def _preencher(page, seletores, valor, descricao):
    alvo = _visivel(page, seletores)
    if alvo is None:
        raise CityTransportesPortalErro(
            f"Não foi possível localizar o campo de {descricao} no Portal City."
        )
    alvo.fill(str(valor))


def _fechar_aviso_status_cartoes(page):
    """Fecha o aviso inicial do Portal City, quando exibido após o login."""
    for contexto in _contextos(page):
        try:
            titulo = contexto.get_by_text("Status dos cartões", exact=False)
            if not any(titulo.nth(i).is_visible() for i in range(titulo.count())):
                continue
            fechar = contexto.get_by_text("Fechar", exact=True)
            for indice in range(fechar.count()):
                alvo = fechar.nth(indice)
                if alvo.is_visible():
                    alvo.click()
                    return True
        except Exception:
            continue
    return False


def _autenticar(page, documento, senha, portal_url, timeout_ms):
    page.set_default_timeout(timeout_ms)
    page.goto(portal_url, wait_until="domcontentloaded")
    senha_input = _visivel(page, ("input[type='password']",))
    if senha_input is None:
        raise CityTransportesPortalErro(
            "A tela de login do Portal City não foi carregada."
        )
    _preencher(
        page,
        (
            "input[id*='Doc' i]:not([type='password'])",
            "input[name*='Doc' i]:not([type='password'])",
            "input[type='text']",
            "input:not([type])",
        ),
        documento,
        "número do documento",
    )
    senha_input.fill(senha)
    try:
        _clicar(
            page,
            (
                "input[type='submit']",
                "button[type='submit']",
                "input[type='image']",
                "input[type='button'][value*='OK' i]",
                "input[value*='OK' i]",
                "button:has-text('OK')",
                "a:has-text('OK')",
                "[role='button']:has-text('OK')",
                "button:has-text('Entrar')",
            ),
            "o botão de entrada",
        )
    except CityTransportesPortalErro:
        _clicar_texto(page, "OK", "o botão OK")
    limite = max(1, timeout_ms // 200)
    for _ in range(limite):
        _fechar_aviso_status_cartoes(page)
        menu_visivel = False
        for contexto in _contextos(page):
            try:
                if contexto.get_by_text("Pedidos", exact=True).first.is_visible():
                    menu_visivel = True
                    break
            except Exception:
                continue
        if menu_visivel:
            # Aguarda avisos carregados logo após a tela principal do Portal.
            page.wait_for_timeout(750)
            if _fechar_aviso_status_cartoes(page):
                continue
            return
        page.wait_for_timeout(200)
    raise CityTransportesPortalErro(
        "O login no Portal City não foi confirmado. Confira o Nº Doc e Senha."
    )


def _abrir_historico(page, timeout_ms):
    try:
        _clicar_texto(page, "Histórico de Pedidos", "Pedidos > Histórico de Pedidos")
    except CityTransportesPortalErro:
        _clicar_texto(page, "Pedidos", "menu Pedidos")
        _clicar_texto(page, "Histórico de Pedidos", "Pedidos > Histórico de Pedidos")
    _aguardar_historico(page, timeout_ms)


def _aguardar_historico(page, timeout_ms):
    limite = max(1, timeout_ms // 200)
    for _ in range(limite):
        for contexto in _contextos(page):
            try:
                texto = contexto.locator("body").inner_text()
                if "Data do Pedido" in texto and "Status" in texto and "Valor" in texto:
                    return
            except Exception:
                continue
        page.wait_for_timeout(200)
    raise CityTransportesPortalErro(
        "A tela Pedidos > Histórico de Pedidos não foi carregada no Portal City."
    )


def _valor_monetario(texto):
    texto = str(texto or "").replace("R$", "").replace(" ", "").strip()
    texto = re.sub(r"[^0-9,.-]", "", texto)
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return Decimal(texto).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as erro:
        raise CityTransportesPortalErro(
            "O Portal City exibiu um valor de pedido inválido."
        ) from erro


def _primeiro_pedido_historico(page, numero_desejado=None):
    numero_desejado = re.sub(r"\D", "", str(numero_desejado or ""))
    for contexto in _contextos(page):
        try:
            tabelas = contexto.locator("table")
            candidatas = []
            for indice in range(tabelas.count()):
                tabela = tabelas.nth(indice)
                texto = tabela.inner_text()
                if (
                    "Data do Pedido" in texto
                    and "Status" in texto
                    and "Valor" in texto
                    and ("Pedido" in texto or "Nº" in texto or "N°" in texto)
                ):
                    candidatas.append(tabela)
            for tabela in candidatas:
                linhas = tabela.locator("tr")
                for indice_linha in range(linhas.count()):
                    linha = linhas.nth(indice_linha)
                    celulas = linha.locator("td")
                    if celulas.count() < 5:
                        continue
                    numero = re.sub(r"\D", "", celulas.nth(0).inner_text())
                    if not numero:
                        continue
                    if numero_desejado and numero != numero_desejado:
                        continue
                    data_texto = celulas.nth(1).inner_text().strip()
                    try:
                        data_pedido = datetime.strptime(data_texto, "%d/%m/%Y").date()
                        valor = _valor_monetario(celulas.nth(2).inner_text())
                    except ValueError:
                        continue
                    return RegistroHistoricoCity(
                        numero=numero,
                        data_pedido=data_pedido,
                        valor=valor,
                        status=celulas.nth(4).inner_text().strip(),
                    )
        except CityTransportesPortalErro:
            raise
        except Exception:
            continue
    return None


def _linha_pedido_historico(page, numero_pedido):
    numero_pedido = re.sub(r"\D", "", str(numero_pedido or ""))
    for contexto in _contextos(page):
        try:
            tabelas = contexto.locator("table")
            for indice_tabela in range(tabelas.count()):
                tabela = tabelas.nth(indice_tabela)
                cabecalho = tabela.inner_text()
                if "Data do Pedido" not in cabecalho or "Boleto" not in cabecalho:
                    continue
                linhas = tabela.locator("tr")
                for indice_linha in range(linhas.count()):
                    linha = linhas.nth(indice_linha)
                    celulas = linha.locator("td")
                    if celulas.count() < 8:
                        continue
                    numero = re.sub(r"\D", "", celulas.nth(0).inner_text())
                    if numero == numero_pedido:
                        return linha
        except Exception:
            continue
    return None


def _capturar_arquivo_documento_city(contexto, pagina, alvo, tipo_documento, numero, timeout_ms):
    downloads = []

    def registrar_pagina(nova_pagina):
        nova_pagina.on("download", lambda download: downloads.append(download))

    for pagina_existente in contexto.pages:
        registrar_pagina(pagina_existente)
    contexto.on("page", registrar_pagina)
    paginas_antes = set(contexto.pages)
    url_antes = pagina.url
    # Dispara o controle sem aguardar a navegação: ações do Portal podem
    # abrir um documento ou disparar um download que Playwright não considera
    # navegação concluída.
    alvo.evaluate("element => element.click()")

    documento_pagina = None
    for _ in range(max(1, timeout_ms // 250)):
        if downloads:
            break
        novas_paginas = [p for p in contexto.pages if p not in paginas_antes]
        if novas_paginas:
            documento_pagina = novas_paginas[-1]
            if documento_pagina.url != "about:blank":
                break
        elif pagina.url != url_antes:
            documento_pagina = pagina
            break
        pagina.wait_for_timeout(250)

    if downloads:
        download = downloads[0]
        caminho = download.path()
        if not caminho:
            raise CityTransportesPortalErro(
                f"O Portal City não disponibilizou o arquivo {tipo_documento}."
            )
        conteudo = Path(caminho).read_bytes()
        nome = Path(download.suggested_filename).name
        mime = "application/pdf" if conteudo.startswith(b"%PDF") else "application/octet-stream"
        return ArquivoPortalCity(
            conteudo=conteudo,
            nome_arquivo=nome or f"{tipo_documento}_city_{numero}.pdf",
            mime_type=mime,
        )

    if documento_pagina is not None:
        try:
            documento_pagina.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        except Exception:
            pass
        try:
            resposta = contexto.request.get(documento_pagina.url, timeout=timeout_ms)
            if resposta.ok:
                conteudo = resposta.body()
                tipo = resposta.headers.get("content-type", "").split(";")[0].strip()
                if conteudo.startswith(b"%PDF") or tipo == "application/pdf":
                    return ArquivoPortalCity(
                        conteudo=conteudo,
                        nome_arquivo=f"{tipo_documento}_city_{numero}.pdf",
                        mime_type="application/pdf",
                    )
        except Exception:
            pass
        try:
            conteudo = documento_pagina.pdf(print_background=True)
            if conteudo.startswith(b"%PDF"):
                return ArquivoPortalCity(
                    conteudo=conteudo,
                    nome_arquivo=f"{tipo_documento}_city_{numero}.pdf",
                    mime_type="application/pdf",
                )
        except Exception as erro:
            raise CityTransportesPortalErro(
                f"Não foi possível gerar o PDF de {tipo_documento} no Portal City."
            ) from erro

    raise CityTransportesPortalErro(
        f"O Portal City não iniciou o download de {tipo_documento} para o pedido {numero}."
    )


def baixar_documento_pedido_city_transportes(
    numero_pedido,
    tipo_documento,
    *,
    documento,
    senha,
    portal_url=PORTAL_URL_PADRAO,
    headless=True,
    timeout_ms=30000,
    executable_path=None,
    playwright_factory=None,
):
    """Baixa boleto ou relatório do pedido já existente no Histórico City."""
    numero_pedido = re.sub(r"\D", "", str(numero_pedido or ""))
    tipo_documento = str(tipo_documento or "").strip().lower()
    indices = {"boleto": 5, "relatorio": 7}
    if not numero_pedido:
        raise CityTransportesPortalErro("O pedido City não possui número confirmado.")
    if tipo_documento not in indices:
        raise CityTransportesPortalErro("Tipo de documento City inválido.")
    if not str(documento or "").strip() or not senha:
        raise CityTransportesPortalErro(
            "As credenciais do Portal City não estão configuradas no Render."
        )
    if playwright_factory is None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as erro:
            raise CityTransportesPortalErro(
                "Playwright não está instalado no ambiente da aplicação."
            ) from erro
        playwright_factory = sync_playwright

    navegador = None
    try:
        with playwright_factory() as playwright:
            opcoes = {"headless": bool(headless)}
            if executable_path:
                opcoes["executable_path"] = executable_path
            navegador = playwright.chromium.launch(**opcoes)
            contexto = navegador.new_context(ignore_https_errors=True, accept_downloads=True)
            pagina = contexto.new_page()
            pagina.set_default_timeout(timeout_ms)
            _autenticar(
                pagina,
                documento,
                senha,
                portal_url,
                timeout_ms,
            )
            _abrir_historico(pagina, timeout_ms)
            linha = _linha_pedido_historico(pagina, numero_pedido)
            if linha is None:
                raise CityTransportesPortalErro(
                    f"O pedido {numero_pedido} não foi encontrado no Histórico da City."
                )

            celula = linha.locator("td").nth(indices[tipo_documento])
            alvos = celula.locator("a, button, input")
            if alvos.count() == 0:
                alvos = celula.locator("img")
            if alvos.count() == 0:
                raise CityTransportesPortalErro(
                    f"A linha do pedido {numero_pedido} não apresentou a ação {tipo_documento}."
                )
            return _capturar_arquivo_documento_city(
                contexto,
                pagina,
                alvos.first,
                tipo_documento,
                numero_pedido,
                timeout_ms,
            )
    except CityTransportesPortalErro:
        raise
    except Exception as erro:
        raise CityTransportesPortalErro(
            f"Falha ao baixar {tipo_documento} do pedido {numero_pedido} no Portal City."
        ) from erro
    finally:
        if navegador is not None:
            try:
                navegador.close()
            except Exception:
                pass


def consultar_pedido_city_transportes(
    numero_pedido,
    *,
    documento,
    senha,
    portal_url=PORTAL_URL_PADRAO,
    headless=True,
    timeout_ms=20000,
    executable_path=None,
    playwright_factory=None,
):
    """Consulta o Histórico da City e retorna apenas o pedido informado, sem enviar arquivo."""
    numero_pedido = re.sub(r"\D", "", str(numero_pedido or ""))
    if not numero_pedido:
        raise CityTransportesPortalErro("Informe o número do pedido do Portal City.")
    if not str(documento or "").strip() or not senha:
        raise CityTransportesPortalErro(
            "As credenciais do Portal City não estão configuradas no Render."
        )
    if playwright_factory is None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as erro:
            raise CityTransportesPortalErro(
                "Playwright não está instalado no ambiente da aplicação."
            ) from erro
        playwright_factory = sync_playwright

    navegador = None
    try:
        with playwright_factory() as playwright:
            opcoes = {"headless": bool(headless)}
            if executable_path:
                opcoes["executable_path"] = executable_path
            navegador = playwright.chromium.launch(**opcoes)
            contexto = navegador.new_context(ignore_https_errors=True)
            page = contexto.new_page()
            page.set_default_timeout(timeout_ms)
            _autenticar(page, documento, senha, portal_url, timeout_ms)
            _abrir_historico(page, timeout_ms)
            return _primeiro_pedido_historico(page, numero_pedido)
    except CityTransportesPortalErro:
        raise
    except Exception as erro:
        raise CityTransportesPortalErro(
            "Falha ao consultar o Histórico de Pedidos do Portal City."
        ) from erro
    finally:
        if navegador is not None:
            try:
                navegador.close()
            except Exception:
                pass


def _abrir_processamento(page, timeout_ms=20000):
    # Percorre o menu como no Portal: Pedidos > Importar > Processar.
    try:
        _clicar_texto(page, "Importar", "Pedidos > Importar")
    except CityTransportesPortalErro:
        _clicar_texto(page, "Pedidos", "menu Pedidos")
        _clicar_texto(page, "Importar", "Pedidos > Importar")

    limite = max(1, timeout_ms // 200)
    for _ in range(limite):
        try:
            _clicar_texto(page, "Processar", "Pedidos > Importar > Processar")
            break
        except CityTransportesPortalErro:
            page.wait_for_timeout(200)
    else:
        raise CityTransportesPortalErro(
            "O menu Importar não apresentou a opção Processar no Portal City."
        )

    # O Portal navega dentro da página e pode levar alguns instantes para
    # renderizar o controle de upload depois do clique em Processar.
    for _ in range(limite):
        campo_arquivo = _visivel(page, ("input[type='file']",))
        if campo_arquivo is not None:
            return campo_arquivo
        page.wait_for_timeout(200)
    raise CityTransportesPortalErro(
        "A tela Pedidos > Importar > Processar não apresentou o campo de arquivo."
    )

def _validar_arquivo(conteudo, nome_arquivo):
    nome = str(nome_arquivo or "").strip()
    if not nome.lower().endswith(".txt"):
        raise CityTransportesPortalErro("O arquivo City deve possuir extensão .txt.")
    linhas = bytes(conteudo or b"").splitlines()
    if not linhas or linhas[0].strip() != b"0800":
        raise CityTransportesPortalErro(
            "O arquivo informado não possui o cabeçalho 0800 do layout City."
        )
    if len(linhas) - 1 > 5000:
        raise CityTransportesPortalErro(
            "O arquivo excede o limite de 5.000 registros do Portal City."
        )


def enviar_arquivo_city_transportes(
    conteudo,
    nome_arquivo,
    valor_esperado,
    *,
    documento,
    senha,
    portal_url=PORTAL_URL_PADRAO,
    headless=True,
    timeout_ms=20000,
    executable_path=None,
    playwright_factory=None,
):
    """Autentica, importa o arquivo e confirma o novo pedido no histórico."""
    _validar_arquivo(conteudo, nome_arquivo)
    if not str(documento or "").strip() or not senha:
        raise CityTransportesPortalErro(
            "As credenciais do Portal City não estão configuradas no Render."
        )
    if playwright_factory is None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as erro:
            raise CityTransportesPortalErro(
                "Playwright não está instalado no ambiente da aplicação."
            ) from erro
        playwright_factory = sync_playwright

    navegador = None
    envio_iniciado = False
    etapa = "iniciar navegador"
    try:
        with playwright_factory() as playwright:
            opcoes = {"headless": bool(headless)}
            if executable_path:
                opcoes["executable_path"] = executable_path
            navegador = playwright.chromium.launch(**opcoes)
            contexto = navegador.new_context(ignore_https_errors=True)
            page = contexto.new_page()
            page.set_default_timeout(timeout_ms)
            etapa = "autenticar no Portal City"
            _autenticar(
                page,
                documento,
                senha,
                portal_url,
                timeout_ms,
            )
            etapa = "consultar Histórico antes do envio"
            _abrir_historico(page, timeout_ms)
            pedido_anterior = _primeiro_pedido_historico(page)

            etapa = "abrir a tela de importação"
            campo_arquivo = _abrir_processamento(page, timeout_ms)
            etapa = "anexar o arquivo 0800"
            campo_arquivo.set_input_files(
                {
                    "name": nome_arquivo,
                    "mimeType": "text/plain",
                    "buffer": bytes(conteudo),
                }
            )
            seletores_botao_processar = (
                "input[type='submit'][value*='Processar' i]",
                "input[type='button'][value*='Processar' i]",
                "input[value*='Processar' i]",
                "button:has-text('Processar')",
                "[role='button']:has-text('Processar')",
            )
            botao_processar = None
            for _ in range(max(1, timeout_ms // 200)):
                botao_processar = _visivel(page, seletores_botao_processar)
                if botao_processar is not None:
                    break
                page.wait_for_timeout(200)
            if botao_processar is None:
                raise CityTransportesPortalErro(
                    "Não foi possível localizar o botão Processar na tela de importação do Portal City."
                )
            envio_iniciado = True
            etapa = "acionar Processar no Portal City"
            botao_processar.click()
            # O Portal City pode levar até 30 segundos para registrar o pedido.
            etapa = "aguardar processamento do arquivo no Portal City"
            page.wait_for_timeout(30_000)

            etapa = "conferir o novo pedido no Histórico da City"
            valor_esperado = Decimal(str(valor_esperado)).quantize(Decimal("0.01"))
            data_hoje = datetime.now(FUSO_BRASIL).date()
            for tentativa in range(12):
                if tentativa:
                    page.wait_for_timeout(1000)
                try:
                    _abrir_historico(page, min(timeout_ms, 5000))
                except CityTransportesPortalErro:
                    continue
                pedido_atual = _primeiro_pedido_historico(page)
                if not pedido_atual:
                    continue
                novo_pedido = (
                    pedido_anterior is None
                    or pedido_atual.numero != pedido_anterior.numero
                )
                if not novo_pedido:
                    continue
                if pedido_atual.data_pedido != data_hoje:
                    continue
                if pedido_atual.status.casefold() == "excluído":
                    continue
                if pedido_atual.valor != valor_esperado:
                    continue
                return ResultadoEnvioCity(
                    numero_pedido=pedido_atual.numero,
                    status_portal=pedido_atual.status or "Criado",
                    enviado_em=datetime.now(),
                )
            raise CityTransportesPortalErro(
                "O arquivo foi processado no Portal City, mas não foi possível confirmar "
                "um novo pedido com o mesmo valor no Histórico de Pedidos. Confira o portal "
                "antes de tentar novamente.",
                envio_iniciado=True,
            )
    except CityTransportesPortalErro as erro:
        if envio_iniciado and not erro.envio_iniciado:
            raise CityTransportesPortalErro(
                str(erro), envio_iniciado=True
            ) from erro
        raise
    except Exception as erro:
        logger.exception(
            "Falha imprevista no envio do arquivo City (etapa=%s; envio_iniciado=%s).",
            etapa,
            envio_iniciado,
        )
        raise CityTransportesPortalErro(
            f"Ocorreu uma falha na etapa '{etapa}' ({type(erro).__name__}) durante o envio ao Portal City. "
            "Confira o Histórico de Pedidos antes de repetir a operação.",
            envio_iniciado=envio_iniciado,
        ) from erro
    finally:
        if navegador is not None:
            try:
                navegador.close()
            except Exception:
                pass


def baixar_documentos_pedido_city_transportes(
    numero_pedido,
    *,
    documento,
    senha,
    portal_url=PORTAL_URL_PADRAO,
    headless=True,
    timeout_ms=30000,
    executable_path=None,
    playwright_factory=None,
):
    """Baixa boleto e relatório de um pedido City existente, sem reenviá-lo."""
    opcoes = {
        "documento": documento,
        "senha": senha,
        "portal_url": portal_url,
        "headless": headless,
        "timeout_ms": timeout_ms,
        "executable_path": executable_path,
        "playwright_factory": playwright_factory,
    }
    boleto = baixar_documento_pedido_city_transportes(
        numero_pedido,
        "boleto",
        **opcoes,
    )
    relatorio = baixar_documento_pedido_city_transportes(
        numero_pedido,
        "relatorio",
        **opcoes,
    )
    return boleto, relatorio
