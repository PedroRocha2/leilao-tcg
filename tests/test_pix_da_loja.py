import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from html import unescape
from threading import Barrier
from urllib.parse import urlsplit

import pytest

from apoio import (CSRF, CorreioFalso, aprovar_leilao, avancar_relogio, criar_conta, criar_leilao, entrar,
                   lance_json, leiloes_criados, navegador_admin, no_fuso_da_loja, outro_navegador)
from app.db import de_texto, transacao
from app.mercado_pago import MercadoPago
from app.pix import copia_e_cola, qr_svg

_EMAIL_COMPRADOR = "bruno@teste.com"
_PIX_DA_LOJA = {
    "pix_tipo": "celular", "pix_chave": "(48) 99123-4567", "pix_recebedor": "Comércio São João",
    "pix_cidade": "Florianópolis",
}


@pytest.fixture
def admin(app):
    return navegador_admin(app)


class CorreioDePagamentos(CorreioFalso):
    """Guarda só o e-mail do pagamento confirmado: os avisos do leilão estão em test_notificacoes.py."""

    def enviar(self, destinatario: str, assunto: str, texto: str) -> None:
        if assunto.startswith("Pagamento confirmado"):
            super().enviar(destinatario, assunto, texto)


@pytest.fixture
def correio(app):
    app.config["CORREIO"] = CorreioDePagamentos()
    return app.config["CORREIO"]


def configurar(admin, **dados):
    return admin.post("/admin/configuracoes", data={"csrf_token": CSRF, **dados})


@pytest.fixture
def pix_configurado(admin):
    resposta = configurar(admin, **_PIX_DA_LOJA)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/configuracoes")


@pytest.fixture
def novos_arremates(app, banco, cliente_http):
    def criar(*dias_ate_o_fim, valor_do_lance="200,00"):
        ana = cliente_http
        assert criar_conta(ana).status_code == 303
        bruno = outro_navegador(app)
        numeros = []
        for dias in dias_ate_o_fim:
            resposta = criar_leilao(ana, app, lance_inicial="100,00", fim=no_fuso_da_loja(app, days=dias))
            assert resposta.status_code == 303
            numero = leiloes_criados(banco)[-1]["id"]
            aprovar_leilao(app, numero)
            assert lance_json(bruno, numero, valor_do_lance).status_code == 201
            numeros.append(numero)
        avancar_relogio(app, days=max(dias_ate_o_fim), hours=1)
        assert bruno.get("/minha-conta/arremates").status_code == 200
        return numeros, bruno
    return criar


@pytest.fixture
def arremate(novos_arremates):
    (numero,), comprador = novos_arremates(3)
    return numero, comprador


def endereco_pagamento(numero):
    return f"/minha-conta/arremates/{numero}/pagar"


def pagar(comprador, numero, **dados):
    return comprador.post(endereco_pagamento(numero), data={"csrf_token": CSRF, **dados})


def endereco_aviso(numero, cobranca_id):
    return f"/minha-conta/arremates/{numero}/pix/{cobranca_id}/informar"


def informar(comprador, numero, cobranca_id):
    return comprador.post(endereco_aviso(numero, cobranca_id), data={"csrf_token": CSRF})


def responder(admin, cobranca_id, acao, **dados):
    return admin.post(f"/admin/pix/{cobranca_id}/{acao}", data={"csrf_token": CSRF, **dados})


def configuracao_de(banco):
    return dict(banco.execute("SELECT * FROM configuracao_loja").fetchone())


def transacao_de(banco, numero):
    return banco.execute("SELECT * FROM transacoes WHERE leilao_id = ?", (numero,)).fetchone()


def carta_de(banco, numero):
    return banco.execute(
        "SELECT c.status FROM cartas c JOIN leiloes l ON l.carta_id = c.id WHERE l.id = ?", (numero,)
    ).fetchone()["status"]


def cobrancas_de(banco, numero):
    return banco.execute("SELECT * FROM cobrancas_pix WHERE leilao_id = ? ORDER BY id", (numero,)).fetchall()


def cobranca_de(banco, cobranca_id):
    return banco.execute("SELECT * FROM cobrancas_pix WHERE id = ?", (cobranca_id,)).fetchone()


def saldo_de(banco, numero):
    return banco.execute(
        "SELECT c.saldo_centavos FROM carteiras c JOIN transacoes t ON t.comprador_id = c.cliente_id"
        " WHERE t.leilao_id = ?", (numero,)
    ).fetchone()["saldo_centavos"]


def dar_saldo(banco, numero, centavos):
    comprador_id = transacao_de(banco, numero)["comprador_id"]
    banco.execute("UPDATE carteiras SET saldo_centavos = ? WHERE cliente_id = ?", (centavos, comprador_id))


def descumprimentos_de(banco, numero):
    return banco.execute(
        "SELECT c.descumprimentos FROM clientes c JOIN transacoes t ON t.comprador_id = c.usuario_id"
        " WHERE t.leilao_id = ?", (numero,)
    ).fetchone()["descumprimentos"]


def contar_operacao(banco, operacao):
    return banco.execute("SELECT COUNT(*) FROM log_operacoes WHERE operacao = ?", (operacao,)).fetchone()[0]


def gerar_cobranca(banco, numero, comprador, **dados):
    resposta = pagar(comprador, numero, **dados)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, endereco_pagamento(numero))
    return cobrancas_de(banco, numero)[-1]


@pytest.fixture
def cobranca_pix(pix_configurado, arremate, banco):
    numero, comprador = arremate
    return gerar_cobranca(banco, numero, comprador)


@pytest.fixture
def pix_informado(arremate, cobranca_pix, banco):
    numero, comprador = arremate
    resposta = informar(comprador, numero, cobranca_pix["id"])
    assert (resposta.status_code, resposta.headers["Location"]) == (303, endereco_pagamento(numero))
    return cobranca_de(banco, cobranca_pix["id"])


@pytest.mark.parametrize("tipo, chave, normalizada", [
    ("cpf", "529.982.247-25", "52998224725"),
    ("cnpj", "04.252.011/0001-10", "04252011000110"),
    ("celular", "(48) 99123-4567", "+5548991234567"),
    ("email", "Loja@Exemplo.com", "loja@exemplo.com"),
    ("aleatoria", "123E4567-E12B-12D1-A456-426655440000", "123e4567-e12b-12d1-a456-426655440000"),
])
def test_admin_salva_os_dados_pix_normalizados(admin, banco, tipo, chave, normalizada):
    resposta = configurar(admin, **{**_PIX_DA_LOJA, "pix_tipo": tipo, "pix_chave": chave})
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/configuracoes")
    dados = configuracao_de(banco)
    assert (dados["pix_tipo"], dados["pix_chave"]) == (tipo, normalizada)
    assert (dados["pix_recebedor"], dados["pix_cidade"]) == ("Comercio Sao Joao", "Florianopolis")


