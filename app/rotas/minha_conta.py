from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from app.apresentacao import arremate, codigo_pix, data_hora, meu_lance, perfil as itens_do_perfil
from app.db import transacao
from app.dominio.dinheiro import ValorMonetarioInvalido, formatar_reais, ler_reais
from app.dominio.financeiro import ZERO, OperacaoRecusada, StatusTransacao
from app.mercado_pago import GatewayIndisponivel
from app.pagamento import (FORMAS_DE_PAGAMENTO, PIX_EM_CONFERENCIA, PixDaLoja, abrir_cobranca, avisar_pix_pago,
                           codigos_pix_vigentes, conferir_cobranca, gerar_codigo_pix, pagar_arremate)
from app.repositorios.cobrancas import StatusCobranca
from app.repositorios.cobrancas_pix import StatusCobrancaPix
from app.rotas.comum import (agora, avisar_pagamento_confirmado, cliente_atual,
                             cobrancas as repositorio_de_cobrancas, cobrancas_pix as repositorio_de_pix, loja,
                             login_obrigatorio, registrar_operacao, registrar_pagamento_no_gateway, repositorios,
                             url_publica)

bp = Blueprint("minha_conta", __name__, url_prefix="/minha-conta")


@bp.get("")
@login_obrigatorio
def perfil():
    return render_template("minha_conta/perfil.html", aba="perfil", itens=itens_do_perfil(cliente_atual()))


def _carteira(cliente, erro=None, dados=None, status=200):
    carteira = cliente.carteira
    extrato = [
        {"quando": data_hora(m.dataHora), "descricao": m.descricao, "tipo": m.tipo,
         "valor": formatar_reais(m.valor), "credito": m.valor >= 0}
        for m in carteira.gerarExtrato()
    ]
    saques = [
        {"quando": data_hora(s.dataSolicitacao), "valor": formatar_reais(s.valor), "chave": s.chavePix,
         "status": s.status.capitalize()}
        for s in reversed(carteira.saques)
    ]
    return render_template(
        "minha_conta/carteira.html", aba="carteira", saldo=formatar_reais(carteira.saldo),
        disponivel=formatar_reais(carteira.disponivel), bloqueado=formatar_reais(carteira.bloqueado),
        tem_bloqueio=carteira.bloqueado > 0, pode_sacar=carteira.disponivel > 0, extrato=extrato, saques=saques,
        erro=erro, dados=dados or {}), status


@bp.get("/carteira")
@login_obrigatorio
def carteira():
    return _carteira(cliente_atual())


@bp.post("/carteira/saque")
@login_obrigatorio
def solicitar_saque():
    """RF22: saque do saldo para uma chave Pix (RN16, RN19)."""
    clientes, _ = repositorios()
    dados = {"valor": request.form.get("valor", ""), "chave_pix": request.form.get("chave_pix", "")}
    try:
        valor = ler_reais(dados["valor"])
        with transacao(clientes.conexao, imediata=True):
            cliente = clientes.por_id(cliente_atual().id)
            cliente.carteira.solicitarSaque(valor, dados["chave_pix"], agora())
            clientes.salvar_carteira(cliente)
    except (ValorMonetarioInvalido, OperacaoRecusada) as erro:
        return _carteira(cliente_atual(), str(erro).replace("valor do lance", "valor do saque"), dados, 422)
    registrar_operacao("solicitação de saque", valor, f"Pix {dados['chave_pix'].strip()}")
    flash("Saque solicitado. O valor fica bloqueado até a loja fazer a transferência.", "sucesso")
    return redirect(url_for(".carteira"), code=303)


