import re
import secrets
from binascii import crc_hqx
from decimal import Decimal
from io import BytesIO
from unicodedata import combining, normalize

import segno

from app.dominio.cpf import cpf_valido, somente_digitos

TIPOS_DE_CHAVE: dict[str, str] = {
    "cpf": "CPF",
    "cnpj": "CNPJ",
    "celular": "Celular",
    "email": "E-mail",
    "aleatoria": "Chave aleatória",
}

_CPF = re.compile(r"[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}")
_CNPJ = re.compile(r"[0-9]{14}|[0-9]{2}\.[0-9]{3}\.[0-9]{3}/[0-9]{4}-[0-9]{2}")
_PESOS_CNPJ = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CELULAR = re.compile(r"(?:\+55 *)?(?:\([1-9][0-9]\)|[1-9][0-9]) *9[0-9]{4}-?[0-9]{4}")
_PARTE_EMAIL = r"[a-z0-9!#$%&'*+/=?^`_{|}~-]+"
_ROTULO_DOMINIO = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EMAIL = re.compile(rf"{_PARTE_EMAIL}(?:\.{_PARTE_EMAIL})*@{_ROTULO_DOMINIO}(?:\.{_ROTULO_DOMINIO})+")
_ALEATORIA = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_IDENTIFICADOR = re.compile(r"[A-Z0-9]{1,25}")


class PixInvalido(ValueError):
    pass


def _digito_cnpj(base: str) -> str:
    pesos = _PESOS_CNPJ[-len(base):]
    resto = sum(int(digito) * peso for digito, peso in zip(base, pesos)) % 11
    return str(0 if resto < 2 else 11 - resto)


def normalizar_chave(tipo: str, chave: str) -> str:
    chave = chave.strip()
    if tipo == "cpf":
        if _CPF.fullmatch(chave) and cpf_valido(chave):
            return somente_digitos(chave)
        raise PixInvalido("Informe um CPF válido de 11 dígitos.")
    if tipo == "cnpj":
        if _CNPJ.fullmatch(chave):
            numeros = somente_digitos(chave)
            if (numeros != numeros[0] * 14 and numeros[12] == _digito_cnpj(numeros[:12])
                    and numeros[13] == _digito_cnpj(numeros[:13])):
                return numeros
        raise PixInvalido("Informe um CNPJ válido de 14 dígitos.")
    if tipo == "celular":
        if _CELULAR.fullmatch(chave):
            return "+55" + somente_digitos(chave)[-11:]
        raise PixInvalido("Informe um celular brasileiro com DDD, como (48) 99123-4567.")
    if tipo == "email":
        if chave.isascii() and len(chave) <= 77 and _EMAIL.fullmatch(chave.lower()):
            return chave.lower()
        raise PixInvalido("Informe um e-mail válido com até 77 caracteres.")
    if tipo == "aleatoria":
        if _ALEATORIA.fullmatch(chave.lower()):
            return chave.lower()
        raise PixInvalido("Copie a chave aleatória de 36 caracteres com hífens do aplicativo do banco.")
    raise PixInvalido("Selecione um tipo de chave Pix válido.")


def _normalizar_texto(texto: str, campo: str, limite: int) -> str:
    sem_acentos = "".join(letra for letra in normalize("NFD", texto) if not combining(letra))
    limpo = " ".join(sem_acentos.split())
    if not 1 <= len(limpo) <= limite or not limpo.isascii() or not limpo.isprintable():
        raise PixInvalido(f"Informe {campo} com 1 a {limite} caracteres, usando letras latinas e símbolos ASCII.")
    return limpo


def normalizar_recebedor(nome: str) -> str:
    return _normalizar_texto(nome, "o nome do recebedor", 25)


def normalizar_cidade(cidade: str) -> str:
    return _normalizar_texto(cidade, "a cidade", 15)


def novo_identificador(leilao_id: int) -> str:
    return f"L{leilao_id % 10_000:04d}{secrets.token_hex(10).upper()}"


def _campo(codigo: str, conteudo: str) -> str:
    return f"{codigo}{len(conteudo):02d}{conteudo}"


def _campo_valor(valor: Decimal) -> str:
    if not isinstance(valor, Decimal) or not valor.is_finite() or valor <= 0:
        raise PixInvalido("Informe um valor maior que zero para o Pix.")
    if valor.as_tuple().exponent < -2:
        raise PixInvalido("Informe o valor do Pix com até duas casas decimais.")
    if valor.adjusted() > 9:
        raise PixInvalido("Informe um valor do Pix de até R$ 9.999.999.999,99.")
    return _campo("54", format(valor, ".2f"))


def copia_e_cola(*, chave: str, recebedor: str, cidade: str, valor: Decimal, identificador: str) -> str:
    """Recebe a chave normalizada. O exemplo sem valor do BC usa None e txid ***."""
    if not 1 <= len(chave) <= 77 or not chave.isascii() or not chave.isprintable() or " " in chave:
        raise PixInvalido("Informe uma chave Pix normalizada com até 77 caracteres.")
    if identificador != "***" and not _IDENTIFICADOR.fullmatch(identificador):
        raise PixInvalido("Informe um identificador Pix de 1 a 25 caracteres, com letras maiúsculas e números.")
    conta = _campo("00", "br.gov.bcb.pix") + _campo("01", chave)
    campo_valor = "" if valor is None and identificador == "***" else _campo_valor(valor)
    dados = (_campo("00", "01") + _campo("26", conta) + _campo("52", "0000") + _campo("53", "986")
             + campo_valor + _campo("58", "BR") + _campo("59", normalizar_recebedor(recebedor))
             + _campo("60", normalizar_cidade(cidade)) + _campo("62", _campo("05", identificador)) + "6304")
    return f"{dados}{crc_hqx(dados.encode('ascii'), 0xFFFF):04X}"


def qr_svg(texto: str) -> str:
    try:
        qr = segno.make(texto, error="M", micro=False, boost_error=False)
    except segno.DataOverflowError as erro:
        raise PixInvalido("Reduza o tamanho do texto para gerar o QR Code.") from erro
    saida = BytesIO()
    qr.save(saida, kind="svg", border=4, dark="#000", light="#fff", omitsize=True, xmldecl=False, nl=False)
    return saida.getvalue().decode("utf-8")