def test_configurar_pix_registra_operacao(admin, banco):
    operacao = "configuração da loja"
    antes = contar_operacao(banco, operacao)
    assert configurar(admin, **_PIX_DA_LOJA).status_code == 303
    assert contar_operacao(banco, operacao) == antes + 1


def test_campos_omitidos_na_configuracao_mantem_os_valores(admin, banco, pix_configurado):
    antes = configuracao_de(banco)
    resposta = configurar(admin, pix_cidade="São Luís")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/configuracoes")
    assert configuracao_de(banco) == {**antes, "pix_cidade": "Sao Luis"}


@pytest.mark.parametrize("campo, valor", [
    ("pix_tipo", "telefone"), ("pix_chave", "123"), ("pix_recebedor", "A" * 26), ("pix_cidade", "A" * 16),
])
def test_configuracao_pix_invalida_nao_salva_nenhum_campo(admin, banco, pix_configurado, campo, valor):
    antes = configuracao_de(banco)
    assert configurar(admin, taxa="12,5", **{campo: valor}).status_code == 422
    assert configuracao_de(banco) == antes


def test_tipo_vazio_desativa_pix_e_limpa_os_dados(admin, banco, pix_configurado):
    resposta = configurar(admin, pix_tipo="", pix_chave="ignorar", pix_recebedor="ignorar", pix_cidade="ignorar")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/configuracoes")
    dados = configuracao_de(banco)
    assert all(dados[campo] == "" for campo in _PIX_DA_LOJA)


def test_configurar_pix_exige_csrf(admin, banco):
    antes = configuracao_de(banco)
    assert admin.post("/admin/configuracoes", data=_PIX_DA_LOJA).status_code == 400
    assert configuracao_de(banco) == antes


@pytest.mark.parametrize("forma", ["pix", "cartão"])
def test_sem_chave_conserva_formas_e_pagamento_imediato(arremate, banco, forma):
    numero, comprador = arremate
    tela = comprador.get(endereco_pagamento(numero))
    assert tela.status_code == 200 and 'name="forma"' in tela.get_data(as_text=True)
    resposta = pagar(comprador, numero, forma=forma)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/minha-conta/arremates")
    assert transacao_de(banco, numero)["status"] == "pago"
    assert cobrancas_de(banco, numero) == []


def test_com_chave_oferece_gerar_pix_e_oculta_formas_simuladas(arremate, pix_configurado):
    numero, comprador = arremate
    resposta = comprador.get(endereco_pagamento(numero))
    assert resposta.status_code == 200
    tela = resposta.get_data(as_text=True)
    assert 'name="forma"' not in tela and "Gerar código Pix" in tela


@pytest.mark.parametrize("forma", ["pix", "cartão"])
def test_enviar_forma_simulada_com_pix_configurado_nao_quita(arremate, banco, pix_configurado, forma):
    numero, comprador = arremate
    pagar(comprador, numero, forma=forma)
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"
    assert saldo_de(banco, numero) == 0


def test_gerar_codigo_cria_cobranca_pendente_com_valor_e_chave_da_loja(arremate, banco, cobranca_pix):
    numero, _ = arremate
    assert cobrancas_de(banco, numero) == [cobranca_pix]
    assert (cobranca_pix["status"], cobranca_pix["valor_centavos"], cobranca_pix["saldo_centavos"]
            ) == ("pendente", 20000, 0)
    identificador = cobranca_pix["identificador"]
    assert re.fullmatch(r"[A-Z0-9]{1,25}", identificador)
    assert cobranca_pix["copia_e_cola"] == copia_e_cola(
        chave="+5548991234567", recebedor="Comercio Sao Joao", cidade="Florianopolis",
        valor=Decimal("200.00"), identificador=identificador)
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"


def test_repetir_geracao_reutiliza_a_mesma_cobranca(arremate, banco, cobranca_pix):
    numero, comprador = arremate
    assert gerar_cobranca(banco, numero, comprador) == cobranca_pix
    assert cobrancas_de(banco, numero) == [cobranca_pix]


def test_saldo_parcial_reduz_o_pix_sem_debitar_a_carteira(arremate, banco, pix_configurado):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    cobranca = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    assert (cobranca["valor_centavos"], cobranca["saldo_centavos"]) == (15000, 5000)
    assert saldo_de(banco, numero) == 5000
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"


def test_saldo_integral_quita_o_arremate_sem_criar_pix(arremate, banco, pix_configurado):
    numero, comprador = arremate
    dar_saldo(banco, numero, 25000)
    resposta = pagar(comprador, numero, usar_saldo="sim")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/minha-conta/arremates")
    transacao = transacao_de(banco, numero)
    assert (transacao["status"], transacao["pago_saldo_centavos"]) == ("pago", 20000)
    assert cobrancas_de(banco, numero) == [] and saldo_de(banco, numero) == 5000


def test_trocar_chave_gera_novo_codigo_e_preserva_o_anterior(admin, arremate, banco, cobranca_pix):
    numero, comprador = arremate
    assert configurar(admin, pix_chave="(48) 99876-5432").status_code == 303

    novo = gerar_cobranca(banco, numero, comprador)
    assert cobrancas_de(banco, numero) == [cobranca_pix, novo]
    assert novo["status"] == "pendente" and novo["identificador"] != cobranca_pix["identificador"]
    assert novo["copia_e_cola"] == copia_e_cola(
        chave="+5548998765432", recebedor="Comercio Sao Joao", cidade="Florianopolis",
        valor=Decimal("200.00"), identificador=novo["identificador"])


def test_outro_cliente_nao_pode_gerar_cobranca_do_arremate(app, arremate, banco, pix_configurado):
    numero, _ = arremate
    carla = outro_navegador(app, email="carla@teste.com", cpf="390.533.447-05")
    assert pagar(carla, numero).status_code == 404
    assert cobrancas_de(banco, numero) == []


def test_pagina_exibe_qr_payload_recebedor_e_formulario_de_aviso(arremate, cobranca_pix):
    numero, comprador = arremate
    resposta = comprador.get(endereco_pagamento(numero))
    assert resposta.status_code == 200
    tela = unescape(resposta.get_data(as_text=True))
    assert "<svg" in tela and 'id="pix-codigo"' in tela
    assert cobranca_pix["copia_e_cola"] in tela and cobranca_pix["identificador"] in tela
    assert "Comercio Sao Joao" in tela and "Já paguei" in tela
    acao = re.escape(endereco_aviso(numero, cobranca_pix["id"]))
    assert re.search(rf'<form\b(?=[^>]*\bmethod="post")(?=[^>]*\baction="{acao}")[^>]*>', tela, re.IGNORECASE)