@bp.get("/lances")
@login_obrigatorio
def lances():
    cliente = cliente_atual()
    momento = agora()
    _, repositorio = repositorios()
    itens = [meu_lance(leilao, cliente, momento) for leilao in repositorio.com_lances_do_cliente(cliente.id)]
    abertos = sorted((item for item in itens if item["aberto"]), key=lambda item: item["fim_iso"])
    encerrados = sorted((item for item in itens if not item["aberto"]), key=lambda item: item["fim_iso"],
                        reverse=True)
    return render_template("minha_conta/lances.html", aba="lances", abertos=abertos, encerrados=encerrados)


@bp.get("/arremates")
@login_obrigatorio
def arremates():
    _, repositorio = repositorios()
    momento = agora()
    leiloes = repositorio.arrematados_por(cliente_atual().id)
    em_conferencia = repositorio_de_pix().leiloes_em_conferencia(leilao.id for leilao in leiloes)
    itens = [arremate(leilao, momento, leilao.id in em_conferencia) for leilao in leiloes]
    return render_template("minha_conta/arremates.html", aba="arremates", itens=itens)


def _arremate_a_pagar(leilao_id: int):
    """404 se o arremate não é do cliente logado."""
    _, repositorio = repositorios()
    leilao = repositorio.por_id(leilao_id)
    if leilao is None or leilao.transacao is None or not leilao.transacao.comprador.ehOMesmo(cliente_atual()):
        abort(404)
    return leilao


