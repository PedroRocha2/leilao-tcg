import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from app.db import de_texto, marcadores, para_texto
from app.dominio.dinheiro import de_centavos, para_centavos
from app.dominio.financeiro import ZERO


class StatusCobrancaPix(StrEnum):
    PENDENTE = "pendente"
    # O comprador avisou que pagou e a loja ainda não conferiu.
    INFORMADA = "informada"
    PAGA = "paga"
    # Recebido, mas não quitou o arremate: o valor foi para a carteira.
    CREDITADA = "creditada"
    RECUSADA = "recusada"


RECEBIDAS = (StatusCobrancaPix.PAGA, StatusCobrancaPix.CREDITADA)


@dataclass(eq=False)
class CobrancaPix:
    """RF11: Pix para a chave da loja. `comSaldo` sai da carteira só quando a loja confirma (RN18)."""
    leilaoId: int
    identificador: str
    valor: Decimal
    copiaECola: str
    dataCriacao: datetime
    comSaldo: Decimal = ZERO
    status: str = StatusCobrancaPix.PENDENTE
    dataInformada: datetime | None = None
    dataResposta: datetime | None = None
    id: int | None = None


class RepositorioCobrancasPix:
    def __init__(self, conexao: sqlite3.Connection):
        self.conexao = conexao

    def adicionar(self, cobranca: CobrancaPix) -> CobrancaPix:
        cobranca.id = self.conexao.execute(
            "INSERT INTO cobrancas_pix (leilao_id, identificador, valor_centavos, saldo_centavos, copia_e_cola,"
            " status, data_criacao) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cobranca.leilaoId, cobranca.identificador, para_centavos(cobranca.valor),
             para_centavos(cobranca.comSaldo), cobranca.copiaECola, str(cobranca.status),
             para_texto(cobranca.dataCriacao))).lastrowid
        return cobranca

    def salvar(self, cobranca: CobrancaPix) -> None:
        self.conexao.execute(
            "UPDATE cobrancas_pix SET status = ?, data_informada = ?, data_resposta = ? WHERE id = ?",
            (str(cobranca.status), para_texto(cobranca.dataInformada) if cobranca.dataInformada else None,
             para_texto(cobranca.dataResposta) if cobranca.dataResposta else None, cobranca.id))

    def por_id(self, cobranca_id: int) -> CobrancaPix | None:
        return self._uma("SELECT * FROM cobrancas_pix WHERE id = ?", (cobranca_id,))

    def por_identificador(self, identificador: str) -> CobrancaPix | None:
        return self._uma("SELECT * FROM cobrancas_pix WHERE identificador = ?", (identificador,))

    def em_conferencia(self, leilao_id: int) -> CobrancaPix | None:
        return self._uma("SELECT * FROM cobrancas_pix WHERE leilao_id = ? AND status = 'informada' ORDER BY id",
                         (leilao_id,))

    def leiloes_em_conferencia(self, leilao_ids: Iterable[int]) -> set[int]:
        ids = list(leilao_ids)
        if not ids:
            return set()
        return {linha["leilao_id"] for linha in self.conexao.execute(
            f"SELECT DISTINCT leilao_id FROM cobrancas_pix WHERE status = 'informada'"
            f" AND leilao_id IN ({marcadores(len(ids))})", ids)}

    def do_leilao(self, leilao_id: int, status: str | None = None) -> list[CobrancaPix]:
        """Da mais recente para a mais antiga."""
        sql, parametros = "SELECT * FROM cobrancas_pix WHERE leilao_id = ?", [leilao_id]
        if status is not None:
            sql, parametros = sql + " AND status = ?", [leilao_id, str(status)]
        return self._varias(sql + " ORDER BY id DESC", parametros)

    def com_status(self, *status: str, desde: datetime | None = None,
                   limite: int | None = None) -> list[CobrancaPix]:
        """Da mais recente para a mais antiga. `desde`: só as criadas a partir desse instante."""
        sql, parametros = f"SELECT * FROM cobrancas_pix WHERE status IN ({marcadores(len(status))})", list(status)
        if desde is not None:
            sql, parametros = sql + " AND data_criacao >= ?", [*parametros, para_texto(desde)]
        sql += " ORDER BY id DESC"
        if limite is not None:
            sql, parametros = sql + " LIMIT ?", [*parametros, limite]
        return self._varias(sql, parametros)

    def _uma(self, sql: str, parametros) -> CobrancaPix | None:
        linha = self.conexao.execute(sql, parametros).fetchone()
        return self._cobranca(linha) if linha else None

    def _varias(self, sql: str, parametros) -> list[CobrancaPix]:
        return [self._cobranca(linha) for linha in self.conexao.execute(sql, parametros)]

    @staticmethod
    def _cobranca(linha) -> CobrancaPix:
        def momento(coluna):
            return de_texto(linha[coluna]) if linha[coluna] else None

        return CobrancaPix(
            leilaoId=linha["leilao_id"], identificador=linha["identificador"],
            valor=de_centavos(linha["valor_centavos"]), comSaldo=de_centavos(linha["saldo_centavos"]),
            copiaECola=linha["copia_e_cola"], status=StatusCobrancaPix(linha["status"]),
            dataCriacao=de_texto(linha["data_criacao"]), dataInformada=momento("data_informada"),
            dataResposta=momento("data_resposta"), id=linha["id"])