def test_informar_pix_registra_o_momento_e_volta_para_pagamento(pix_informado):
    assert pix_informado["status"] == "informada" and pix_informado["data_informada"]


def test_informar_o_mesmo_pix_de_novo_preserva_o_aviso(app, arremate, banco, pix_informado):
    numero, comprador = arremate
    avancar_relogio(app, days=3, hours=2)
    resposta = informar(comprador, numero, pix_informado["id"])
    assert (resposta.status_code, resposta.headers["Location"]) == (303, endereco_pagamento(numero))
    assert cobranca_de(banco, pix_informado["id"]) == pix_informado


def test_outro_comprador_nao_pode_informar_pix(app, arremate, banco, cobranca_pix):
    numero, _ = arremate
    carla = outro_navegador(app, email="carla@teste.com", cpf="390.533.447-05")
    assert informar(carla, numero, cobranca_pix["id"]).status_code == 404
    assert cobranca_de(banco, cobranca_pix["id"]) == cobranca_pix


def test_comprador_nao_pode_informar_cobranca_em_outro_arremate(banco, novos_arremates, pix_configurado):
    (primeiro, segundo), comprador = novos_arremates(3, 4)
    cobranca = gerar_cobranca(banco, primeiro, comprador)
    assert informar(comprador, segundo, cobranca["id"]).status_code == 404
    assert cobranca_de(banco, cobranca["id"]) == cobranca


def test_aviso_enviado_apos_expiracao_nao_altera_cobranca(app, arremate, banco, cobranca_pix):
    numero, comprador = arremate
    avancar_relogio(app, days=6)
    informar(comprador, numero, cobranca_pix["id"])
    assert cobranca_de(banco, cobranca_pix["id"]) == cobranca_pix
    assert transacao_de(banco, numero)["status"] == "não paga"
    assert descumprimentos_de(banco, numero) == 1


def test_informar_pix_exige_csrf(arremate, banco, cobranca_pix):
    numero, comprador = arremate
    resposta = comprador.post(endereco_aviso(numero, cobranca_pix["id"]))
    assert resposta.status_code == 400
    assert cobranca_de(banco, cobranca_pix["id"]) == cobranca_pix


def test_comprador_ve_pix_em_conferencia_no_pagamento_e_nos_arremates(arremate, pix_informado):
    numero, comprador = arremate
    pagamento = comprador.get(endereco_pagamento(numero))
    arremates = comprador.get("/minha-conta/arremates")
    assert pagamento.status_code == arremates.status_code == 200
    assert "em conferência" in pagamento.get_data(as_text=True)
    assert "Pix em conferência" in arremates.get_data(as_text=True)


@pytest.mark.parametrize("usar_saldo", [False, True])
def test_pix_informado_bloqueia_novo_codigo_e_pagamento_com_saldo(arremate, banco, pix_informado, usar_saldo):
    numero, comprador = arremate
    dar_saldo(banco, numero, 25000)
    antes = transacao_de(banco, numero)
    dados = {"usar_saldo": "sim"} if usar_saldo else {}
    assert pagar(comprador, numero, **dados).status_code == 422
    assert transacao_de(banco, numero) == antes and saldo_de(banco, numero) == 25000
    assert cobrancas_de(banco, numero) == [pix_informado]


def test_pix_informado_mantem_arremate_e_carta_apos_prazo(app, arremate, banco, pix_informado):
    numero, comprador = arremate
    avancar_relogio(app, days=30)
    assert comprador.get("/minha-conta/arremates").status_code == 200
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"
    assert carta_de(banco, numero) == "arrematada" and descumprimentos_de(banco, numero) == 0
    assert cobranca_de(banco, pix_informado["id"]) == pix_informado


def test_codigo_sem_aviso_nao_impede_expiracao_e_descumprimento(app, arremate, banco, cobranca_pix):
    numero, comprador = arremate
    avancar_relogio(app, days=6)
    assert comprador.get("/minha-conta/arremates").status_code == 200
    assert transacao_de(banco, numero)["status"] == "não paga"
    assert carta_de(banco, numero) == "devolvida ao vendedor" and descumprimentos_de(banco, numero) == 1


@pytest.mark.parametrize("acao", [None, "confirmar", "recusar", "atrasado"])
def test_area_pix_recusa_cliente_e_redireciona_visitante(app, arremate, banco, pix_informado, acao):
    _, comprador = arremate
    visitante = app.test_client()
    with visitante.session_transaction() as sessao:
        sessao["csrf"] = CSRF
    if acao is None:
        acesso_cliente = comprador.get("/admin/pix")
        acesso_visitante = visitante.get("/admin/pix")
    else:
        acesso_cliente = responder(comprador, pix_informado["id"], acao)
        acesso_visitante = responder(visitante, pix_informado["id"], acao)
    assert acesso_cliente.status_code == 403
    assert 300 <= acesso_visitante.status_code < 400
    assert urlsplit(acesso_visitante.headers["Location"]).path == "/entrar"
    assert cobranca_de(banco, pix_informado["id"]) == pix_informado


@pytest.mark.parametrize("acao", ["confirmar", "recusar", "atrasado"])
def test_responder_pix_exige_csrf(admin, banco, pix_informado, acao):
    assert admin.post(f"/admin/pix/{pix_informado['id']}/{acao}").status_code == 400
    assert cobranca_de(banco, pix_informado["id"]) == pix_informado


def test_admin_lista_pix_informado_com_comprador_e_contagem(admin, banco, arremate, pix_informado):
    numero, _ = arremate
    resposta = admin.get("/admin/pix")
    assert resposta.status_code == 200
    tela = resposta.get_data(as_text=True)
    comprador = banco.execute("SELECT nome FROM usuarios WHERE id = ?", (transacao_de(banco, numero)["comprador_id"],)
                              ).fetchone()["nome"]
    assert pix_informado["identificador"] in tela and comprador in tela
    assert '(1<span class="vh"> aguardando</span>)' in tela


def test_admin_prioriza_pix_com_prazo_vencido_e_oferece_as_duas_respostas(
        admin, app, banco, novos_arremates, pix_configurado):
    (primeiro, segundo), comprador = novos_arremates(3, 4)
    cobranca_em_dia = gerar_cobranca(banco, segundo, comprador)
    assert informar(comprador, segundo, cobranca_em_dia["id"]).status_code == 303
    atrasada = gerar_cobranca(banco, primeiro, comprador)
    assert informar(comprador, primeiro, atrasada["id"]).status_code == 303
    avancar_relogio(app, days=5, hours=2)

    resposta = admin.get("/admin/pix")
    assert resposta.status_code == 200
    tela = resposta.get_data(as_text=True)
    assert tela.index(atrasada["identificador"]) < tela.index(cobranca_em_dia["identificador"])
    assert "recebi dentro do prazo" in tela.casefold() and "recebi depois do prazo" in tela.casefold()


