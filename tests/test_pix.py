import re
from decimal import Decimal
from xml.etree import ElementTree

import pytest

from app.pix import (TIPOS_DE_CHAVE, PixInvalido, copia_e_cola, normalizar_chave, normalizar_cidade,
                     normalizar_recebedor, novo_identificador, qr_svg)

_CHAVE = "123e4567-e12b-12d1-a456-426655440000"
_SVG = "{http://www.w3.org/2000/svg}"


def test_tipos_de_chave_pix():
    assert TIPOS_DE_CHAVE == {
        "cpf": "CPF", "cnpj": "CNPJ", "celular": "Celular", "email": "E-mail", "aleatoria": "Chave aleatória",
    }


@pytest.mark.parametrize("tipo, chave, esperada", [
    ("cpf", "529.982.247-25", "52998224725"),
    ("cpf", " 52998224725 ", "52998224725"),
    ("cnpj", "04.252.011/0001-10", "04252011000110"),
    ("cnpj", "04252011000110", "04252011000110"),
    ("celular", "(48) 99123-4567", "+5548991234567"),
    ("celular", "48991234567", "+5548991234567"),
    ("celular", "+55 48 99123-4567", "+5548991234567"),
    ("celular", "+5548991234567", "+5548991234567"),
    ("email", " Loja.Pix+Vendas@Exemplo.COM ", "loja.pix+vendas@exemplo.com"),
    ("email", "a" * 65 + "@exemplo.com", "a" * 65 + "@exemplo.com"),
    ("aleatoria", _CHAVE.upper(), _CHAVE),
])
def test_normaliza_chave_pix(tipo, chave, esperada):
    assert normalizar_chave(tipo, chave) == esperada


@pytest.mark.parametrize("tipo, chave, mensagem", [
    ("cpf", "529.982.247-24", "CPF"),
    ("cpf", "11111111111", "CPF"),
    ("cpf", "５２９９８２２４７２５", "CPF"),
    ("cnpj", "04.252.011/0001-00", "CNPJ"),
    ("cnpj", "00000000000000", "CNPJ"),
    ("cnpj", "04.252.011/0001-1X", "CNPJ"),
    ("celular", "(48) 8123-4567", "celular"),
    ("celular", "+54 48 99123-4567", "celular"),
    ("celular", "(08) 99123-4567", "celular"),
    ("email", "loja.exemplo.com", "e-mail"),
    ("email", "loja..pix@exemplo.com", "e-mail"),
    ("email", "loja@-exemplo.com", "e-mail"),
    ("email", "a" * 66 + "@exemplo.com", "e-mail"),
    ("aleatoria", _CHAVE.replace("-", ""), "aleatória"),
    ("aleatoria", _CHAVE[:-1] + "g", "aleatória"),
    ("telefone", "", "tipo de chave"),
])
def test_recusa_chave_pix_invalida(tipo, chave, mensagem):
    with pytest.raises(PixInvalido, match=mensagem):
        normalizar_chave(tipo, chave)


def test_normaliza_acentos_e_espacos_do_recebedor_e_da_cidade():
    assert normalizar_recebedor("  Comércio\t São   João & Cia. ") == "Comercio Sao Joao & Cia."
    assert normalizar_cidade("  São  Luís\n") == "Sao Luis"


@pytest.mark.parametrize("normalizar, limite", [(normalizar_recebedor, 25), (normalizar_cidade, 15)])
def test_normaliza_texto_ate_o_limite_do_campo(normalizar, limite):
    assert normalizar("á") == "a"
    assert normalizar("É" * limite) == "E" * limite
    for texto in (" ", "A" * (limite + 1), "Loja ✨", "Loja\x00"):
        with pytest.raises(PixInvalido, match=rf"1 a {limite} caracteres"):
            normalizar(texto)


def test_gera_identificadores_pix_validos_e_distintos():
    identificadores = {novo_identificador(123) for _ in range(100)}
    assert len(identificadores) == 100
    identificadores.add(novo_identificador(9_223_372_036_854_775_807))
    assert all(re.fullmatch(r"[A-Z0-9]{1,25}", identificador) for identificador in identificadores)


