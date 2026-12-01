import secrets
from datetime import datetime
from decimal import Decimal

from app.db import transacao
from app.dominio.financeiro import ZERO, OperacaoRecusada, StatusTransacao, Transacao
from app.dominio.leiloes import Leilao, StatusCarta
from app.dominio.loja import ConfiguracaoLoja
from app.mercado_pago import MOEDA, PagamentoNoGateway
from app.pix import PixInvalido, copia_e_cola, novo_identificador
from app.repositorios import RepositorioClientes, RepositorioLeiloes
from app.repositorios.cobrancas import Cobranca, RepositorioCobrancas, StatusCobranca
from app.repositorios.cobrancas_pix import RECEBIDAS, CobrancaPix, RepositorioCobrancasPix, StatusCobrancaPix

FORMAS_DE_PAGAMENTO = ("pix", "cartão")
PIX_EM_CONFERENCIA = "Há um Pix deste arremate em conferência. Aguarde a resposta da loja."
# Cada código gerado fica na lista do lojista: o limite segura quem fica gerando códigos sem pagar.
MAXIMO_DE_CODIGOS_PIX = 5


class GatewayLocal:
    """Sem credencial do Mercado Pago: confirma na hora, sem cobrar."""
    externo = False
    nome = "gateway local"

    def cobrar(self, valor: Decimal, forma: str) -> None:
        return None


class PixDaLoja:
    """Com a chave Pix da loja: o que o saldo não cobre só fica pago quando o lojista confirma o recebimento."""
    externo = True
    nome = "Pix"


def _arremate_do_comprador(leiloes: RepositorioLeiloes, comprador_id: int, leilao_id: int) -> Leilao:
    leilao = leiloes.por_id(leilao_id)
    arremate = leilao.transacao if leilao else None
    if arremate is None or arremate.comprador.id != comprador_id:
        raise OperacaoRecusada("Este arremate não foi encontrado na sua conta.")
    return leilao


def _aguardando_pagamento(arremate: Transacao, agora: datetime) -> None:
    if arremate.status != StatusTransacao.AGUARDANDO_PAGAMENTO:
        raise OperacaoRecusada("Este arremate não está aguardando pagamento.")
    if agora >= arremate.prazoPagamento:
        raise OperacaoRecusada("O prazo de pagamento deste arremate terminou.")


def _sem_pix_em_conferencia(cobrancas: RepositorioCobrancasPix, leilao_id: int) -> None:
    if cobrancas.em_conferencia(leilao_id) is not None:
        raise OperacaoRecusada(PIX_EM_CONFERENCIA)


def pagar_arremate(leiloes: RepositorioLeiloes, clientes: RepositorioClientes, gateway, comprador_id: int,
                   leilao_id: int, usar_saldo: bool, forma: str | None, agora: datetime,
                   cobrancas_pix: RepositorioCobrancasPix | None = None) -> Leilao:
    """RF11: saldo, gateway local ou os dois. Com gateway externo ou Pix da loja, só quando o saldo cobre tudo."""
    with transacao(leiloes.conexao, imediata=True):
        leilao = _arremate_do_comprador(leiloes, comprador_id, leilao_id)
        if cobrancas_pix is not None:
            _sem_pix_em_conferencia(cobrancas_pix, leilao.id)
        arremate = leilao.transacao
        comprador = arremate.comprador
        com_saldo = min(comprador.carteira.disponivel, arremate.valor) if usar_saldo else ZERO
        no_gateway = arremate.valor - com_saldo
        if no_gateway > 0 and gateway.externo:
            raise OperacaoRecusada(f"O saldo não cobre o arremate. Pague o restante pelo {gateway.nome}.")
        if no_gateway > 0 and forma not in FORMAS_DE_PAGAMENTO:
            raise OperacaoRecusada("Escolha Pix ou cartão para pagar o valor que o saldo não cobre.")
        # Regras antes da cobrança; se o gateway recusar, a transação desfaz tudo.
        comprador.pagarArremate(arremate, com_saldo, no_gateway, forma, agora)
        if no_gateway > 0:
            gateway.cobrar(no_gateway, forma)
        leilao.carta.atualizarStatus(StatusCarta.PAGA)
        leiloes.salvar_transacao(leilao)
        clientes.salvar_carteira(comprador)
    return leilao