def preparar_cobranca(app, admin, banco, arremate, cobranca, status):
    numero, comprador = arremate
    if status != "pendente":
        assert informar(comprador, numero, cobranca["id"]).status_code == 303
    if status == "recusada":
        responder(admin, cobranca["id"], "recusar")
    if status == "paga":
        assert responder(admin, cobranca["id"], "confirmar").status_code == 303
    if status == "creditada":
        avancar_relogio(app, days=6)
        responder(admin, cobranca["id"], "atrasado")
    atual = cobranca_de(banco, cobranca["id"])
    assert atual["status"] == status
    return atual


@pytest.mark.parametrize("status", ["pendente", "informada", "paga", "creditada", "recusada"])
def test_admin_acha_cobranca_antiga_pelo_identificador(admin, app, arremate, banco, cobranca_pix, status):
    cobranca = preparar_cobranca(app, admin, banco, arremate, cobranca_pix, status)
    avancar_relogio(app, days=45)

    resposta = admin.get("/admin/pix", query_string={"identificador": cobranca["identificador"]})
    assert resposta.status_code == 200
    resultado = re.sub(r"<[^>]+>", "", resposta.get_data(as_text=True))
    assert cobranca["identificador"] in resultado


@pytest.mark.parametrize("depois_do_prazo", [False, True])
def test_admin_quita_pix_informado_e_debita_saldo_somente_ao_confirmar(
        admin, app, banco, correio, arremate, pix_configurado, depois_do_prazo):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    cobranca = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    assert informar(comprador, numero, cobranca["id"]).status_code == 303
    assert saldo_de(banco, numero) == 5000 and correio.enviados == []
    if depois_do_prazo:
        avancar_relogio(app, days=6)
    total_antes = contar_operacao(banco, "pagamento de arremate")
    declaracao = {"no_prazo": "sim"} if depois_do_prazo else {}

    resposta = responder(admin, cobranca["id"], "confirmar", **declaracao)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    transacao = transacao_de(banco, numero)
    assert (transacao["status"], transacao["forma_pagamento"]) == ("pago", "pix")
    assert transacao["pago_gateway_centavos"] == cobranca["valor_centavos"]
    assert transacao["pago_saldo_centavos"] == cobranca["saldo_centavos"]
    atual = cobranca_de(banco, cobranca["id"])
    assert atual["status"] == "paga" and atual["data_resposta"]
    assert saldo_de(banco, numero) == 0 and carta_de(banco, numero) == "paga"
    assert descumprimentos_de(banco, numero) == 0
    assert contar_operacao(banco, "pagamento de arremate") == total_antes + 1
    ((destinatario, _, corpo),) = correio.enviados
    assert destinatario == _EMAIL_COMPRADOR and transacao["codigo_retirada"] in corpo


@pytest.mark.parametrize("declaracao", [{}, {"no_prazo": "sim"}])
@pytest.mark.parametrize("status", ["pendente", "recusada", "informada"])
def test_admin_confirma_codigo_antes_do_prazo_com_ou_sem_declaracao(
        admin, app, arremate, banco, cobranca_pix, status, declaracao):
    numero, _ = arremate
    cobranca = preparar_cobranca(app, admin, banco, arremate, cobranca_pix, status)
    resposta = responder(admin, cobranca["id"], "confirmar", **declaracao)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert transacao_de(banco, numero)["status"] == "pago"
    assert cobranca_de(banco, cobranca["id"])["status"] == "paga"


def encerrar_sem_quitar_o_pix(app, arremate, banco, motivo):
    numero, comprador = arremate
    if motivo == "ja_pago":
        dar_saldo(banco, numero, 25000)
        resposta = pagar(comprador, numero, usar_saldo="sim")
        assert (resposta.status_code, resposta.headers["Location"]) == (303, "/minha-conta/arremates")
        assert transacao_de(banco, numero)["status"] == "pago"
    else:
        avancar_relogio(app, days=6)
        comprador.get("/minha-conta/arremates")
        assert transacao_de(banco, numero)["status"] == "não paga"


@pytest.mark.parametrize("declaracao", [{}, {"no_prazo": "sim"}])
@pytest.mark.parametrize("motivo", ["ja_pago", "vencido"])
def test_confirmacao_credita_recebimento_quando_arremate_nao_pode_ser_pago(
        admin, app, arremate, banco, cobranca_pix, correio, motivo, declaracao):
    numero, _ = arremate
    encerrar_sem_quitar_o_pix(app, arremate, banco, motivo)
    antes = transacao_de(banco, numero)
    saldo = saldo_de(banco, numero)
    emails = list(correio.enviados)
    creditos = contar_operacao(banco, "pagamento creditado na carteira")

    resposta = responder(admin, cobranca_pix["id"], "confirmar", **declaracao)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert transacao_de(banco, numero) == antes and correio.enviados == emails
    assert cobranca_de(banco, cobranca_pix["id"])["status"] == "creditada"
    assert saldo_de(banco, numero) == saldo + cobranca_pix["valor_centavos"]
    assert contar_operacao(banco, "pagamento creditado na carteira") == creditos + 1


@pytest.fixture
def pix_sem_saldo_disponivel(arremate, banco, pix_configurado):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    cobranca = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    assert informar(comprador, numero, cobranca["id"]).status_code == 303
    saque = comprador.post("/minha-conta/carteira/saque", data={
        "csrf_token": CSRF, "valor": "50,00", "chave_pix": "bruno@teste.com",
    })
    assert saque.status_code == 303
    return cobranca_de(banco, cobranca["id"])


@pytest.mark.parametrize("depois_do_prazo", [False, True])
def test_confirmacao_sem_saldo_disponivel_credita_so_a_parte_pix(
        admin, app, arremate, banco, correio, pix_sem_saldo_disponivel, depois_do_prazo):
    numero, _ = arremate
    cobranca = pix_sem_saldo_disponivel
    if depois_do_prazo:
        avancar_relogio(app, days=6)
    declaracao = {"no_prazo": "sim"} if depois_do_prazo else {}
    creditos = contar_operacao(banco, "pagamento creditado na carteira")

    resposta = responder(admin, cobranca["id"], "confirmar", **declaracao)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert cobranca_de(banco, cobranca["id"])["status"] == "creditada"
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"
    assert saldo_de(banco, numero) == 5000 + cobranca["valor_centavos"]
    assert contar_operacao(banco, "pagamento creditado na carteira") == creditos + 1
    assert correio.enviados == []