def test_reproduz_exemplo_do_banco_central_sem_valor():
    texto = copia_e_cola(chave=_CHAVE, recebedor="Fulano de Tal", cidade="BRASILIA", valor=None, identificador="***")
    assert texto == ("00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000520400005303986"
                     "5802BR5913Fulano de Tal6008BRASILIA62070503***63041D3D")


def test_gera_pix_com_valor_e_identificador_da_cobranca():
    texto = copia_e_cola(chave=_CHAVE, recebedor="Fulano de Tal", cidade="BRASÍLIA", valor=Decimal("100.5"),
                         identificador="L123AB")
    assert texto == ("00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000520400005303986"
                     "5406100.505802BR5913Fulano de Tal6008BRASILIA62100506L123AB6304B2E0")


def test_pix_aceita_os_limites_da_chave_do_valor_e_do_identificador():
    chave = normalizar_chave("email", "a" * 65 + "@exemplo.com")
    texto = copia_e_cola(chave=chave, recebedor="Loja", cidade="Recife", valor=Decimal("9999999999.99"),
                         identificador="A" * 25)
    assert texto.startswith("00020126990014br.gov.bcb.pix0177" + chave)
    assert "54139999999999.99" in texto
    assert "62290525" + "A" * 25 in texto


@pytest.mark.parametrize("valor", [
    Decimal("0"), Decimal("-1"), Decimal("0.001"), Decimal("1.230"),
    Decimal("10000000000"), Decimal("1e999"), Decimal("NaN"), Decimal("Infinity"), None,
])
def test_recusa_valor_pix_invalido(valor):
    with pytest.raises(PixInvalido, match="valor"):
        copia_e_cola(chave=_CHAVE, recebedor="Loja", cidade="Recife", valor=valor, identificador="L1")


@pytest.mark.parametrize("identificador", ["", "a1", "A-B", "A" * 26, "**", "Á1"])
def test_recusa_identificador_pix_invalido(identificador):
    with pytest.raises(PixInvalido, match="identificador"):
        copia_e_cola(chave=_CHAVE, recebedor="Loja", cidade="Recife", valor=Decimal("1"), identificador=identificador)


@pytest.mark.parametrize("chave", ["", "a" * 78, "á", "chave com espaços", "chave\x00"])
def test_recusa_chave_que_nao_cabe_no_campo_pix(chave):
    with pytest.raises(PixInvalido, match="chave Pix"):
        copia_e_cola(chave=chave, recebedor="Loja", cidade="Recife", valor=Decimal("1"), identificador="L1")


def test_qr_inline_tem_fundo_branco_e_margem_de_quatro_modulos():
    svg = qr_svg("123")
    assert svg.startswith("<svg")
    raiz = ElementTree.fromstring(svg)
    assert raiz.tag == _SVG + "svg"
    assert raiz.attrib["viewBox"] == "0 0 29 29"
    assert "width" not in raiz.attrib and "height" not in raiz.attrib
    fundo, modulos = raiz.findall(_SVG + "path")
    assert fundo.attrib["fill"] == "#fff"
    assert fundo.attrib["d"] == "M0 0h29v29h-29z"
    assert modulos.attrib["stroke"] == "#000"
    assert modulos.attrib["d"].startswith("M4 4.5")


def test_qr_aumenta_com_o_texto_sem_inserir_marcacao_do_texto():
    texto = "<script>alert(1)</script>" * 8
    svg = qr_svg(texto)
    assert "<script" not in svg
    curto = ElementTree.fromstring(qr_svg("123"))
    longo = ElementTree.fromstring(svg)
    assert int(longo.attrib["viewBox"].split()[2]) > int(curto.attrib["viewBox"].split()[2])


def test_recusa_texto_que_nao_cabe_no_qr():
    with pytest.raises(PixInvalido, match="Reduza"):
        qr_svg("a" * 5000)