def abrir_cobranca(leiloes: RepositorioLeiloes, cobrancas: RepositorioCobrancas, gateway, comprador_id: int,
                   leilao_id: int, usar_saldo: bool, agora: datetime, retorno: str | None = None,
                   notificacao: str | None = None) -> Cobranca:
    """RF11: nada é pago aqui; o saldo só é debitado na confirmação (RN18)."""
    leilao = _arremate_do_comprador(leiloes, comprador_id, leilao_id)
    arremate = leilao.transacao
    _aguardando_pagamento(arremate, agora)
    com_saldo = min(arremate.comprador.carteira.disponivel, arremate.valor) if usar_saldo else ZERO
    no_gateway = arremate.valor - com_saldo
    if no_gateway <= 0:
        raise OperacaoRecusada("O saldo da carteira cobre este arremate inteiro.")

    # Reaproveita a cobrança pendente em vez de abrir outra.
    for pendente in cobrancas.pendentes_do_leilao(leilao.id):
        if (pendente.valor, pendente.comSaldo) == (no_gateway, com_saldo):
            return pendente
    referencia = f"leilao-{leilao.id}-{secrets.token_hex(8)}"
    checkout = gateway.criar_checkout(
        referencia=referencia, titulo=f"{leilao.carta.nome} ({leilao.carta.edicao}): arremate do leilão {leilao.id}",
        valor=no_gateway, expira=arremate.prazoPagamento, retorno=retorno, notificacao=notificacao)
    return cobrancas.adicionar(Cobranca(
        leilaoId=leilao.id, referencia=referencia, valor=no_gateway, comSaldo=com_saldo,
        checkoutId=checkout.id, checkoutUrl=checkout.url, dataCriacao=agora))


def conferir_cobranca(leiloes: RepositorioLeiloes, clientes: RepositorioClientes, cobrancas: RepositorioCobrancas,
                      gateway, cobranca: Cobranca, agora: datetime,
                      pagamento_id: str | None = None) -> Cobranca | None:
    """Devolve a cobrança só quando esta conferência a resolveu."""
    if cobranca.status != StatusCobranca.PENDENTE:
        return None
    pagamentos = gateway.pagamentos(cobranca.referencia)
    if pagamento_id and not any(pagamento.aprovado for pagamento in pagamentos):
        # A busca do gateway demora a enxergar pagamentos recentes.
        pagamentos = [gateway.pagamento(pagamento_id)]
    return _liquidar(leiloes, clientes, cobrancas, gateway, cobranca.referencia, pagamentos, agora)


def confirmar_pagamento(leiloes: RepositorioLeiloes, clientes: RepositorioClientes,
                        cobrancas: RepositorioCobrancas, gateway, pagamento_id: str,
                        agora: datetime) -> Cobranca | None:
    """Webhook. Devolve a cobrança só quando este aviso a resolveu: o gateway repete os avisos."""
    pagamento = gateway.pagamento(pagamento_id)
    if pagamento is None:
        return None
    return _liquidar(leiloes, clientes, cobrancas, gateway, pagamento.referencia, [pagamento], agora)


def _liquidar(leiloes: RepositorioLeiloes, clientes: RepositorioClientes, cobrancas: RepositorioCobrancas,
              gateway, referencia: str, pagamentos: list[PagamentoNoGateway | None],
              agora: datetime) -> Cobranca | None:
    """Devolve a cobrança só quando esta chamada a resolveu, para o log registrar uma vez."""
    with transacao(leiloes.conexao, imediata=True):
        # Relê com o banco travado: a volta do comprador e o webhook chegam quase juntos.
        cobranca = cobrancas.por_referencia(referencia) if referencia else None
        if cobranca is None or cobranca.status != StatusCobranca.PENDENTE:
            return None
        aprovado = next((p for p in pagamentos if p is not None and p.aprovado and p.referencia == referencia
                         and p.valor == cobranca.valor and p.moeda == MOEDA), None)
        if aprovado is None:
            return None
        quitou = _quitar(leiloes, clientes, leiloes.por_id(cobranca.leilaoId), cobranca.comSaldo, cobranca.valor,
                         aprovado.forma, gateway.nome, agora)
        cobranca.status = StatusCobranca.PAGA if quitou else StatusCobranca.CREDITADA
        cobranca.pagamentoId, cobranca.dataResposta = aprovado.id, agora
        cobrancas.salvar(cobranca)
    return cobranca


