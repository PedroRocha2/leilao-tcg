"""Os e-mails que a loja manda: leilão aprovado, leilão recusado, leilão encerrado e pagamento confirmado.

Nenhum teste usa a rede: `CorreioFalso` guarda os e-mails que a loja mandaria.
"""
import pytest

from apoio import (CSRF, CorreioFalso, aprovar_leilao, avancar_relogio, criar_conta, criar_leilao, lance_json,
                   leiloes_criados, navegador_admin, no_fuso_da_loja)
from app.apresentacao import FUSO_DA_LOJA
from app.db import de_texto
from app.dominio.dinheiro import de_centavos, formatar_reais

LOJA = "https://loja.exemplo.com"
CARTA = "Charizard, Base Set (4/102)"
VENDEDORA, COMPRADOR, PERDEDORA = "ana@teste.com", "bruno@teste.com", "carla@teste.com"


@pytest.fixture
def correio(app):
    app.config["CORREIO"] = CorreioFalso()
    return app.config["CORREIO"]


def nova_conta(app, email, cpf, nome):
    navegador = app.test_client()
    with navegador.session_transaction() as sessao:
        sessao["csrf"] = CSRF
    assert criar_conta(navegador, email=email, cpf=cpf, nome=nome).status_code == 303
    return navegador


@pytest.fixture
def ana(app, correio):
    return nova_conta(app, VENDEDORA, "529.982.247-25", "Ana Souza")


@pytest.fixture
def bruno(app, correio):
    return nova_conta(app, COMPRADOR, "111.444.777-35", "Bruno Lima")


@pytest.fixture
def leilao(app, ana, banco):
    """O leilão do Charizard criado pela Ana, ainda aguardando a aprovação da loja."""
    assert criar_leilao(ana, app, lance_inicial="100,00").status_code == 303
    return leiloes_criados(banco)[-1]["id"]


def encerrar_pelo_relogio(app, **pedido):
    """O prazo do leilão passa e um pedido qualquer, de um visitante, faz a loja encerrá-lo."""
    avancar_relogio(app, days=3, hours=1)
    assert app.test_client().get("/", **pedido).status_code == 200


@pytest.fixture
def arrematado(app, leilao, bruno):
    """A loja aprova, o Bruno dá R$ 200,00 e o prazo do leilão termina."""
    aprovar_leilao(app, leilao)
    assert lance_json(bruno, leilao, "200,00").status_code == 201
    encerrar_pelo_relogio(app)
    return leilao


def quando(texto_do_banco):
    return de_texto(texto_do_banco).astimezone(FUSO_DA_LOJA).strftime("%d/%m/%Y às %H:%M")


def linha_do_leilao(banco, numero):
    return banco.execute("SELECT * FROM leiloes WHERE id = ?", (numero,)).fetchone()


def arremate_de(banco, numero):
    return banco.execute("SELECT * FROM transacoes WHERE leilao_id = ?", (numero,)).fetchone()


def recusar(app, numero, motivo):
    return navegador_admin(app).post(f"/admin/leiloes/{numero}/recusar", data={"csrf_token": CSRF, "motivo": motivo})


def um_email(correio, assunto):
    ((destinatario, texto),) = [(para, texto) for para, titulo, texto in correio.enviados if titulo == assunto]
    return destinatario, texto


def assuntos(correio):
    return [assunto for _, assunto, _ in correio.enviados]


def tem_saudacao_e_assinatura(texto, nome):
    return texto.startswith(f"Olá, {nome}.\n") and texto.rstrip().endswith("\nLeilão TCG")


def test_aprovacao_avisa_o_vendedor_de_que_o_leilao_ja_recebe_lances(app, banco, correio, leilao):
    aprovar_leilao(app, leilao)

    assert assuntos(correio) == ["Leilão aprovado: Charizard"]
    destinatario, texto = um_email(correio, "Leilão aprovado: Charizard")
    assert destinatario == VENDEDORA and tem_saudacao_e_assinatura(texto, "Ana Souza")
    fim = quando(linha_do_leilao(banco, leilao)["data_fim_prevista"])
    for trecho in (f"A loja conferiu {CARTA}, e aprovou o leilão.",
                   f"O leilão já está recebendo lances e termina em {fim}.",
                   f"Lance inicial: {formatar_reais(100)}"):
        assert trecho in texto
    # Sem endereço público, o e-mail não leva um link que só abriria na máquina da loja.
    assert "http" not in texto and "O leilão começa em" not in texto


def test_aprovacao_antes_do_inicio_avisa_quando_o_leilao_comeca(app, ana, banco, correio):
    criar_leilao(ana, app, inicio=no_fuso_da_loja(app, days=1), fim=no_fuso_da_loja(app, days=4))
    criado = leiloes_criados(banco)[-1]
    aprovar_leilao(app, criado["id"])

    _, texto = um_email(correio, "Leilão aprovado: Charizard")
    assert (f"O leilão começa em {quando(criado['data_inicio'])} e termina em "
            f"{quando(criado['data_fim_prevista'])}.") in texto
    assert "já está recebendo lances" not in texto