@bp.route("/arremates/<int:leilao_id>/pagar", methods=["GET", "POST"])
@login_obrigatorio
def pagar(leilao_id: int):
    """RF11: com o saldo da carteira, pelo gateway, por Pix para a chave da loja, ou com o saldo e um deles."""
    clientes, repositorio = repositorios()
    cliente = cliente_atual()
    leilao = _arremate_a_pagar(leilao_id)
    transacao_do_leilao = leilao.transacao
    if transacao_do_leilao.status != StatusTransacao.AGUARDANDO_PAGAMENTO:
        return redirect(url_for(".arremates"))

    gateway = current_app.config["GATEWAY"]
    cobrancas, pix = repositorio_de_cobrancas(), repositorio_de_pix()
    configuracao = loja().configuracao()
    # Com gateway externo, o Pix é o dele.
    pela_chave = configuracao.recebePix and not gateway.externo
    erro, status = None, 200
    usar_saldo = request.form.get("usar_saldo") == "sim"
    forma = request.form.get("forma", FORMAS_DE_PAGAMENTO[0])
    saldo = cliente.carteira.disponivel
    if request.method == "POST":
        com_saldo = min(saldo, transacao_do_leilao.valor) if usar_saldo else ZERO
        try:
            if pix.em_conferencia(leilao_id) is not None:
                raise OperacaoRecusada(PIX_EM_CONFERENCIA)
            if pela_chave and com_saldo < transacao_do_leilao.valor:
                cobranca, novo = gerar_codigo_pix(repositorio, pix, configuracao, cliente.id, leilao_id, usar_saldo,
                                                  agora())
                if novo:
                    registrar_operacao("código Pix gerado", cobranca.valor,
                                       f"leilão {leilao_id}: {leilao.carta.nome} (identificador "
                                       f"{cobranca.identificador})")
                # A página mostra o código mais novo; um mais antigo reaproveitado vai indicado no endereço.
                vigentes = codigos_pix_vigentes(pix, configuracao, leilao_id)
                outro = cobranca.id if vigentes and vigentes[0].id != cobranca.id else None
                return redirect(url_for(".pagar", leilao_id=leilao_id, codigo=outro), code=303)
            if gateway.externo and com_saldo < transacao_do_leilao.valor:
                retorno = url_publica("minha_conta.retorno_do_pagamento", leilao_id=leilao_id)
                cobranca = abrir_cobranca(
                    repositorio, cobrancas, gateway, cliente.id, leilao_id, usar_saldo, agora(), retorno=retorno,
                    notificacao=url_publica("pagamentos.notificacao"))
                registrar_operacao("cobrança aberta no gateway", cobranca.valor,
                                   f"leilão {leilao_id}: {leilao.carta.nome} ({gateway.nome})")
                if retorno:
                    return redirect(cobranca.checkoutUrl, code=303)
                # Sem endereço público, o gateway não tem como devolver o comprador: ele paga em outra aba.
                flash(f"Cobrança aberta. Pague no {gateway.nome} e volte aqui para conferir o pagamento.", "info")
                return redirect(url_for(".pagar", leilao_id=leilao_id), code=303)
            pago = pagar_arremate(repositorio, clientes, PixDaLoja() if pela_chave else gateway, cliente.id,
                                  leilao_id, usar_saldo, forma, agora(), cobrancas_pix=pix)
        except OperacaoRecusada as recusa:
            erro, status = str(recusa), 422
        except GatewayIndisponivel as falha:
            current_app.logger.warning("Cobrança do leilão %s não aberta: %s", leilao_id, falha)
            erro, status = f"Não foi possível falar com o {gateway.nome} agora. Tente de novo em instantes.", 502
        else:
            registrar_operacao("pagamento de arremate", pago.transacao.valor,
                               f"leilão {leilao_id}: {pago.carta.nome}")
            avisar_pagamento_confirmado(pago)
            flash(f"Pagamento confirmado. Retire {pago.carta.nome} na loja com o código "
                  f"{pago.transacao.codigoRetirada}.", "sucesso")
            return redirect(url_for(".arremates"), code=303)

    pendentes = cobrancas.pendentes_do_leilao(leilao_id) if gateway.externo else []
    em_conferencia = pix.em_conferencia(leilao_id)
    # Com um Pix em conferência, a página só fala dele.
    do_leilao = [] if em_conferencia else pix.do_leilao(leilao_id)
    vigentes = codigos_pix_vigentes(pix, configuracao, leilao_id) if pela_chave and not em_conferencia else []
    vigente = next((c for c in vigentes if str(c.id) == request.args.get("codigo")),
                   vigentes[0] if vigentes else None)
    # Os outros códigos continuam na tela: o comprador pode ter pago um deles antes de gerar outro.
    outros = [c for c in do_leilao if c.status == StatusCobrancaPix.PENDENTE and (not vigente or c.id != vigente.id)]
    respondidas = [c for c in do_leilao if c.status in (StatusCobrancaPix.RECUSADA, StatusCobrancaPix.CREDITADA)]
    resposta = max(respondidas, key=lambda c: c.dataResposta, default=None)
    return render_template(
        "minha_conta/pagar.html", aba="arremates", item=arremate(leilao, agora(), em_conferencia is not None),
        pela_chave=pela_chave,
        pix_codigo=codigo_pix(vigente, configuracao.pixRecebedor, com_qr=True) if vigente else None,
        pix_outros=[codigo_pix(c) for c in outros],
        pix_conferencia=codigo_pix(em_conferencia) if em_conferencia else None,
        pix_recusado=codigo_pix(resposta) if resposta and resposta.status == StatusCobrancaPix.RECUSADA else None,
        pix_creditado=(codigo_pix(resposta) if resposta and resposta.status == StatusCobrancaPix.CREDITADA
                       else None), erro=erro, forma=forma,
        formas=FORMAS_DE_PAGAMENTO, usar_saldo=usar_saldo, tem_saldo=saldo > 0, saldo=formatar_reais(saldo),
        saldo_cobre=saldo >= transacao_do_leilao.valor,
        restante=formatar_reais(max(transacao_do_leilao.valor - saldo, 0)),
        gateway=gateway.nome if gateway.externo else None,
        cobranca=({"url": pendentes[0].checkoutUrl, "valor": formatar_reais(pendentes[0].valor),
                   "quando": data_hora(pendentes[0].dataCriacao)} if pendentes else None)), status