@pytest.mark.parametrize("status", ["paga", "creditada"])
def test_segunda_confirmacao_nao_repete_quitacao_credito_log_ou_email(
        admin, app, arremate, banco, cobranca_pix, correio, status):
    numero, comprador = arremate
    if status == "creditada":
        avancar_relogio(app, days=6)
        comprador.get("/minha-conta/arremates")
    assert responder(admin, cobranca_pix["id"], "confirmar").status_code == 303
    antes = cobranca_de(banco, cobranca_pix["id"])
    assert antes["status"] == status
    transacao, saldo, emails = transacao_de(banco, numero), saldo_de(banco, numero), list(correio.enviados)
    operacoes = ("pagamento de arremate", "pagamento creditado na carteira")
    totais = [contar_operacao(banco, operacao) for operacao in operacoes]

    responder(admin, cobranca_pix["id"], "confirmar")
    assert cobranca_de(banco, cobranca_pix["id"]) == antes
    assert transacao_de(banco, numero) == transacao and saldo_de(banco, numero) == saldo
    assert [contar_operacao(banco, operacao) for operacao in operacoes] == totais
    assert correio.enviados == emails


def test_recusa_antes_do_prazo_permite_gerar_outra_cobranca(admin, arremate, banco, pix_informado):
    numero, comprador = arremate
    responder(admin, pix_informado["id"], "recusar")
    recusada = cobranca_de(banco, pix_informado["id"])
    assert recusada["status"] == "recusada"
    novo = gerar_cobranca(banco, numero, comprador)
    assert cobrancas_de(banco, numero) == [recusada, novo]
    assert novo["status"] == "pendente" and novo["identificador"] != recusada["identificador"]


@pytest.mark.parametrize("status", ["pendente", "recusada", "paga", "creditada"])
def test_recusar_pix_so_altera_cobranca_informada(admin, app, arremate, banco, cobranca_pix, status):
    numero, comprador = arremate
    antes = preparar_cobranca(app, admin, banco, arremate, cobranca_pix, status)
    comprador.get("/minha-conta/arremates")
    transacao, saldo = transacao_de(banco, numero), saldo_de(banco, numero)
    responder(admin, antes["id"], "recusar")
    assert cobranca_de(banco, antes["id"]) == antes
    assert transacao_de(banco, numero) == transacao and saldo_de(banco, numero) == saldo


def test_recusa_apos_prazo_libera_expiracao_na_proxima_requisicao(admin, app, arremate, banco, pix_informado):
    numero, comprador = arremate
    avancar_relogio(app, days=6)
    responder(admin, pix_informado["id"], "recusar")
    assert cobranca_de(banco, pix_informado["id"])["status"] == "recusada"
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"
    assert descumprimentos_de(banco, numero) == 0
    assert comprador.get("/minha-conta/arremates").status_code == 200
    assert transacao_de(banco, numero)["status"] == "não paga"
    assert descumprimentos_de(banco, numero) == 1 and carta_de(banco, numero) == "devolvida ao vendedor"


def test_recebimento_atrasado_credita_carteira_e_deixa_arremate_expirar(admin, app, arremate, banco, pix_informado):
    numero, comprador = arremate
    avancar_relogio(app, days=6)
    responder(admin, pix_informado["id"], "atrasado")
    assert cobranca_de(banco, pix_informado["id"])["status"] == "creditada"
    assert saldo_de(banco, numero) == pix_informado["valor_centavos"]
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"
    assert comprador.get("/minha-conta/arremates").status_code == 200
    assert transacao_de(banco, numero)["status"] == "não paga"
    assert descumprimentos_de(banco, numero) == 1 and carta_de(banco, numero) == "devolvida ao vendedor"


@pytest.mark.parametrize("status", ["pendente", "recusada", "informada"])
def test_comando_atrasado_antes_do_prazo_nao_muda_cobranca(admin, app, arremate, banco, cobranca_pix, status):
    numero, _ = arremate
    cobranca = preparar_cobranca(app, admin, banco, arremate, cobranca_pix, status)
    antes = transacao_de(banco, numero)
    responder(admin, cobranca["id"], "atrasado")
    assert cobranca_de(banco, cobranca["id"]) == cobranca
    assert transacao_de(banco, numero) == antes and saldo_de(banco, numero) == 0


@pytest.mark.parametrize("status", ["pendente", "recusada", "paga", "creditada"])
def test_atrasado_nao_muda_cobranca_de_arremate_encerrado(admin, app, arremate, banco, cobranca_pix, status):
    numero, comprador = arremate
    antes = preparar_cobranca(app, admin, banco, arremate, cobranca_pix, status)
    avancar_relogio(app, days=6)
    comprador.get("/minha-conta/arremates")
    transacao, saldo = transacao_de(banco, numero), saldo_de(banco, numero)
    responder(admin, antes["id"], "atrasado")
    assert cobranca_de(banco, antes["id"]) == antes
    assert transacao_de(banco, numero) == transacao and saldo_de(banco, numero) == saldo



@pytest.fixture
def pix_com_prazo_vencido(admin, app, arremate, banco, cobranca_pix):
    def preparar(status):
        numero, comprador = arremate
        primeira = preparar_cobranca(app, admin, banco, arremate, cobranca_pix, status)
        outra = None
        if status != "informada":
            dar_saldo(banco, numero, 5000)
            nova = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
            assert informar(comprador, numero, nova["id"]).status_code == 303
            outra = cobranca_de(banco, nova["id"])
        avancar_relogio(app, days=6)
        return primeira, outra
    return preparar


@pytest.mark.parametrize("status", ["informada", "pendente", "recusada"])
def test_confirmacao_sem_declaracao_apos_prazo_nao_altera_pagamento(
        admin, arremate, banco, correio, pix_com_prazo_vencido, status):
    numero, _ = arremate
    cobranca, _ = pix_com_prazo_vencido(status)
    antes = cobrancas_de(banco, numero)
    transacao, saldo = transacao_de(banco, numero), saldo_de(banco, numero)
    assert transacao["status"] == "aguardando pagamento"
    operacoes = ("pagamento de arremate", "pagamento creditado na carteira")
    totais = [contar_operacao(banco, operacao) for operacao in operacoes]

    resposta = responder(admin, cobranca["id"], "confirmar")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert cobrancas_de(banco, numero) == antes and transacao_de(banco, numero) == transacao
    assert saldo_de(banco, numero) == saldo and correio.enviados == []
    assert [contar_operacao(banco, operacao) for operacao in operacoes] == totais
    assert carta_de(banco, numero) == "arrematada" and descumprimentos_de(banco, numero) == 0