def test_aprovacao_leva_o_endereco_do_leilao_quando_a_loja_tem_endereco_publico(app, correio, leilao):
    app.config["URL_PUBLICA"] = LOJA
    aprovar_leilao(app, leilao)
    assert f"{LOJA}/leiloes/{leilao}" in um_email(correio, "Leilão aprovado: Charizard")[1]


def test_aprovacao_repetida_ou_de_leilao_que_nao_existe_nao_manda_email(app, correio, leilao):
    aprovar_leilao(app, leilao)
    aprovar_leilao(app, leilao)
    aprovar_leilao(app, 9999)
    assert assuntos(correio) == ["Leilão aprovado: Charizard"]


def test_recusa_avisa_o_vendedor_com_o_motivo(app, correio, leilao):
    assert recusar(app, leilao, "  Carta com vinco no canto superior.  ").status_code == 303

    assert assuntos(correio) == ["Leilão recusado: Charizard"]
    destinatario, texto = um_email(correio, "Leilão recusado: Charizard")
    assert destinatario == VENDEDORA and tem_saudacao_e_assinatura(texto, "Ana Souza")
    assert f"A loja recusou o leilão de {CARTA}." in texto
    assert "Motivo: Carta com vinco no canto superior." in texto and "Motivo:  " not in texto
    assert "http" not in texto


def test_recusa_leva_o_endereco_de_vender_quando_a_loja_tem_endereco_publico(app, correio, leilao):
    app.config["URL_PUBLICA"] = LOJA
    recusar(app, leilao, "Edição diferente da anunciada.")
    assert f"{LOJA}/vender" in um_email(correio, "Leilão recusado: Charizard")[1]


def test_recusa_sem_motivo_ou_repetida_nao_manda_email(app, banco, correio, leilao):
    recusar(app, leilao, "   ")
    assert correio.enviados == [] and linha_do_leilao(banco, leilao)["status"] == "pendente"

    recusar(app, leilao, "Carta falsificada.")
    recusar(app, leilao, "Outro motivo.")
    assert assuntos(correio) == ["Leilão recusado: Charizard"]
    assert "Motivo: Carta falsificada." in correio.enviados[0][2]


def test_encerramento_avisa_quem_arrematou_do_valor_e_do_prazo_sem_o_codigo(banco, correio, arrematado):
    arremate = arremate_de(banco, arrematado)
    destinatario, texto = um_email(correio, "Você arrematou: Charizard")
    assert destinatario == COMPRADOR and tem_saudacao_e_assinatura(texto, "Bruno Lima")
    for trecho in (f"Você arrematou {CARTA}, por {formatar_reais(200)}.",
                   f"Pague até {quando(arremate['prazo_pagamento'])} em Minha Conta > Arremates.",
                   "O código de retirada chega por e-mail depois do pagamento."):
        assert trecho in texto
    assert arremate["codigo_retirada"] not in texto
    # RNF06: quem compra não fica sabendo quem vendeu.
    assert "Ana Souza" not in texto and VENDEDORA not in texto
    assert "http" not in texto


def test_encerramento_avisa_o_vendedor_do_arremate_da_taxa_e_do_repasse(banco, correio, arrematado):
    arremate = arremate_de(banco, arrematado)
    destinatario, texto = um_email(correio, "Leilão encerrado: Charizard")
    assert destinatario == VENDEDORA and tem_saudacao_e_assinatura(texto, "Ana Souza")
    for trecho in (f"O leilão de {CARTA}, terminou com a carta arrematada por {formatar_reais(200)}.",
                   f"Taxa da loja: {formatar_reais(de_centavos(arremate['taxa_centavos']))}",
                   f"Você recebe {formatar_reais(de_centavos(arremate['liquido_centavos']))} na carteira quando o "
                   "comprador retirar a carta.",
                   f"O comprador tem até {quando(arremate['prazo_pagamento'])} para pagar."):
        assert trecho in texto
    assert (arremate["taxa_centavos"], arremate["liquido_centavos"]) == (2000, 18000)
    # RNF06: quem vende não fica sabendo quem comprou, e o código de retirada é só do comprador.
    assert "Bruno Lima" not in texto and COMPRADOR not in texto
    assert arremate["codigo_retirada"] not in texto and "http" not in texto


def test_encerramento_manda_um_aviso_a_cada_um_e_nao_repete(app, ana, bruno, correio, arrematado):
    for navegador in (ana, bruno, app.test_client()):
        assert navegador.get("/").status_code == 200
    assert sorted(assuntos(correio)) == ["Leilão aprovado: Charizard", "Leilão encerrado: Charizard",
                                         "Você arrematou: Charizard"]


