import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage

from app.apresentacao import FUSO_DA_LOJA
from app.dominio.dinheiro import formatar_reais
from app.dominio.leiloes import Leilao

TEMPO_LIMITE = 10
PORTA_PADRAO = 587
PORTA_SSL = 465


class CorreioIndisponivel(Exception):
    pass


class CorreioLocal:
    """Sem SMTP configurado: não envia nada."""
    externo = False

    def enviar(self, destinatario: str, assunto: str, texto: str) -> None:
        return None


class CorreioSMTP:
    externo = True

    def __init__(self, servidor: str, porta: int = PORTA_PADRAO, usuario: str = "", senha: str = "",
                 remetente: str = ""):
        self._servidor, self._porta = servidor, porta
        self._usuario, self._senha = usuario, senha
        self._remetente = remetente or usuario
        if not self._remetente:
            raise ValueError("O e-mail precisa de um remetente: informe o remetente ou o usuário do servidor.")

    def enviar(self, destinatario: str, assunto: str, texto: str) -> None:
        try:
            mensagem = EmailMessage()
            mensagem["From"] = self._remetente
            mensagem["To"] = destinatario
            # Sem quebras de linha, o nome da carta não injeta cabeçalhos.
            mensagem["Subject"] = " ".join(assunto.split())
            mensagem.set_content(texto)
            with self._conectar() as smtp:
                if self._usuario:
                    smtp.login(self._usuario, self._senha)
                smtp.send_message(mensagem)
        except (OSError, smtplib.SMTPException, ValueError) as erro:
            raise CorreioIndisponivel(f"o servidor de e-mail {self._servidor} não enviou a mensagem: {erro}") from erro

    def _conectar(self):
        contexto = ssl.create_default_context()
        if self._porta == PORTA_SSL:
            return smtplib.SMTP_SSL(self._servidor, self._porta, timeout=TEMPO_LIMITE, context=contexto)
        smtp = smtplib.SMTP(self._servidor, self._porta, timeout=TEMPO_LIMITE)
        try:
            smtp.ehlo()
            if smtp.has_extn("starttls"):
                smtp.starttls(context=contexto)
                smtp.ehlo()
            elif self._usuario:
                # Sem TLS, a senha passaria aberta pela rede.
                raise smtplib.SMTPException("o servidor não oferece conexão cifrada (STARTTLS)")
        except BaseException:
            smtp.close()
            raise
        return smtp


def aviso_de_pagamento(leilao: Leilao, link: str | None = None) -> tuple[str, str]:
    """O código fica fora do assunto, que aparece nas notificações."""
    arremate, carta = leilao.transacao, leilao.carta
    linhas = [
        f"Olá, {arremate.comprador.nome}.",
        "",
        f"Recebemos o pagamento de {formatar_reais(arremate.valor)} pelo arremate de {carta.nome}, {carta.edicao}.",
        "",
        f"Código de retirada: {arremate.codigoRetirada}",
        "",
        "Apresente este código no balcão da loja para retirar a carta. Não o compartilhe: é ele que a loja "
        "confere na entrega.",
    ]
    if link:
        linhas += ["", f"O código também fica em Minha Conta > Arremates: {link}"]
    linhas += ["", "Leilão TCG"]
    return f"Pagamento confirmado: {carta.nome}", "\n".join(linhas)


def _data_hora_do_aviso(momento: datetime) -> str:
    return momento.astimezone(FUSO_DA_LOJA).strftime("%d/%m/%Y às %H:%M")


def _texto_do_aviso(nome: str, linhas: list[str], link: str | None, texto_do_link: str) -> str:
    mensagem = [f"Olá, {nome}.", "", *linhas]
    if link:
        mensagem += ["", f"{texto_do_link}: {link}"]
    mensagem += ["", "Leilão TCG"]
    return "\n".join(mensagem)


def aviso_de_aprovacao(leilao: Leilao, agora: datetime, link: str | None = None) -> tuple[str, str]:
    carta = leilao.carta
    fim = _data_hora_do_aviso(leilao.dataFimPrevista)
    if leilao.estaAberto(agora):
        horario = f"O leilão já está recebendo lances e termina em {fim}."
    else:
        inicio = _data_hora_do_aviso(leilao.dataInicio)
        horario = f"O leilão começa em {inicio} e termina em {fim}."
    linhas = [
        f"A loja conferiu {carta.nome}, {carta.edicao}, e aprovou o leilão.",
        horario,
        f"Lance inicial: {formatar_reais(leilao.lanceInicial)}",
    ]
    return f"Leilão aprovado: {carta.nome}", _texto_do_aviso(carta.vendedor.nome, linhas, link, "Veja o leilão")


def aviso_de_recusa(leilao: Leilao, link: str | None = None) -> tuple[str, str]:
    carta = leilao.carta
    linhas = [
        f"A loja recusou o leilão de {carta.nome}, {carta.edicao}.",
        f"Motivo: {leilao.motivoRecusa}",
    ]
    return f"Leilão recusado: {carta.nome}", _texto_do_aviso(carta.vendedor.nome, linhas, link, "Acesse Vender")


def aviso_de_arremate(leilao: Leilao, link: str | None = None) -> tuple[str, str]:
    arremate, carta = leilao.transacao, leilao.carta
    linhas = [
        f"Você arrematou {carta.nome}, {carta.edicao}, por {formatar_reais(arremate.valor)}.",
        f"Pague até {_data_hora_do_aviso(arremate.prazoPagamento)} em Minha Conta > Arremates.",
        "O código de retirada chega por e-mail depois do pagamento.",
    ]
    texto = _texto_do_aviso(arremate.comprador.nome, linhas, link, "Acesse Meus arremates")
    return f"Você arrematou: {carta.nome}", texto


def aviso_de_encerramento(leilao: Leilao, link: str | None = None) -> tuple[str, str]:
    arremate, carta = leilao.transacao, leilao.carta
    if arremate is None:
        linhas = [
            f"O leilão de {carta.nome}, {carta.edicao}, terminou sem lances.",
            "Retire a carta na loja.",
        ]
    else:
        linhas = [
            f"O leilão de {carta.nome}, {carta.edicao}, terminou com a carta arrematada "
            f"por {formatar_reais(arremate.valor)}.",
            f"Taxa da loja: {formatar_reais(arremate.taxa)}",
            f"Você recebe {formatar_reais(arremate.valorLiquido)} na carteira quando o comprador retirar a carta.",
            f"O comprador tem até {_data_hora_do_aviso(arremate.prazoPagamento)} para pagar.",
        ]
    return f"Leilão encerrado: {carta.nome}", _texto_do_aviso(carta.vendedor.nome, linhas, link, "Acesse Vender")
