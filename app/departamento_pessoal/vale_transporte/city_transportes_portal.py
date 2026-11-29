from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from zoneinfo import ZoneInfo


PORTAL_URL_PADRAO = "https://webclient.citymais.com.br/wfm_Home.aspx"
FUSO_BRASIL = ZoneInfo("America/Sao_Paulo")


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
    try:
        with playwright_factory() as playwright:
            opcoes = {"headless": bool(headless)}
            if executable_path:
                opcoes["executable_path"] = executable_path
            navegador = playwright.chromium.launch(**opcoes)
            contexto = navegador.new_context(ignore_https_errors=True)
            page = contexto.new_page()
            page.set_default_timeout(timeout_ms)
            _autenticar(
                page,
                documento,
                senha,
                portal_url,
                timeout_ms,
            )
            _abrir_historico(page, timeout_ms)
            pedido_anterior = _primeiro_pedido_historico(page)

            campo_arquivo = _abrir_processamento(page, timeout_ms)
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
            botao_processar.click()
            # O Portal City pode levar até 30 segundos para registrar o pedido.
            page.wait_for_timeout(30_000)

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
        raise CityTransportesPortalErro(
            "Ocorreu uma falha durante o envio ao Portal City. Confira o Histórico de Pedidos "
            "antes de repetir a operação.",
            envio_iniciado=envio_iniciado,
        ) from erro
    finally:
        if navegador is not None:
            try:
                navegador.close()
            except Exception:
                pass