def test_confirmacao_no_instante_do_prazo_exige_declaracao(admin, app, arremate, banco, pix_informado):
    numero, _ = arremate
    antes = transacao_de(banco, numero)
    prazo = de_texto(antes["prazo_pagamento"])
    app.config["RELOGIO"] = lambda: prazo

    resposta = responder(admin, pix_informado["id"], "confirmar")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert cobranca_de(banco, pix_informado["id"]) == pix_informado
    assert transacao_de(banco, numero) == antes and saldo_de(banco, numero) == 0


@pytest.mark.parametrize("status", ["pendente", "recusada"])
def test_confirmacao_explicita_quita_codigo_anterior_apos_prazo(
        admin, arremate, banco, pix_com_prazo_vencido, status):
    numero, _ = arremate
    cobranca, _ = pix_com_prazo_vencido(status)

    resposta = responder(admin, cobranca["id"], "confirmar", no_prazo="sim")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert cobranca_de(banco, cobranca["id"])["status"] == "paga"
    transacao = transacao_de(banco, numero)
    assert (transacao["status"], transacao["pago_gateway_centavos"]) == ("pago", cobranca["valor_centavos"])
    assert transacao["pago_saldo_centavos"] == 0 and saldo_de(banco, numero) == 5000
    assert carta_de(banco, numero) == "paga" and descumprimentos_de(banco, numero) == 0


@pytest.mark.parametrize("status", ["pendente", "recusada"])
def test_atrasado_credita_codigo_anterior_e_preserva_o_outro_aviso(
        admin, arremate, banco, pix_com_prazo_vencido, status):
    numero, comprador = arremate
    cobranca, outra = pix_com_prazo_vencido(status)
    saldo = saldo_de(banco, numero)

    responder(admin, cobranca["id"], "atrasado")
    creditada = cobranca_de(banco, cobranca["id"])
    assert creditada["status"] == "creditada"
    assert cobranca_de(banco, outra["id"]) == outra
    assert saldo_de(banco, numero) == saldo + cobranca["valor_centavos"]
    assert comprador.get("/minha-conta/arremates").status_code == 200
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"
    assert carta_de(banco, numero) == "arrematada" and descumprimentos_de(banco, numero) == 0

    responder(admin, cobranca["id"], "atrasado")
    assert cobranca_de(banco, cobranca["id"]) == creditada
    assert saldo_de(banco, numero) == saldo + cobranca["valor_centavos"]


@pytest.mark.parametrize("motivo", ["ja_pago", "vencido"])
def test_atrasado_nao_credita_codigo_pendente_de_arremate_fechado(
        admin, app, arremate, banco, cobranca_pix, motivo):
    numero, _ = arremate
    encerrar_sem_quitar_o_pix(app, arremate, banco, motivo)
    antes, saldo = transacao_de(banco, numero), saldo_de(banco, numero)
    responder(admin, cobranca_pix["id"], "atrasado")
    assert cobranca_de(banco, cobranca_pix["id"]) == cobranca_pix
    assert transacao_de(banco, numero) == antes and saldo_de(banco, numero) == saldo


def linha_do_pix(tela, identificador):
    linhas = re.findall(r"<tr\b[^>]*>.*?</tr>", tela, flags=re.DOTALL)
    linha = next((linha for linha in linhas if identificador in linha), None)
    assert linha is not None, identificador
    return linha


@pytest.mark.parametrize("status", ["informada", "pendente", "recusada"])
def test_admin_oferece_as_duas_acoes_apos_o_prazo_na_linha_da_cobranca(
        admin, pix_com_prazo_vencido, status):
    cobranca, _ = pix_com_prazo_vencido(status)
    resposta = admin.get("/admin/pix", query_string={"identificador": cobranca["identificador"]})
    assert resposta.status_code == 200
    linha = linha_do_pix(resposta.get_data(as_text=True), cobranca["identificador"])
    formularios = re.findall(r"<form\b[^>]*>.*?</form>", linha, flags=re.DOTALL)
    destino = f"/admin/pix/{cobranca['id']}"
    confirmar = next(f for f in formularios if f'action="{destino}/confirmar"' in f)
    atrasado = next(f for f in formularios if f'action="{destino}/atrasado"' in f)
    assert "Recebi dentro do prazo" in confirmar and "Recebi depois do prazo" in atrasado
    assert re.search(r'<(?:input|button)\b(?=[^>]*\bname="no_prazo")(?=[^>]*\bvalue="sim")[^>]*>', confirmar)


@pytest.mark.parametrize("mercado_pago", [False, True])
def test_admin_continua_conferindo_pix_informado_apos_mudar_modo(admin, app, arremate, banco, pix_informado,
                                                                 mercado_pago):
    if mercado_pago:
        def abrir(pedido, timeout):
            pytest.fail("A conferência do Pix da loja tentou chamar o Mercado Pago.")

        app.config.update(MERCADO_PAGO_TOKEN="APP_USR-teste", GATEWAY=MercadoPago("APP_USR-teste", abrir=abrir))
    else:
        assert configurar(admin, pix_tipo="").status_code == 303

    tela = admin.get("/admin/pix")
    assert tela.status_code == 200 and pix_informado["identificador"] in tela.get_data(as_text=True)
    resposta = responder(admin, pix_informado["id"], "confirmar")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, "/admin/pix")
    assert transacao_de(banco, arremate[0])["status"] == "pago"


def test_admin_ve_quando_confirmacao_quita_o_arremate(admin, pix_informado):
    resposta = admin.get("/admin/pix")
    assert resposta.status_code == 200
    assert "quita o arremate" in resposta.get_data(as_text=True).casefold()


def test_admin_ve_quando_confirmacao_vai_para_a_carteira(admin, arremate, banco, cobranca_pix):
    numero, comprador = arremate
    dar_saldo(banco, numero, 20000)
    assert pagar(comprador, numero, usar_saldo="sim").status_code == 303
    resposta = admin.get("/admin/pix", query_string={"identificador": cobranca_pix["identificador"]})
    assert resposta.status_code == 200
    assert "vai para a carteira" in resposta.get_data(as_text=True).casefold()



def verificar_codigo_na_tela(resposta, cobranca):
    assert resposta.status_code == 200
    tela = unescape(resposta.get_data(as_text=True))
    assert qr_svg(cobranca["copia_e_cola"]) in tela
    campo = re.search(r'<(?P<tag>[a-z]+)\b[^>]*\bid="pix-codigo"[^>]*>', tela)
    assert campo is not None
    if campo["tag"] == "input":
        assert f'value="{cobranca["copia_e_cola"]}"' in campo[0]
    else:
        conteudo = tela[campo.end():].split(f'</{campo["tag"]}>', 1)[0]
        assert conteudo.strip() == cobranca["copia_e_cola"]
    return tela