def _quitar(leiloes: RepositorioLeiloes, clientes: RepositorioClientes, leilao: Leilao, com_saldo: Decimal,
            recebido: Decimal, forma: str, origem: str, agora: datetime, no_prazo: bool = False) -> bool:
    """False quando o arremate não pôde mais ser quitado e o valor recebido foi para a carteira do comprador."""
    arremate = leilao.transacao
    comprador = arremate.comprador
    try:
        comprador.pagarArremate(arremate, com_saldo, recebido, forma, agora, no_prazo)
    except OperacaoRecusada as motivo:
        comprador.carteira.creditar(
            recebido, f"Pagamento pelo {origem} não aplicado ao arremate de {leilao.carta.nome}: "
                      f"{str(motivo).rstrip('.')}", agora)
        quitou = False
    else:
        leilao.carta.atualizarStatus(StatusCarta.PAGA)
        leiloes.salvar_transacao(leilao)
        quitou = True
    clientes.salvar_carteira(comprador)
    return quitou


def _codigo_pix(loja: ConfiguracaoLoja, valor: Decimal, identificador: str) -> str:
    return copia_e_cola(chave=loja.pixChave, recebedor=loja.pixRecebedor, cidade=loja.pixCidade, valor=valor,
                        identificador=identificador)


def codigos_pix_vigentes(cobrancas: RepositorioCobrancasPix, loja: ConfiguracaoLoja,
                         leilao_id: int) -> list[CobrancaPix]:
    """Os códigos ainda sem aviso do comprador que apontam para a chave atual da loja, do mais novo ao mais antigo."""
    if not loja.recebePix:
        return []
    return [cobranca for cobranca in cobrancas.do_leilao(leilao_id, StatusCobrancaPix.PENDENTE)
            if cobranca.copiaECola == _codigo_pix(loja, cobranca.valor, cobranca.identificador)]


def gerar_codigo_pix(leiloes: RepositorioLeiloes, cobrancas: RepositorioCobrancasPix, loja: ConfiguracaoLoja,
                     comprador_id: int, leilao_id: int, usar_saldo: bool,
                     agora: datetime) -> tuple[CobrancaPix, bool]:
    """RF11: nada é pago aqui; o saldo só sai na confirmação (RN18). O segundo valor diz se o código é novo."""
    with transacao(leiloes.conexao, imediata=True):
        leilao = _arremate_do_comprador(leiloes, comprador_id, leilao_id)
        arremate = leilao.transacao
        _aguardando_pagamento(arremate, agora)
        _sem_pix_em_conferencia(cobrancas, leilao.id)
        if not loja.recebePix:
            raise OperacaoRecusada("A loja não está recebendo por Pix agora. Recarregue a página.")
        com_saldo = min(arremate.comprador.carteira.disponivel, arremate.valor) if usar_saldo else ZERO
        por_pix = arremate.valor - com_saldo
        if por_pix <= 0:
            raise OperacaoRecusada("O saldo da carteira cobre este arremate inteiro.")
        vigentes = codigos_pix_vigentes(cobrancas, loja, leilao.id)
        igual = next((c for c in vigentes if (c.valor, c.comSaldo) == (por_pix, com_saldo)), None)
        if igual is not None:
            return igual, False
        if len(vigentes) >= MAXIMO_DE_CODIGOS_PIX:
            raise OperacaoRecusada(
                "Você já gerou muitos códigos Pix para este arremate. Use um deles ou fale com a loja.")
        identificador = novo_identificador(leilao.id)
        try:
            codigo = _codigo_pix(loja, por_pix, identificador)
        except PixInvalido as invalido:
            raise OperacaoRecusada("Não dá para gerar um código Pix com este valor. Use o saldo da carteira ou "
                                   "fale com a loja.") from invalido
        return cobrancas.adicionar(CobrancaPix(
            leilaoId=leilao.id, identificador=identificador, valor=por_pix, comSaldo=com_saldo,
            copiaECola=codigo, dataCriacao=agora)), True


def avisar_pix_pago(leiloes: RepositorioLeiloes, cobrancas: RepositorioCobrancasPix, comprador_id: int,
                    leilao_id: int, cobranca_id: int, agora: datetime) -> tuple[CobrancaPix, bool]:
    """O comprador avisa que pagou: o arremate passa a esperar a loja e não expira. False se já tinha avisado."""
    with transacao(leiloes.conexao, imediata=True):
        leilao = _arremate_do_comprador(leiloes, comprador_id, leilao_id)
        cobranca = cobrancas.por_id(cobranca_id)
        if cobranca is None or cobranca.leilaoId != leilao.id:
            raise OperacaoRecusada("Este código Pix não é deste arremate.")
        if cobranca.status == StatusCobrancaPix.INFORMADA:
            return cobranca, False
        if cobranca.status != StatusCobrancaPix.PENDENTE:
            raise OperacaoRecusada("A loja já respondeu sobre este código Pix.")
        _aguardando_pagamento(leilao.transacao, agora)
        _sem_pix_em_conferencia(cobrancas, leilao.id)
        cobranca.status, cobranca.dataInformada = StatusCobrancaPix.INFORMADA, agora
        cobrancas.salvar(cobranca)
    return cobranca, True


