"""RF11 no navegador: o QR Code e o Pix copia e cola na página do arremate, no celular e no computador."""
import threading

import pytest
from werkzeug.serving import make_server

from apoio import (CSRF, ITERACOES_DE_TESTE, SENHA, aprovar_leilao, avancar_relogio, catalogo_de_teste, criar_conta,
                   criar_leilao, lance_json, leiloes_criados, navegador_admin, outro_navegador)
from app import create_app
from app.db import conectar

ALVO_MINIMO = 44
# Abaixo disso a câmera do celular tem dificuldade para ler o código numa tela.
MODULO_MINIMO = 3
COMPRADOR = "bruno@teste.com"
PIX_DA_LOJA = {"pix_tipo": "email", "pix_chave": "financeiro.da.loja.de.cartas.colecionaveis@cardhammer.example.com",
               "pix_recebedor": "Loja de Cartas CardHammer", "pix_cidade": "Florianópolis"}


@pytest.fixture
def loja(tmp_path):
    """A loja no ar, com uma chave Pix das mais longas, e o Bruno com um arremate de R$ 200,00 a pagar."""
    app = create_app({
        "TESTING": True, "DATABASE": str(tmp_path / "pix.sqlite3"), "SECRET_KEY": "chave-pix",
        "PBKDF2_ITERACOES": ITERACOES_DE_TESTE, "CATALOGO": catalogo_de_teste(),
        "PASTA_DE_FOTOS": str(tmp_path / "fotos"), "PASTA_DO_CATALOGO": str(tmp_path / "catalogo"),
        "MERCADO_PAGO_TOKEN": "",
    })
    ana = app.test_client()
    with ana.session_transaction() as sessao:
        sessao["csrf"] = CSRF
    criar_conta(ana)
    criar_leilao(ana, app, lance_inicial="100,00")
    banco = conectar(app.config["DATABASE"])
    numero = leiloes_criados(banco)[0]["id"]
    banco.close()
    aprovar_leilao(app, numero)
    assert lance_json(outro_navegador(app), numero, "200,00").status_code == 201
    avancar_relogio(app, days=3, hours=1)
    salvo = navegador_admin(app).post("/admin/configuracoes", data={"csrf_token": CSRF, **PIX_DA_LOJA})
    assert salvo.status_code == 303

    http = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{http.server_port}", "leilao": numero}
    http.shutdown()


def caixa(page, seletor):
    return page.eval_on_selector(
        seletor, "el => { const r = el.getBoundingClientRect(); return [r.left, r.right, r.width, r.height]; }")


@pytest.mark.parametrize("largura, altura", [(360, 640), (1280, 800)], ids=["360px", "1280px"])
def test_comprador_gera_o_qr_copia_o_codigo_e_avisa_a_loja(loja, browser, largura, altura):
    contexto = browser.new_context(viewport={"width": largura, "height": altura},
                                   permissions=["clipboard-read", "clipboard-write"])
    page = contexto.new_page()
    destino = f"/minha-conta/arremates/{loja['leilao']}/pagar"
    page.goto(f"{loja['url']}/entrar?proximo={destino}")
    page.fill("#email", COMPRADOR)
    page.fill("#senha", SENHA)
    page.click("form.formulario button[type=submit]")
    page.wait_for_url(f"**{destino}")
    page.click("text=Gerar código Pix")
    page.wait_for_selector(".pix__qr svg")

    assert page.evaluate("document.documentElement.scrollWidth") <= largura
    esquerda, direita, lado, alto = caixa(page, ".pix__qr svg")
    assert esquerda >= 0 and direita <= largura and lado == pytest.approx(alto, abs=1)
    modulos = page.eval_on_selector(".pix__qr svg", "el => el.viewBox.baseVal.width")
    assert lado / modulos >= MODULO_MINIMO, "os módulos do QR ficam pequenos demais para a câmera"
    assert page.eval_on_selector(".pix__qr", "el => getComputedStyle(el).backgroundColor") == "rgb(255, 255, 255)"

    codigo = page.input_value("#pix-codigo")
    assert codigo.startswith("000201") and PIX_DA_LOJA["pix_chave"] in codigo
    page.click("[data-copiar]")
    page.wait_for_function("document.getElementById('pix-copiado').textContent.includes('copiado')")
    assert page.evaluate("navigator.clipboard.readText()") == codigo

    for seletor in ("#pix-codigo", "[data-copiar]", ".pix form button"):
        _, direita, _, alto = caixa(page, seletor)
        assert alto >= ALVO_MINIMO and direita <= largura, f"{seletor} sai da tela ou é pequeno para o toque"

    page.click("text=Já paguei")
    page.wait_for_selector("#titulo-conferencia")
    assert page.query_selector(".pix__qr") is None, "o código não pode continuar na tela depois do aviso"
    assert page.evaluate("document.documentElement.scrollWidth") <= largura
    contexto.close()


def test_sem_javascript_o_codigo_continua_na_tela_para_copiar_a_mao(loja, browser):
    contexto = browser.new_context(viewport={"width": 390, "height": 844}, java_script_enabled=False)
    page = contexto.new_page()
    destino = f"/minha-conta/arremates/{loja['leilao']}/pagar"
    page.goto(f"{loja['url']}/entrar?proximo={destino}")
    page.fill("#email", COMPRADOR)
    page.fill("#senha", SENHA)
    page.click("form.formulario button[type=submit]")
    page.click("text=Gerar código Pix")
    page.wait_for_selector(".pix__qr svg")
    assert page.input_value("#pix-codigo").startswith("000201")
    assert not page.is_visible("[data-copiar]"), "sem JavaScript o botão de copiar não faz nada: fica escondido"
    assert page.is_visible("text=Já paguei")
    contexto.close()