def test_gerar_pix_reutiliza_codigo_anterior_e_redireciona_com_seu_id(arremate, banco, cobranca_pix):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    mais_novo = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    assert mais_novo["id"] != cobranca_pix["id"]
    pagina = endereco_pagamento(numero)

    resposta = pagar(comprador, numero, usar_saldo="sim")
    assert (resposta.status_code, resposta.headers["Location"]) == (303, pagina)
    resposta = pagar(comprador, numero)
    assert (resposta.status_code, resposta.headers["Location"]) == (303, f"{pagina}?codigo={cobranca_pix['id']}")
    assert cobrancas_de(banco, numero) == [cobranca_pix, mais_novo]


def test_get_com_codigo_valido_mostra_o_qr_e_payload_selecionados(arremate, banco, cobranca_pix):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    mais_novo = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    pagina = endereco_pagamento(numero)

    verificar_codigo_na_tela(comprador.get(pagina), mais_novo)
    resposta = comprador.get(pagina, query_string={"codigo": cobranca_pix["id"]})
    verificar_codigo_na_tela(resposta, cobranca_pix)


@pytest.mark.parametrize("origem", ["outra_chave", "recusado", "outro_arremate", "ausente"])
def test_get_ignora_codigo_inelegivel_e_mostra_o_pendente_mais_novo(
        admin, app, banco, novos_arremates, pix_configurado, origem):
    (numero, outro), comprador = novos_arremates(3, 4)
    anterior = gerar_cobranca(banco, numero, comprador)
    if origem == "outra_chave":
        assert configurar(admin, pix_chave="(48) 99876-5432").status_code == 303
    elif origem == "recusado":
        preparar_cobranca(app, admin, banco, (numero, comprador), anterior, "recusada")
    elif origem == "outro_arremate":
        anterior = gerar_cobranca(banco, outro, comprador)

    dar_saldo(banco, numero, 5000)
    mais_novo = gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    codigo = 999_999 if origem == "ausente" else anterior["id"]
    resposta = comprador.get(endereco_pagamento(numero), query_string={"codigo": codigo})
    verificar_codigo_na_tela(resposta, mais_novo)


@pytest.fixture
def cinco_codigos(arremate, banco, pix_configurado):
    numero, comprador = arremate
    for centavos in range(0, 5000, 1000):
        dar_saldo(banco, numero, centavos)
        gerar_cobranca(banco, numero, comprador, usar_saldo="sim")
    cobrancas = cobrancas_de(banco, numero)
    assert len(cobrancas) == 5 and all(c["status"] == "pendente" for c in cobrancas)
    return cobrancas


def test_sexto_pix_distinto_para_mesma_chave_e_recusado(arremate, banco, cinco_codigos):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    assert pagar(comprador, numero, usar_saldo="sim").status_code == 422
    assert cobrancas_de(banco, numero) == cinco_codigos


def test_cinco_codigos_da_chave_anterior_nao_bloqueiam_nova_chave(admin, arremate, banco, cinco_codigos):
    numero, comprador = arremate
    assert configurar(admin, pix_chave="(48) 99876-5432").status_code == 303

    nova = gerar_cobranca(banco, numero, comprador)
    assert cobrancas_de(banco, numero) == [*cinco_codigos, nova]
    assert nova["status"] == "pendente"
    assert nova["copia_e_cola"] == copia_e_cola(
        chave="+5548998765432", recebedor="Comercio Sao Joao", cidade="Florianopolis",
        valor=Decimal("200.00"), identificador=nova["identificador"])


@pytest.mark.parametrize("trocar_chave", [False, True])
def test_codigo_anterior_pode_ser_informado_pela_pagina_normal(
        admin, arremate, banco, cobranca_pix, trocar_chave):
    numero, comprador = arremate
    if trocar_chave:
        assert configurar(admin, pix_chave="(48) 99876-5432").status_code == 303
    else:
        dar_saldo(banco, numero, 5000)
        gerar_cobranca(banco, numero, comprador, usar_saldo="sim")

    pagina = endereco_pagamento(numero)
    resposta = comprador.get(pagina)
    assert resposta.status_code == 200
    tela = resposta.get_data(as_text=True)
    anterior = endereco_aviso(numero, cobranca_pix["id"])
    assert cobranca_pix["identificador"] in tela
    assert re.search(rf'<form\b(?=[^>]*\bmethod="post")(?=[^>]*\baction="{anterior}")[^>]*>', tela, re.IGNORECASE)

    resposta = informar(comprador, numero, cobranca_pix["id"])
    assert (resposta.status_code, resposta.headers["Location"]) == (303, pagina)
    assert cobranca_de(banco, cobranca_pix["id"])["status"] == "informada"


def test_pagina_lista_todos_os_codigos_pendentes_da_chave_anterior(admin, arremate, banco, cinco_codigos):
    numero, comprador = arremate
    assert configurar(admin, pix_chave="(48) 99876-5432").status_code == 303
    atual = gerar_cobranca(banco, numero, comprador)
    tela = verificar_codigo_na_tela(comprador.get(endereco_pagamento(numero)), atual)

    for anterior in cinco_codigos:
        assert anterior["identificador"] in tela
        acao = endereco_aviso(numero, anterior["id"])
        assert re.search(rf'<form\b(?=[^>]*\bmethod="post")(?=[^>]*\baction="{acao}")[^>]*>', tela, re.IGNORECASE)


def test_formulario_com_codigo_na_tela_oferece_atualizar_o_pix(arremate, banco, cobranca_pix):
    numero, comprador = arremate
    dar_saldo(banco, numero, 5000)
    tela = verificar_codigo_na_tela(comprador.get(endereco_pagamento(numero)), cobranca_pix)
    assert "Atualizar código Pix" in tela



@pytest.mark.parametrize("depois_do_prazo", [False, True])
def test_admin_preve_credito_quando_parcela_da_carteira_esta_bloqueada(
        admin, app, pix_sem_saldo_disponivel, depois_do_prazo):
    if depois_do_prazo:
        avancar_relogio(app, days=6)
    resposta = admin.get("/admin/pix")
    assert resposta.status_code == 200
    linha = linha_do_pix(resposta.get_data(as_text=True), pix_sem_saldo_disponivel["identificador"])
    assert "vai para a carteira" in linha.casefold()
    assert "quita o arremate" not in linha.casefold()
    if depois_do_prazo:
        assert "Recebi dentro do prazo" in linha and "Recebi depois do prazo" in linha


def test_comprador_ve_identificador_do_pix_creditado_na_carteira(
        admin, arremate, banco, pix_sem_saldo_disponivel):
    numero, comprador = arremate
    cobranca = pix_sem_saldo_disponivel
    assert responder(admin, cobranca["id"], "confirmar").status_code == 303
    assert cobranca_de(banco, cobranca["id"])["status"] == "creditada"
    assert transacao_de(banco, numero)["status"] == "aguardando pagamento"

    resposta = comprador.get(endereco_pagamento(numero))
    assert resposta.status_code == 200
    tela = resposta.get_data(as_text=True)
    assert "foi para a sua carteira" in tela and cobranca["identificador"] in tela