def _cobranca_pix(cobrancas: RepositorioCobrancasPix, cobranca_id: int) -> CobrancaPix:
    cobranca = cobrancas.por_id(cobranca_id)
    if cobranca is None:
        raise OperacaoRecusada("Este código Pix não existe.")
    return cobranca


def confirmar_pix(leiloes: RepositorioLeiloes, clientes: RepositorioClientes, cobrancas: RepositorioCobrancasPix,
                  cobranca_id: int, agora: datetime, no_prazo: bool = False) -> tuple[CobrancaPix, Leilao]:
    """O lojista viu o Pix no extrato: quita o arremate ou, se ele não pode mais ser pago, credita na carteira.

    Vale para o código sem aviso (o comprador pagou e não avisou) e para o recusado (o Pix apareceu depois).
    Depois do prazo, só com `no_prazo`: o lojista atesta que o Pix entrou antes de o prazo terminar.
    """
    with transacao(leiloes.conexao, imediata=True):
        cobranca = _cobranca_pix(cobrancas, cobranca_id)
        if cobranca.status in RECEBIDAS:
            raise OperacaoRecusada("O recebimento deste Pix já foi registrado.")
        leilao = leiloes.por_id(cobranca.leilaoId)
        if leilao.transacao.aguardaDepoisDoPrazo(agora) and not no_prazo:
            raise OperacaoRecusada("O prazo de pagamento deste arremate já terminou. Responda se o Pix entrou "
                                   "dentro ou depois do prazo.")
        quitou = _quitar(leiloes, clientes, leilao, cobranca.comSaldo, cobranca.valor, "pix", "Pix", agora,
                         no_prazo)
        cobranca.status = StatusCobrancaPix.PAGA if quitou else StatusCobrancaPix.CREDITADA
        cobranca.dataResposta = agora
        cobrancas.salvar(cobranca)
    return cobranca, leilao


def recusar_pix(leiloes: RepositorioLeiloes, cobrancas: RepositorioCobrancasPix, cobranca_id: int,
                agora: datetime) -> tuple[CobrancaPix, Leilao]:
    """O lojista não achou o Pix no extrato: o arremate volta a correr contra o prazo."""
    with transacao(leiloes.conexao, imediata=True):
        cobranca = _cobranca_pix(cobrancas, cobranca_id)
        if cobranca.status != StatusCobrancaPix.INFORMADA:
            raise OperacaoRecusada("Só dá para responder que não recebeu um Pix que o comprador avisou.")
        cobranca.status, cobranca.dataResposta = StatusCobrancaPix.RECUSADA, agora
        cobrancas.salvar(cobranca)
    return cobranca, leiloes.por_id(cobranca.leilaoId)


def creditar_pix_atrasado(leiloes: RepositorioLeiloes, clientes: RepositorioClientes,
                          cobrancas: RepositorioCobrancasPix, cobranca_id: int,
                          agora: datetime) -> tuple[CobrancaPix, Leilao]:
    """O Pix entrou depois do prazo: vai para a carteira. Sem outro Pix avisado, o arremate expira (RN06)."""
    with transacao(leiloes.conexao, imediata=True):
        cobranca = _cobranca_pix(cobrancas, cobranca_id)
        if cobranca.status in RECEBIDAS:
            raise OperacaoRecusada("O recebimento deste Pix já foi registrado.")
        leilao = leiloes.por_id(cobranca.leilaoId)
        if not leilao.transacao.aguardaDepoisDoPrazo(agora):
            raise OperacaoRecusada("Esta resposta só vale para o arremate que passou do prazo à espera da "
                                   "conferência de um Pix. Se o Pix entrou, confirme o recebimento.")
        comprador = leilao.transacao.comprador
        comprador.carteira.creditar(
            cobranca.valor, f"Pix recebido depois do prazo do arremate de {leilao.carta.nome}", agora)
        clientes.salvar_carteira(comprador)
        cobranca.status, cobranca.dataResposta = StatusCobrancaPix.CREDITADA, agora
        cobrancas.salvar(cobranca)
    return cobranca, leilao