@bp.post("/arremates/<int:leilao_id>/pix/<int:cobranca_id>/informar")
@login_obrigatorio
def informar_pix(leilao_id: int, cobranca_id: int):
    """RF11: o comprador avisa que fez o Pix; quem confirma é a loja, olhando o extrato."""
    _, repositorio = repositorios()
    leilao = _arremate_a_pagar(leilao_id)
    pix = repositorio_de_pix()
    cobranca = pix.por_id(cobranca_id)
    if cobranca is None or cobranca.leilaoId != leilao_id:
        abort(404)
    try:
        cobranca, novo = avisar_pix_pago(repositorio, pix, cliente_atual().id, leilao_id, cobranca_id, agora())
    except OperacaoRecusada as recusa:
        flash(str(recusa), "info")
        return redirect(url_for(".pagar", leilao_id=leilao_id), code=303)
    if novo:
        registrar_operacao("aviso de Pix feito", cobranca.valor,
                           f"leilão {leilao_id}: {leilao.carta.nome} (identificador {cobranca.identificador})")
        flash("Aviso enviado. A loja confere o Pix no extrato e libera o código de retirada.", "sucesso")
    return redirect(url_for(".pagar", leilao_id=leilao_id), code=303)


def _conferir_cobrancas(leilao_id: int, referencia: str | None = None, pagamento_id: str | None = None):
    clientes, repositorio = repositorios()
    leilao = _arremate_a_pagar(leilao_id)
    gateway = current_app.config["GATEWAY"]
    if not gateway.externo:
        abort(404)
    cobrancas = repositorio_de_cobrancas()
    try:
        for cobranca in cobrancas.pendentes_do_leilao(leilao_id):
            # O número que veio no endereço só vale para a cobrança daquela referência.
            numero = pagamento_id if cobranca.referencia == referencia else None
            resolvida = conferir_cobranca(repositorio, clientes, cobrancas, gateway, cobranca, agora(), numero)
            if resolvida is not None:
                registrar_pagamento_no_gateway(resolvida, leilao, gateway)
                if resolvida.status == StatusCobranca.PAGA:
                    avisar_pagamento_confirmado(leilao)
    except GatewayIndisponivel as falha:
        current_app.logger.warning("Cobrança do leilão %s não conferida: %s", leilao_id, falha)
        flash(f"Não foi possível consultar o {gateway.nome} agora. Tente conferir de novo em instantes.", "info")
        return redirect(url_for(".pagar", leilao_id=leilao_id), code=303)

    atual = repositorio.por_id(leilao_id)
    if atual.transacao.status == StatusTransacao.PAGO:
        flash(f"Pagamento confirmado. Retire {atual.carta.nome} na loja com o código "
              f"{atual.transacao.codigoRetirada}.", "sucesso")
        return redirect(url_for(".arremates"), code=303)
    if atual.transacao.status != StatusTransacao.AGUARDANDO_PAGAMENTO:
        flash("Este arremate não está mais aguardando pagamento. Se você pagou depois do prazo, o valor foi "
              "creditado na sua carteira.", "info")
        return redirect(url_for(".carteira"), code=303)
    flash(f"O {gateway.nome} ainda não confirmou o pagamento. O Pix costuma ser confirmado em instantes; "
          "confira de novo daqui a pouco.", "info")
    return redirect(url_for(".pagar", leilao_id=leilao_id), code=303)


@bp.get("/arremates/<int:leilao_id>/pagamento")
@login_obrigatorio
def retorno_do_pagamento(leilao_id: int):
    """O que vem no endereço é só uma pista: vale a resposta da API."""
    numero = request.args.get("payment_id") or request.args.get("collection_id") or ""
    return _conferir_cobrancas(leilao_id, request.args.get("external_reference"),
                               numero if numero.isdigit() else None)


@bp.post("/arremates/<int:leilao_id>/pagamento")
@login_obrigatorio
def conferir_pagamento(leilao_id: int):
    return _conferir_cobrancas(leilao_id)