def adicionar_avisos_na_fila(banco, origem):
    identificadores = []
    with transacao(banco, imediata=True):
        for posicao in range(200):
            carta = banco.execute(
                "INSERT INTO cartas (jogo_id, vendedor_id, nome, edicao, condicao, descricao, status)"
                " SELECT c.jogo_id, c.vendedor_id, c.nome, c.edicao, c.condicao, c.descricao, c.status"
                " FROM cartas c JOIN leiloes l ON l.carta_id = c.id WHERE l.id = ?", (origem["leilao_id"],)
            ).lastrowid
            leilao = banco.execute(
                "INSERT INTO leiloes (carta_id, lance_inicial_centavos, incremento_minimo_centavos,"
                " data_inicio, data_fim_prevista, data_fim_real, status, taxa_percentual)"
                " SELECT ?, lance_inicial_centavos, incremento_minimo_centavos, data_inicio, data_fim_prevista,"
                " data_fim_real, status, taxa_percentual FROM leiloes WHERE id = ?", (carta, origem["leilao_id"]),
            ).lastrowid
            banco.execute(
                "INSERT INTO transacoes (leilao_id, comprador_id, valor_centavos, data_hora, status, taxa_centavos,"
                " liquido_centavos, codigo_retirada, prazo_pagamento)"
                " SELECT ?, comprador_id, valor_centavos, data_hora, status, taxa_centavos, liquido_centavos, ?,"
                " prazo_pagamento FROM transacoes WHERE leilao_id = ?",
                (leilao, f"FILA{posicao:03d}", origem["leilao_id"]),
            )
            identificador = f"PIXDAFILA{posicao:03d}"
            payload = copia_e_cola(chave="+5548991234567", recebedor="Comercio Sao Joao", cidade="Florianopolis",
                                   valor=Decimal("200.00"), identificador=identificador)
            banco.execute(
                "INSERT INTO cobrancas_pix (leilao_id, identificador, valor_centavos, saldo_centavos, copia_e_cola,"
                " status, data_criacao, data_informada)"
                " VALUES (?, ?, ?, ?, ?, 'informada', ?, ?)",
                (leilao, identificador, origem["valor_centavos"], origem["saldo_centavos"], payload,
                 origem["data_criacao"], origem["data_informada"]),
            )
            identificadores.append(identificador)
    return identificadores


def test_fila_admin_exibe_todos_os_avisos_acima_de_duzentos(admin, app, banco, pix_informado):
    outros_identificadores = adicionar_avisos_na_fila(banco, pix_informado)
    avancar_relogio(app, days=6)

    resposta = admin.get("/admin/pix")
    assert resposta.status_code == 200
    tela = resposta.get_data(as_text=True)
    esperados = {pix_informado["identificador"], *outros_identificadores}
    encontrados = set(re.findall(r'<td\b[^>]*>\s*([A-Z0-9]{1,25})\s*</td>', tela))
    assert esperados <= encontrados


def test_pix_acima_do_limite_do_br_code_responde_422_sem_criar_cobranca(banco, novos_arremates, pix_configurado):
    (numero,), comprador = novos_arremates(3, valor_do_lance="10000000000,00")
    antes = transacao_de(banco, numero)
    assert (antes["status"], antes["valor_centavos"]) == ("aguardando pagamento", 1_000_000_000_000)

    assert pagar(comprador, numero).status_code == 422
    assert cobrancas_de(banco, numero) == [] and transacao_de(banco, numero) == antes


def outra_sessao_do_comprador(app):
    navegador = app.test_client()
    with navegador.session_transaction() as sessao:
        sessao["csrf"] = CSRF
    assert entrar(navegador, _EMAIL_COMPRADOR).status_code == 303
    return navegador


def em_paralelo(primeira, segunda):
    barreira = Barrier(2)

    def executar(acao):
        barreira.wait(timeout=10)
        return acao()

    with ThreadPoolExecutor(max_workers=2) as executor:
        uma = executor.submit(executar, primeira)
        outra = executor.submit(executar, segunda)
        return uma.result(), outra.result()


def test_duas_geracoes_concorrentes_reutilizam_uma_cobranca(app, arremate, banco, pix_configurado):
    numero, comprador = arremate
    segunda_sessao = outra_sessao_do_comprador(app)
    respostas = em_paralelo(lambda: pagar(comprador, numero), lambda: pagar(segunda_sessao, numero))
    assert all((r.status_code, r.headers["Location"]) == (303, endereco_pagamento(numero)) for r in respostas)
    (cobranca,) = cobrancas_de(banco, numero)
    assert cobranca["status"] == "pendente"


def test_aviso_pix_e_pagamento_com_saldo_concorrentes_nao_sucedem_juntos(app, arremate, banco, cobranca_pix):
    numero, comprador = arremate
    segunda_sessao = outra_sessao_do_comprador(app)
    dar_saldo(banco, numero, 20000)
    aviso, saldo = em_paralelo(lambda: informar(comprador, numero, cobranca_pix["id"]),
                               lambda: pagar(segunda_sessao, numero, usar_saldo="sim"))

    cobranca = cobranca_de(banco, cobranca_pix["id"])
    if cobranca["status"] == "informada":
        assert (aviso.status_code, saldo.status_code) == (303, 422)
        assert transacao_de(banco, numero)["status"] == "aguardando pagamento" and saldo_de(banco, numero) == 20000
    else:
        assert cobranca == cobranca_pix
        assert (saldo.status_code, saldo.headers["Location"]) == (303, "/minha-conta/arremates")
        assert transacao_de(banco, numero)["status"] == "pago" and saldo_de(banco, numero) == 0


def test_confirmacoes_concorrentes_aplicam_um_unico_pagamento(admin, app, arremate, banco, correio, pix_informado):
    numero, _ = arremate
    outro_admin = navegador_admin(app)
    antes = contar_operacao(banco, "pagamento de arremate")
    respostas = em_paralelo(lambda: responder(admin, pix_informado["id"], "confirmar"),
                             lambda: responder(outro_admin, pix_informado["id"], "confirmar"))

    assert any(r.status_code == 303 and r.headers["Location"] == "/admin/pix" for r in respostas)
    assert transacao_de(banco, numero)["status"] == "pago"
    assert cobranca_de(banco, pix_informado["id"])["status"] == "paga"
    assert contar_operacao(banco, "pagamento de arremate") == antes + 1
    assert len(correio.enviados) == 1 and saldo_de(banco, numero) == 0
