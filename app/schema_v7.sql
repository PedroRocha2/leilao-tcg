-- Versão 7: Pix pela chave da loja (RF11). Sem chave cadastrada, a loja não recebe por esse caminho.
ALTER TABLE configuracao_loja ADD COLUMN pix_tipo TEXT NOT NULL DEFAULT '';
ALTER TABLE configuracao_loja ADD COLUMN pix_chave TEXT NOT NULL DEFAULT '';
ALTER TABLE configuracao_loja ADD COLUMN pix_recebedor TEXT NOT NULL DEFAULT '';
ALTER TABLE configuracao_loja ADD COLUMN pix_cidade TEXT NOT NULL DEFAULT '';

-- Cada cobrança guarda o código que mostrou: trocar a chave não muda o que já foi gerado.
-- saldo_centavos sai da carteira só quando a loja confirma o recebimento (RN18).
CREATE TABLE cobrancas_pix (
    id             INTEGER PRIMARY KEY,
    leilao_id      INTEGER NOT NULL REFERENCES leiloes (id) ON DELETE CASCADE,
    identificador  TEXT NOT NULL UNIQUE,
    valor_centavos INTEGER NOT NULL CHECK (valor_centavos > 0),
    saldo_centavos INTEGER NOT NULL DEFAULT 0 CHECK (saldo_centavos >= 0),
    copia_e_cola   TEXT NOT NULL,
    -- 'informada': o comprador avisou que pagou e a loja ainda não conferiu.
    -- 'creditada': recebido, mas não quitou o arremate; o valor foi para a carteira.
    status         TEXT NOT NULL CHECK (status IN ('pendente', 'informada', 'paga', 'creditada', 'recusada')),
    data_criacao   TEXT NOT NULL,
    data_informada TEXT,
    data_resposta  TEXT
);

CREATE INDEX idx_cobrancas_pix_leilao ON cobrancas_pix (leilao_id, status);
CREATE INDEX idx_cobrancas_pix_status ON cobrancas_pix (status, data_criacao);