def test_encerramento_leva_os_enderecos_quando_a_loja_tem_endereco_publico(app, correio, leilao, bruno):
    app.config["URL_PUBLICA"] = LOJA
    aprovar_leilao(app, leilao)
    assert lance_json(bruno, leilao, "200,00").status_code == 201
    encerrar_pelo_relogio(app)

    assert f"{LOJA}/minha-conta/arremates" in um_email(correio, "Você arrematou: Charizard")[1]
    assert f"{LOJA}/vender" in um_email(correio, "Leilão encerrado: Charizard")[1]


def test_endereco_de_quem_dispara_o_encerramento_nao_vai_para_os_emails(app, correio, leilao, bruno):
    """O pedido que encerra o leilão pode ser de qualquer visitante: o endereço dele não entra no e-mail."""
    aprovar_leilao(app, leilao)
    assert lance_json(bruno, leilao, "200,00").status_code == 201
    encerrar_pelo_relogio(app, base_url="https://malicioso.exemplo")

    assert sorted(assuntos(correio)[1:]) == ["Leilão encerrado: Charizard", "Você arrematou: Charizard"]
    assert all("malicioso.exemplo" not in texto and "http" not in texto for _, _, texto in correio.enviados)


def test_contas_da_carga_inicial_nao_recebem_email(banco, correio, arrematado):
    """O mesmo pedido encerra leilões da carga inicial, de contas com endereço em `.invalid`, que não existe."""
    da_carga = banco.execute(
        "SELECT COUNT(*) FROM transacoes t JOIN usuarios u ON u.id = t.comprador_id"
        " WHERE u.email LIKE '%.invalid'").fetchone()[0]
    assert da_carga > 0
    assert {destinatario for destinatario, _, _ in correio.enviados} == {VENDEDORA, COMPRADOR}


def test_quem_perdeu_o_leilao_nao_recebe_email(app, correio, leilao, bruno):
    carla = nova_conta(app, PERDEDORA, "390.533.447-05", "Carla Dias")
    aprovar_leilao(app, leilao)
    assert lance_json(carla, leilao, "150,00").status_code == 201
    assert lance_json(bruno, leilao, "200,00").status_code == 201
    encerrar_pelo_relogio(app)

    assert um_email(correio, "Você arrematou: Charizard")[0] == COMPRADOR
    assert PERDEDORA not in [destinatario for destinatario, _, _ in correio.enviados]
    assert all("Carla Dias" not in texto for _, _, texto in correio.enviados)


def test_encerramento_sem_lances_avisa_so_o_vendedor(app, banco, correio, leilao):
    aprovar_leilao(app, leilao)
    encerrar_pelo_relogio(app)

    assert linha_do_leilao(banco, leilao)["status"] == "encerrado" and arremate_de(banco, leilao) is None
    assert assuntos(correio) == ["Leilão aprovado: Charizard", "Leilão encerrado: Charizard"]
    destinatario, texto = um_email(correio, "Leilão encerrado: Charizard")
    assert destinatario == VENDEDORA and tem_saudacao_e_assinatura(texto, "Ana Souza")
    assert f"O leilão de {CARTA}, terminou sem lances." in texto and "Retire a carta na loja." in texto
    assert "arrematada" not in texto and "Taxa da loja" not in texto


def test_servidor_de_email_fora_do_ar_nao_impede_aprovar_recusar_nem_encerrar(app, ana, banco, bruno, correio):
    correio.fora_do_ar = True
    criar_leilao(ana, app, lance_inicial="100,00")
    criar_leilao(ana, app, lance_inicial="100,00")
    aprovado, recusado = (linha["id"] for linha in leiloes_criados(banco))

    pagina = aprovar_leilao(app, aprovado)
    assert "aprovado" in pagina and linha_do_leilao(banco, aprovado)["status"] == "ativo"
    assert recusar(app, recusado, "Carta falsificada.").status_code == 303
    assert linha_do_leilao(banco, recusado)["status"] == "cancelado"

    assert lance_json(bruno, aprovado, "200,00").status_code == 201
    encerrar_pelo_relogio(app)
    assert linha_do_leilao(banco, aprovado)["status"] == "encerrado"
    assert arremate_de(banco, aprovado)["status"] == "aguardando pagamento"
    assert correio.enviados == []


def test_pagamento_confirmado_continua_mandando_o_codigo_de_retirada(banco, bruno, correio, arrematado):
    pago = bruno.post(f"/minha-conta/arremates/{arrematado}/pagar", data={"csrf_token": CSRF, "forma": "pix"})
    assert pago.status_code == 303

    assert assuntos(correio)[0] == "Leilão aprovado: Charizard"
    assert sorted(assuntos(correio)[1:3]) == ["Leilão encerrado: Charizard", "Você arrematou: Charizard"]
    assert assuntos(correio)[3:] == ["Pagamento confirmado: Charizard"]
    destinatario, texto = um_email(correio, "Pagamento confirmado: Charizard")
    assert destinatario == COMPRADOR
    assert f"Código de retirada: {arremate_de(banco, arrematado)['codigo_retirada']}" in texto
