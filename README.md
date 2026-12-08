# Leilão TCG · v2

Projeto da disciplina Engenharia de Software I (UFSC). É uma fatia funcional do **Sistema de Leilão de
Cartas TCG** descrito na *Especificação de Requisitos* do grupo (Rafael Brunetti Mussi, Pedro Rocha e
Gustavo Panchiniak), construída sobre o **diagrama de classes** do sistema.

**Escopo da v2:** ver leilões ativos, dar lance e criar conta/entrar. **Etapas seguintes:** encerramento
automático do leilão com o arremate (RF09), criação de leilão pelo vendedor com a carta escolhida no
catálogo de cada jogo (RF03) e a área do administrador, com o que ela precisa do lado do cliente:
pagamento do arremate, código de retirada e saque. Classes do diagrama implementadas:

| Pacote do diagrama | Classes |
|---|---|
| Contas e Acesso | `Usuario` (abstrata), `Cliente`, `Administrador` |
| Cartas e Leilões | `Jogo`, `Carta`, `Leilao`, `Lance` |
| Financeiro | `Carteira`, `MovimentacaoCarteira`, `Transacao` (o arremate), `Saque` |
| Loja | `ConfiguracaoLoja`, `LogOperacao` |

Ainda não existem: a central de notificações (RF23) e os avisos de lance superado (RF08) e de prazo vencido
(RF21), a reoferta ao segundo colocado (RF21) e o filtro por tempo restante (RF06). Por e-mail, a loja avisa
o vendedor quando o leilão é aprovado ou recusado (com o motivo), avisa o vendedor e quem arrematou quando o
leilão encerra, e manda o código de retirada quando o pagamento do arremate é confirmado. O pagamento é
cobrado pelo Mercado Pago quando a credencial dele está configurada. Sem ela, e com a chave Pix da loja
cadastrada, o comprador paga por Pix direto para a loja, com QR Code, e o lojista confirma o recebimento.
Sem nenhum dos dois, um gateway local confirma na hora e não cobra de verdade. As classes Deposito, Pagamento, Retirada e Notificacao do diagrama não foram criadas: o depósito,
o pagamento e a retirada ficam registrados no status da carta e na `Transacao`.

## Como rodar

Requisitos: Python 3.12 ou mais recente. Os testes de navegador usam o Google Chrome ou o Microsoft Edge instalados.

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

flask --app run run              # http://127.0.0.1:5000
```

Na primeira execução, o banco SQLite é criado em `instance/leilao.sqlite3` com 3 jogos, 15 cartas em
leilão e os lances de outros clientes, com prazos contados a partir daquele momento. Um banco da versão 4
do esquema é atualizado sozinho para a versão atual, sem perder contas, leilões nem carteiras; um banco mais
antigo que isso é recriado. Para recomeçar, com os prazos contados a partir de agora e sem nenhuma conta criada:

```bash
flask --app run reiniciar-dados
```

Criar leilão consulta as APIs públicas de cartas e por isso precisa de internet.

### Administrador

A conta do lojista é criada junto com o banco: usuário **`admin-jiujitsu`**, senha **`osscachorro`**.
Entre com esses dados na tela **Entrar** para abrir a **Administração**. Para usar outros, defina as
variáveis de ambiente `LEILAO_ADMIN_LOGIN` e `LEILAO_ADMIN_SENHA` antes da primeira execução ou antes
de `reiniciar-dados`. Como a senha padrão está neste repositório, troque-a antes de qualquer uso real.

### Mercado Pago (RF11)

Sem configuração nenhuma, o pagamento do arremate usa o gateway local, que confirma na hora e não cobra
ninguém. Para cobrar pelo Mercado Pago (Checkout Pro, com Pix e cartão):

1. Crie uma aplicação em <https://www.mercadopago.com.br/developers/panel/app> e copie o **Access Token**.
   Para testar sem dinheiro de verdade, use as credenciais de teste da aplicação e pague com uma conta de
   teste de comprador, em uma janela anônima.
2. Defina a variável de ambiente antes de subir a loja:

   ```powershell
   $env:MERCADOPAGO_ACCESS_TOKEN = "APP_USR-..."       # Linux/macOS: export MERCADOPAGO_ACCESS_TOKEN=...
   flask --app run run
   ```

3. Opcional, mas recomendado: informe o endereço **https** pelo qual a internet alcança a loja (em
   desenvolvimento, o de um túnel como `ngrok http 5000`):

   ```powershell
   $env:LEILAO_URL_PUBLICA = "https://sua-loja.exemplo.com"
   ```

   Com ele, o Mercado Pago devolve o comprador para a loja depois do pagamento e avisa a loja em
   `/pagamentos/mercado-pago` (webhook), que é o que confirma um Pix pago com o navegador já fechado. Sem
   ele (o Mercado Pago não aceita `localhost` nem `http`), o comprador paga em outra aba e clica em **Já
   paguei: conferir pagamento**.

A credencial fica só na variável de ambiente: não entra no repositório nem no banco.

### Pix pela chave da loja (RF11)

Sem o Mercado Pago, a loja pode receber por Pix direto na conta dela, sem cadastro em provedor de pagamento:

1. Entre como administrador, abra **Administração › Configurações** e, em **Pix da loja**, escolha o tipo da
   chave (CPF, CNPJ, celular, e-mail ou chave aleatória) e informe a chave, o nome do recebedor (até 25
   letras) e a cidade (até 15). A loja guarda tudo no formato do Pix: sem acentos, e o celular com `+55`.
2. A partir daí, **Pagar** mostra ao comprador o **QR Code** e o **Pix copia e cola**, com o valor exato do
   arremate e um identificador, que é o que aparece no extrato do banco da loja.
3. O comprador paga no aplicativo do banco e clica em **Já paguei: avisar a loja**. O lojista procura o Pix
   no extrato, pelo identificador e pelo valor, e responde em **Administração › Pix**: **Recebi** quita o
   arremate e libera o código de retirada; **Não recebi** devolve o arremate ao prazo normal.

O site não consulta o banco: quem confirma o recebimento é o lojista. Enquanto um Pix avisado espera a
resposta da loja, o arremate não expira. Com `MERCADOPAGO_ACCESS_TOKEN` definido, o pagamento é pelo Mercado
Pago e a chave cadastrada não é usada. Sem chave e sem Mercado Pago, vale o gateway local, que não cobra.

### E-mails da loja

Sem configuração nenhuma, a loja não manda e-mail: tudo aparece só nas páginas (o código de retirada, em
**Minha Conta › Arremates**). Com um servidor SMTP configurado, a loja manda:

| Quando | Para quem | O que leva |
|---|---|---|
| a loja aprova o leilão | vendedor | quando o leilão começa e termina, e o lance inicial |
| a loja recusa o leilão | vendedor | o motivo da recusa |
| o leilão encerra com arremate | quem arrematou | o valor e o prazo de pagamento (o código de retirada só vai depois do pagamento) |
| o leilão encerra com arremate | vendedor | o valor do arremate, a taxa da loja, o repasse e o prazo de pagamento do comprador |
| o leilão encerra sem lances | vendedor | o aviso para retirar a carta |
| o pagamento do arremate é confirmado | comprador | o código de retirada |

Com uma conta do Gmail, que é gratuita:

1. Ative a verificação em duas etapas da conta e crie uma **senha de app** em
   <https://myaccount.google.com/apppasswords>. A senha normal da conta não funciona.
2. Defina as variáveis de ambiente antes de subir a loja:

   ```powershell
   $env:LEILAO_SMTP_SERVIDOR = "smtp.gmail.com"
   $env:LEILAO_SMTP_USUARIO = "sua-loja@gmail.com"
   $env:LEILAO_SMTP_SENHA = "a senha de app"
   flask --app run run
   ```

| Variável | Para que serve |
|---|---|
| `LEILAO_SMTP_SERVIDOR` | endereço do servidor SMTP; é ela que liga o envio |
| `LEILAO_SMTP_PORTA` | porta; o padrão é `587` (STARTTLS), e `465` abre a conexão já cifrada |
| `LEILAO_SMTP_USUARIO`, `LEILAO_SMTP_SENHA` | a conta que envia; a senha só vai por conexão cifrada |
| `LEILAO_EMAIL_REMETENTE` | o remetente que o cliente vê, como `Leilão TCG <sua-loja@gmail.com>`; o padrão é o usuário |

Se o servidor de e-mail falhar, a aprovação, a recusa, o encerramento e o pagamento continuam valendo e a
falha fica no log da aplicação. Com `LEILAO_URL_PUBLICA` definida, cada e-mail leva também o endereço da
página dele na loja (o leilão, Vender ou Arremates). As contas da carga inicial têm endereços que não existem
(`@correio.invalid`) e não recebem nada.

### Testes

```bash
pytest                                  # 812 testes
pytest tests/test_regras_lance.py -v    # só as regras do lance (unitários do domínio)
pytest tests/test_rnf01_responsivo.py   # RNF01 no navegador; gera evidencias/rnf01/
```

| Arquivo | Testes | O que cobre |
|---|---|---|
| [tests/test_regras_lance.py](tests/test_regras_lance.py) | 39 | RN01, RN02, RN03, RN05, RN11, RN12, RN13, RN15 e RN17 no domínio |
| [tests/test_dominio_contas.py](tests/test_dominio_contas.py) | 33 | Usuario abstrata, Cliente, `autenticar()`, hash de senha, CPF e Carteira |
| [tests/test_dinheiro.py](tests/test_dinheiro.py) | 24 | leitura e formatação de valores em reais |
| [tests/test_cadastro.py](tests/test_cadastro.py) | 20 | criar conta: e-mail e CPF únicos, dígitos do CPF, senha ≥ 8, valores iniciais, carteira 1:1 |
| [tests/test_admin.py](tests/test_admin.py) | 82 | área do administrador (RF02, RF04, RF05, RF12, RF15, RF16, RF18, RF19, RF22), acesso por perfil (RN14), pagamento (RF11), código de retirada, repasse, saque e descumprimento |
| [tests/test_criar_leilao.py](tests/test_criar_leilao.py) | 84 | `cadastrarCarta()`, `criarLeilao()`, RN04, RN05, RN12 e RN15; sugestões, filtro pelo nome e pelo código e formulário de Vender, com o valor médio de mercado; aprovação pelo lojista; da criação ao arremate |
| [tests/test_filtros.py](tests/test_filtros.py) | 53 | filtros pelas características das cartas dos quatro jogos: o que cada jogo filtra, os atributos tirados das especificações, o que vai para cada API, a página do jogo (opções com total, combinação de filtros, busca junto), a busca de Criar leilão e a atualização de um banco antigo |
| [tests/test_fotos_do_vendedor.py](tests/test_fotos_do_vendedor.py) | 20 | fotos que o vendedor anexa ao criar o leilão: formato conferido pelo conteúdo, limites de quantidade e tamanho, gravação depois da imagem do catálogo, conferência pelo lojista, galeria do anúncio e remoção |
| [tests/test_mercado_pago.py](tests/test_mercado_pago.py) | 31 | pagamento pelo Mercado Pago com a API simulada (sem rede): cobrança aberta, volta do comprador, aviso (webhook), conferência pelo botão, saldo + gateway (RN18), pagamento repetido, fora do prazo ou no valor errado, gateway fora do ar, e-mail do código de retirada na confirmação |
| [tests/test_pix.py](tests/test_pix.py) | 58 | o código do Pix (sem rede): os cinco tipos de chave, válidos e inválidos, nome e cidade sem acento e no limite, identificador, o exemplo do Banco Central reproduzido com o CRC, valores recusados e o QR Code em SVG |
| [tests/test_pix_da_loja.py](tests/test_pix_da_loja.py) | 117 | Pix pela chave da loja, das rotas ao banco: chave nas Configurações, código gerado e reaproveitado, saldo + Pix (RN18), aviso do comprador, arremate que não expira enquanto a loja confere, confirmação, recusa e recebimento depois do prazo pelo lojista, crédito na carteira quando o arremate não pode mais ser pago, troca de chave, busca pelo identificador, acesso por perfil e pedidos simultâneos |
| [tests/test_notificacoes.py](tests/test_notificacoes.py) | 17 | os e-mails do leilão (sem rede): aprovação e recusa ao vendedor, com o motivo; encerramento a quem arrematou e ao vendedor, com arremate ou sem lances; enviados uma vez só; sem o nome de um no e-mail do outro (RNF06); endereço da loja só quando configurado; contas da carga inicial sem e-mail; servidor fora do ar não impede nada; o código de retirada continua indo no pagamento |
| [tests/test_correio.py](tests/test_correio.py) | 12 | e-mail do código de retirada com o servidor SMTP simulado (sem rede): enviado ao comprador quando o pagamento é confirmado, uma vez só; falha do envio não desfaz o pagamento; conexão cifrada, senha e remetente; assunto sem quebra de linha |
| [tests/test_cancelar_leilao.py](tests/test_cancelar_leilao.py) | 17 | `Leilao.cancelar()` e o cancelamento pelo vendedor em Vender (RF20): sem lances cancela; com lance, encerrado ou de outro vendedor, não. A exclusão do leilão cancelado: apaga carta, fotos e leilão; não vale para leilão recusado, ativo ou de outro vendedor |
| [tests/test_catalogo.py](tests/test_catalogo.py) | 82 | as quatro APIs de cartas com respostas gravadas (sem rede): nome, código, edição, especificações, imagem e preço; sugestões; busca pelo código (Pokémon e One Piece); falhas; endereços permitidos |
| [tests/test_encerramento.py](tests/test_encerramento.py) | 28 | `Leilao.encerrar()`, encerramento automático, arremate (`Transacao`), resultado nas telas, concorrência |
| [tests/test_rotas_leiloes.py](tests/test_rotas_leiloes.py) | 46 | página inicial, busca do topo pelo nome ou código, página de cada jogo, página do leilão, lance por JSON e por formulário, concorrência |
| [tests/test_rotas_contas.py](tests/test_rotas_contas.py) | 11 | cadastro, login, sessão (amarrada à conta), sair, redirecionamento seguro |
| [tests/test_minha_conta.py](tests/test_minha_conta.py) | 8 | Perfil, Carteira e Meus lances (Arremates está em `test_encerramento.py`) |
| [tests/test_interface.py](tests/test_interface.py) | 11 | navegador: página inicial ("Quero comprar", jogos e busca do topo), abas, galeria, lance sem recarregar, lance de outra pessoa, RN02, leilão que encerra na tela, criar leilão pelo catálogo, vendedor cancelando o leilão, lojista aprovando e percorrendo a administração, lojista confirmando a entrega pelo card |
| [tests/test_rnf01_responsivo.py](tests/test_rnf01_responsivo.py) | 16 | navegador: RNF01 em 360, 390 e 768 px, página inicial, busca do topo, menu, abas de Minha Conta, criar leilão e administração no celular |
| [tests/test_pix_no_navegador.py](tests/test_pix_no_navegador.py) | 3 | navegador: o QR Code do Pix em 360 e 1280 px (tamanho dos módulos, fundo branco, sem rolagem horizontal), o botão de copiar o código, o aviso à loja e a página sem JavaScript |

O resultado da última execução está em [evidencias/resultado-testes.txt](evidencias/resultado-testes.txt).

## Como verificar

1. Abra a página inicial (`/`). **Quero comprar** rola até os leilões ativos, que ficam abaixo do destaque,
   com os que terminam primeiro no topo. **Quero vender** leva a Criar leilão ou, para quem não entrou, à
   tela de Entrar. Cada jogo do destaque abre a página dele (`/jogos/pokemon`), só com os leilões ativos
   daquele jogo. Na busca do topo, escolha o jogo e digite o nome ou o código da carta, como `dragon` ou
   `4/102`: o resultado sai em `/leiloes?q=…` ou, com um jogo escolhido, na página do jogo.
2. Abra **Charizard** sem entrar. O lance atual é R$ 2.350,00 e o incremento é R$ 5,00. No lugar do
   campo aparece **Entrar para dar lance**.
3. Clique em **Criar conta** e cadastre-se com um CPF válido, como `529.982.247-25`. Teste também as
   recusas: CPF com dígito errado, e-mail repetido, senha com menos de 8 caracteres e confirmação
   diferente. Depois do cadastro, você volta ao Charizard já logado.
4. O campo já vem com **2.355,00**, o resultado de `calcularLanceMinimo()`. Troque por `2.354,99` e clique
   em **Dar lance**: o motivo aparece logo abaixo do campo e nada é gravado.
5. Volte para `2.355,00` e dê o lance. A página não recarrega: o lance entra no topo da tabela como
   "Você", o mínimo vira R$ 2.360,00 e o resultado é anunciado ao leitor de tela.
6. Recarregue a página (F5). A sessão continua e o lance continua gravado.
7. Em **Minha Conta**, veja o Perfil (CPF mascarado), a Carteira (saldo R$ 0,00, só leitura) e Meus
   lances ("Você lidera").
8. **RN02:** o leilão do Dark Magician termina cerca de 25 minutos depois da carga. Com
   `flask --app run reiniciar-dados`, espere faltarem menos de 3 minutos e dê um lance: o prazo
   ganha 3 minutos e o cronômetro se atualiza na hora.
9. **Encerramento e arremate:** continue na página do Dark Magician depois do lance do passo 8. Quando o
   cronômetro zera, a página se atualiza sozinha: o status vira **Encerrado**, o painel mostra o **Valor do
   arremate** e "Você arrematou esta carta por R$ …", e a tabela marca o **Lance vencedor**. Em
   **Minha Conta › Arremates**, a carta aparece com o valor e a situação "Aguardando pagamento"; em
   **Meus lances**, a situação vira "Você arrematou". O leilão sai da lista de leilões ativos, e quem não
   é o vencedor vê "Licitante N arrematou esta carta por R$ …". Com o servidor de e-mail configurado (seção
   **E-mails da loja**), quem arrematou recebe o valor e o prazo de pagamento, e o vendedor recebe o valor,
   a taxa e o repasse.
10. **Criar leilão (RF03):** no menu, entre em **Vender** e clique em **Criar leilão**. Escolha o jogo
    (Pokémon, Magic: The Gathering, Yu-Gi-Oh! ou One Piece Card Game): as sugestões do jogo (os lançamentos
    recentes) já aparecem. Ao lado fica o painel **Filtros**, o mesmo da página de leilões do jogo, com as
    características das cartas daquele jogo (em One Piece: cor, tipo de carta, custo, poder, atributo e
    raridade; em Pokémon: categoria, tipo, estágio e raridade; em Magic: cor, tipo e raridade; em Yu-Gi-Oh!:
    tipo de carta, atributo, tipo e nível): marque quantas opções quiser e as cartas mudam, com ou sem nome
    digitado. Digite no filtro o nome em inglês, como
    `charizard`, e as cartas mudam enquanto
    você digita. Em Pokémon e One Piece o filtro também acha pelo código impresso na carta, como `90/112` e
    `OP02-025`. Cada carta traz a imagem, o nome, a edição, o código e as especificações que a API do jogo
    devolve. Escolha uma carta: o formulário mostra o **valor médio de mercado** dela, em dólares ou euros,
    como referência. Informe a condição, o lance mínimo inicial e o período, anexe em **Fotos da sua carta**
    até 6 fotos (frente, verso, cantos) e clique em **Criar leilão**. As fotos são opcionais; as de celular
    são reduzidas no navegador antes do envio. Em Yu-Gi-Oh! o formulário também pede a edição, porque a mesma carta sai em várias. Teste as recusas:
    lance `0`, fim antes do início.
11. **Aprovação da loja (RF05, RN12):** a carta aparece em **Vender** como "Aguardando depósito" e ainda não
    está na lista de leilões. Saia da conta e entre como `admin-jiujitsu` / `osscachorro`. Em
    **Administração › Leilões**, o card do leilão mostra as **fotos tiradas pelo vendedor** (clique em uma
    para abri-la inteira) ao lado dos dados da carta. Clique em **Aprovar e registrar depósito**: o leilão
    entra na lista, e a página dele mostra a imagem do catálogo seguida das fotos do vendedor. Para ver
    a recusa, crie outro leilão e recuse com um motivo; o vendedor lê o motivo em **Vender**. Com o servidor
    de e-mail configurado, o vendedor recebe o aviso da aprovação ou da recusa, com o motivo. O administrador
    não dá lances; a conta que criou o leilão também não (RN11). **Cancelamento (RF20):** como vendedor, em
    **Vender**, um leilão que ainda não recebeu lances tem o botão **Cancelar leilão**, que pede uma
    confirmação; a carta fica "Cancelada" e o leilão sai da lista. Depois do primeiro lance, o botão some.
12. **Configurações (RF15, RN17):** em **Administração › Configurações**, mude a taxa para `12,5` e o
    incremento para `10,00`. Um leilão criado depois sai com o incremento novo; os que já existiam continuam
    com R$ 5,00.
13. **Pagamento (RF11):** com uma segunda conta de cliente, dê um lance no leilão aprovado e espere o
    fim do prazo (use um fim próximo ao criar o leilão). Em **Minha Conta › Arremates** aparecem o valor e o
    prazo de pagamento. Clique em **Pagar**, escolha Pix ou cartão e confirme: só então aparece o **código
    de retirada**. Com o Mercado Pago configurado (seção **Mercado Pago**), **Pagar** abre a cobrança e leva
    à página do Mercado Pago; o arremate fica pago quando ele confirma, e o código aparece em seguida. Com
    o servidor de e-mail configurado (seção **E-mails da loja**), o código chega também no
    e-mail da conta que pagou. **Pix da loja:** como administrador, cadastre a chave em **Configurações ›
    Pix da loja** (seção **Pix pela chave da loja**). Agora **Pagar** oferece **Gerar código Pix**: a página
    mostra o QR Code, o Pix copia e cola, o recebedor, o valor e o identificador. Leia o QR Code com o
    aplicativo do banco para conferir o recebedor e o valor. Clique em **Já paguei: avisar a loja**: o
    arremate fica como "Pix em conferência pela loja". Como administrador, a aba **Pix** mostra o aviso;
    **Recebi: quita o arremate** paga o arremate e libera o código de retirada, e **Não recebi** devolve o
    arremate ao prazo. Com saldo na carteira, o comprador pode usar o saldo e pagar só o resto por Pix: o
    saldo só sai quando a loja confirma.
14. **Entrega e repasse (RF12, RF13):** como administrador, a página **Leilões** mostra um card **Entrega
    pendente** para cada carta paga (a aba **Entregas** lista os mesmos cards). Clique no card: a página
    mostra o comprador, o valor, a taxa da loja e o repasse, e pede o código de retirada que o comprador
    apresenta. Com um código errado, nada é registrado (RN07). Com o código certo, **Confirmar entrega e
    repassar ao vendedor** credita o valor líquido na carteira do vendedor e o card some.
15. **Saque (RF22):** como vendedor, em **Minha Conta › Carteira**, solicite um saque com uma chave Pix: o
    valor fica bloqueado. Como administrador, em **Saques**, registre a transferência ou recuse.
16. **Usuários e cartas (RF02, RF04):** em **Usuários**, abra um cliente, edite os dados e bloqueie a conta:
    ela deixa de dar lances e de criar leilões. Em **Cartas**, corrija os dados de uma carta ou remova o
    cadastro de um leilão que ainda aguarda aprovação.
17. **Histórico, financeiro e auditoria (RF16, RF18, RF19):** o **Histórico** lista os leilões finalizados
    com o desfecho; o **Financeiro** soma arremates, pagamentos, taxas retidas, repasses e saques do período;
    a **Auditoria** mostra quem fez cada operação, o valor, o IP e a hora.
18. **Descumprimento (RF21, parcial):** um arremate que passa do prazo sem pagamento fica "Não pago no
    prazo", a carta volta ao vendedor e o comprador ganha um descumprimento, visível em **Usuários**.
19. **RNF01:** no DevTools, use o modo dispositivo em 360 px. Não há rolagem horizontal, o menu recolhe
    no botão **Menu** e campo e botão ficam inteiros. A medição automática está em
    [evidencias/rnf01/](evidencias/rnf01/).

## Rastreabilidade

| Requisito / RN | Classe do diagrama | Arquivo | Como verificar |
|---|---|---|---|
| **RF01** · cadastro e autenticação de clientes | `Usuario` (`senhaHash`, `dataCadastro`, `ativo`, `autenticar()`), `Cliente` (`cpf`, `bloqueado`, `descumprimentos`), `Carteira` | [app/cadastro.py:49](app/cadastro.py#L49), [app/rotas/contas.py:28](app/rotas/contas.py#L28) (criar), [:57](app/rotas/contas.py#L57) (entrar), [:82](app/rotas/contas.py#L82) (sair), [app/dominio/contas.py:31](app/dominio/contas.py#L31) (`autenticar`), [app/repositorios/clientes.py:22](app/repositorios/clientes.py#L22) | [tests/test_cadastro.py](tests/test_cadastro.py), [tests/test_rotas_contas.py](tests/test_rotas_contas.py); roteiro, passos 3 e 6 |
| **RF02** · o administrador consulta e edita usuários, bloqueia e desbloqueia contas e vê os descumprimentos | `Administrador`, `Cliente.bloqueado`, `Cliente.descumprimentos` | [app/rotas/admin.py:212](app/rotas/admin.py#L212) (lista), [:227](app/rotas/admin.py#L227) (dados), [:246](app/rotas/admin.py#L246) (bloqueio), [app/administracao.py:57](app/administracao.py#L57), [:68](app/administracao.py#L68) | `test_rf02_lojista_consulta_e_edita_os_dados_do_cliente`, `test_rf02_lojista_bloqueia_e_desbloqueia_a_conta`; roteiro, passo 16 |
| **RF03** · o vendedor cadastra a carta e cria o leilão dela, com lance mínimo inicial, início e fim previsto | `Cliente.cadastrarCarta()`, `Cliente.criarLeilao()`, `Carta`, `Leilao`, `Jogo` | [app/dominio/contas.py:70](app/dominio/contas.py#L70) (`cadastrarCarta`), [:81](app/dominio/contas.py#L81) (`criarLeilao`), [app/anuncio.py:66](app/anuncio.py#L66), [app/rotas/anuncios.py:49](app/rotas/anuncios.py#L49), [app/catalogo/](app/catalogo/) (as quatro APIs), [buscar.html](app/templates/anuncios/buscar.html), [carta.html](app/templates/anuncios/carta.html); fotos do vendedor em [app/anuncio.py:39](app/anuncio.py#L39) e [app/static/js/app.js:460](app/static/js/app.js#L460) | [tests/test_criar_leilao.py](tests/test_criar_leilao.py): `test_busca_mostra_imagem_nome_codigo_edicao_e_especificacoes`, `test_filtro_de_jogo_busca_no_catalogo_daquele_jogo`, `test_criar_leilao_cadastra_a_carta_e_o_leilao_pendente`, `test_nome_edicao_e_foto_vem_do_catalogo_e_nao_do_formulario`; [tests/test_catalogo.py](tests/test_catalogo.py); `test_vendedor_cria_leilao_pelo_catalogo_e_ve_a_aprovacao_na_tela`; [tests/test_fotos_do_vendedor.py](tests/test_fotos_do_vendedor.py): `test_fotos_do_vendedor_sao_gravadas_depois_da_imagem_do_catalogo`, `test_anuncio_mostra_a_imagem_do_catalogo_e_as_fotos_do_vendedor`; roteiro, passo 10 |
| **RF04** · o administrador edita os dados das cartas e remove cadastros inválidos | `Carta` | [app/rotas/admin.py:257](app/rotas/admin.py#L257) (lista), [:272](app/rotas/admin.py#L272) (edição), [:296](app/rotas/admin.py#L296) (remoção), [app/administracao.py:75](app/administracao.py#L75), [:102](app/administracao.py#L102) | `test_rf04_lojista_corrige_os_dados_da_carta`, `test_rf04_lojista_remove_cadastro_invalido_mas_nao_carta_com_leilao_em_andamento`; roteiro, passo 16 |
| **RF05** · o administrador aprova (registrando o depósito) ou recusa o leilão, com o motivo — **aviso por e-mail, sem a central** | `Leilao.aprovar()`, `Leilao.recusar()`, `Leilao.motivoRecusa` | [app/rotas/admin.py:63](app/rotas/admin.py#L63), [:79](app/rotas/admin.py#L79), [app/administracao.py:31](app/administracao.py#L31), [:45](app/administracao.py#L45), [app/dominio/leiloes.py:194](app/dominio/leiloes.py#L194) | `test_lojista_ve_o_leilao_pendente_e_aprova`, `test_rf05_lojista_recusa_o_leilao_e_o_vendedor_ve_o_motivo`, `test_lojista_entra_aprova_o_leilao_e_percorre_a_administracao`; roteiro, passo 11. O motivo aparece para o vendedor em Vender, e a aprovação e a recusa vão por e-mail a ele ([app/correio.py:103](app/correio.py#L103), [:119](app/correio.py#L119), [app/rotas/comum.py:185](app/rotas/comum.py#L185)): `test_aprovacao_avisa_o_vendedor_de_que_o_leilao_ja_recebe_lances`, `test_recusa_avisa_o_vendedor_com_o_motivo`; falta a central de notificações (RF23) |
| **RF06** · listagem de leilões ativos com filtro por jogo | `Leilao`, `Carta`, `Jogo` | [app/rotas/leiloes.py:37](app/rotas/leiloes.py#L37), [app/repositorios/leiloes.py:42](app/repositorios/leiloes.py#L42), [app/templates/leiloes.html](app/templates/leiloes.html), [jogo.html](app/templates/jogo.html), [_leiloes.html](app/templates/_leiloes.html) | `test_lista_mostra_os_leiloes_ativos…`, `test_lista_nao_mostra_leilao_encerrado…`, `test_pagina_do_jogo_lista_so_os_leiloes_ativos_dele`, `test_busca_do_topo_acha_pelo_nome_ou_pelo_codigo`; filtros pelas características das cartas na página de cada jogo: [app/rotas/leiloes.py:50](app/rotas/leiloes.py#L50), [app/repositorios/leiloes.py:61](app/repositorios/leiloes.py#L61), [app/catalogo/base.py](app/catalogo/base.py) (`Filtro`), [app/schema_v6.sql](app/schema_v6.sql), [tests/test_filtros.py](tests/test_filtros.py): `test_filtros_da_pagina_do_jogo`, `test_painel_mostra_so_as_opcoes_que_algum_leilao_ativo_tem_com_o_total`; roteiro, passo 1 |
| **RF07** · lance de usuário logado em leilão em andamento | `Cliente.darLance()`, `Leilao`, `Lance` | [app/dominio/contas.py:53](app/dominio/contas.py#L53), [app/rotas/leiloes.py:131](app/rotas/leiloes.py#L131), [app/repositorios/leiloes.py:279](app/repositorios/leiloes.py#L279), [app/static/js/app.js:285](app/static/js/app.js#L285) (envio sem recarregar) | `test_lance_valido_e_gravado_e_o_minimo_recalculado`, `test_formulario_sem_javascript_tambem_aplica_as_regras`, `test_visitante_nao_da_lance`, `test_lance_atualiza_a_pagina_sem_recarregar`; roteiro, passos 4 e 5 |
| **RF08** · cronômetro e maior lance atual para todos | `Leilao.getMaiorLance()`, `Leilao.dataFimPrevista` | [app/apresentacao.py:161](app/apresentacao.py#L161), [app/static/js/app.js:330](app/static/js/app.js#L330) (atualização a cada 5 s) | `test_lance_de_outra_pessoa_aparece_e_e_anunciado`, `test_estado_json_traz_o_painel_e_a_tabela` |
| **RF09** · encerrar os lances quando o cronômetro zera e fixar o maior lance como vencedor | `Leilao.encerrar()`, `Leilao.status`, `Leilao.dataFimReal`, `Carta.atualizarStatus()`, `Transacao` | [app/dominio/leiloes.py:236](app/dominio/leiloes.py#L236) (`encerrar`), [app/dominio/financeiro.py:126](app/dominio/financeiro.py#L126) (`Transacao`), [app/andamento.py:16](app/andamento.py#L16) e [app/rotas/__init__.py:46](app/rotas/__init__.py#L46) (encerramento automático), [app/repositorios/leiloes.py:298](app/repositorios/leiloes.py#L298), [app/schema.sql:125](app/schema.sql#L125), [app/apresentacao.py:120](app/apresentacao.py#L120) (resultado), [app/rotas/minha_conta.py:85](app/rotas/minha_conta.py#L85) (Arremates) | [tests/test_encerramento.py](tests/test_encerramento.py): `test_encerrar_gera_o_arremate_para_o_maior_lance`, `test_leilao_e_encerrado_sozinho_quando_o_prazo_termina`, `test_leilao_sem_lances_encerra_sem_arremate…`, `test_quem_deu_o_maior_lance_arremata_e_ve_o_arremate_em_minha_conta`, `test_pedidos_simultaneos_geram_um_unico_arremate_por_leilao`; `test_leilao_encerra_na_tela_e_mostra_o_arremate_a_quem_venceu`; roteiro, passo 9 |
| **RF10** · ao encerrar, gerar o código de retirada e informar ao vencedor o valor e o prazo — **aviso por e-mail, sem a central** | `Transacao.codigoRetirada`, `Transacao.prazoPagamento` | [app/dominio/financeiro.py:20](app/dominio/financeiro.py#L20), [app/dominio/leiloes.py:236](app/dominio/leiloes.py#L236), [app/apresentacao.py:256](app/apresentacao.py#L256) | `test_arremate_sai_com_taxa_valor_liquido_codigo_e_prazo`, `test_rf10_arremate_mostra_ao_vencedor_valor_e_prazo_e_o_codigo_de_retirada_so_depois_de_pagar`. O código é gerado no encerramento, mas o vencedor só o vê em Arremates depois de pagar; antes disso vê o valor e o prazo. O vendedor acompanha em Vender. No encerramento, quem arrematou e o vendedor recebem um e-mail ([app/correio.py:128](app/correio.py#L128), [:139](app/correio.py#L139), [app/rotas/comum.py:195](app/rotas/comum.py#L195)): `test_encerramento_avisa_quem_arrematou_do_valor_e_do_prazo_sem_o_codigo`, `test_encerramento_avisa_o_vendedor_do_arremate_da_taxa_e_do_repasse`, `test_encerramento_sem_lances_avisa_so_o_vendedor`; falta a central de notificações (RF23) |
| **RF11** · o vencedor paga com o saldo da carteira, por Pix ou cartão, ou com os dois | `Cliente.pagarArremate()`, `Transacao.confirmarPagamento()`, `Carteira.debitar()` | [app/pagamento.py:56](app/pagamento.py#L56), [:21](app/pagamento.py#L21) (gateway), [app/dominio/contas.py:95](app/dominio/contas.py#L95), [app/dominio/financeiro.py:148](app/dominio/financeiro.py#L148), [app/rotas/minha_conta.py:105](app/rotas/minha_conta.py#L105); Mercado Pago: [app/mercado_pago.py](app/mercado_pago.py), [app/pagamento.py:82](app/pagamento.py#L82) (`abrir_cobranca`), [:130](app/pagamento.py#L130) (confirmação), [app/rotas/pagamentos.py](app/rotas/pagamentos.py) (webhook), [app/schema_v5.sql](app/schema_v5.sql); Pix pela chave da loja: [app/pix.py:103](app/pix.py#L103) (código), [:117](app/pix.py#L117) (QR Code), [app/pagamento.py:185](app/pagamento.py#L185) (`gerar_codigo_pix`), [:218](app/pagamento.py#L218) (aviso do comprador), [:244](app/pagamento.py#L244) (confirmação do lojista), [app/rotas/minha_conta.py:196](app/rotas/minha_conta.py#L196), [app/rotas/admin.py:124](app/rotas/admin.py#L124), [app/repositorios/cobrancas_pix.py](app/repositorios/cobrancas_pix.py), [app/schema_v7.sql](app/schema_v7.sql) | `test_rf11_comprador_paga_pelo_gateway_e_a_transacao_fica_paga`, `test_rf11_e_rn18_pagamento_usa_o_saldo_da_carteira_e_completa_no_gateway`, `test_rf11_pagamento_integral_com_saldo_dispensa_o_gateway`; [tests/test_mercado_pago.py](tests/test_mercado_pago.py): `test_pagar_abre_a_cobranca_e_leva_o_comprador_ao_mercado_pago`, `test_volta_do_mercado_pago_com_pagamento_aprovado_quita_o_arremate`, `test_aviso_do_mercado_pago_quita_o_arremate_sem_sessao_nem_csrf`; Pix pela chave da loja: [tests/test_pix.py](tests/test_pix.py) (`test_reproduz_exemplo_do_banco_central_sem_valor`), [tests/test_pix_da_loja.py](tests/test_pix_da_loja.py) (`test_pagina_exibe_qr_payload_recebedor_e_formulario_de_aviso`, `test_admin_quita_pix_informado_e_debita_saldo_somente_ao_confirmar`), `test_comprador_gera_o_qr_copia_o_codigo_e_avisa_a_loja`; roteiro, passo 13. Sem a credencial do Mercado Pago e sem a chave Pix da loja, o gateway é local e não cobra de verdade. Com o pagamento confirmado, o código de retirada vai por e-mail ao comprador: [app/correio.py](app/correio.py), [app/rotas/comum.py:165](app/rotas/comum.py#L165), [tests/test_correio.py](tests/test_correio.py) |
| **RF12** · o lojista registra a entrega com o código de retirada e o sistema faz o repasse | `Transacao.registrarEntrega()`, `Carteira.creditar()` | [app/rotas/admin.py:93](app/rotas/admin.py#L93) (entregas pendentes), [:101](app/rotas/admin.py#L101) (confirmação), [app/administracao.py:154](app/administracao.py#L154), [app/dominio/financeiro.py:166](app/dominio/financeiro.py#L166), [_entregas_pendentes.html](app/templates/admin/_entregas_pendentes.html), [entrega.html](app/templates/admin/entrega.html) | `test_rf12_entrega_com_o_codigo_repassa_o_valor_liquido_ao_vendedor`, `test_rn07_entrega_exige_o_codigo_de_retirada_e_o_pagamento`, `test_lojista_abre_o_card_da_entrega_pendente_e_confirma_com_o_codigo`; roteiro, passo 14 |
| **RF13** · taxa da loja e valor líquido do vendedor calculados a cada arremate | `Transacao.taxa`, `Transacao.valorLiquido`, `Leilao.taxaPercentual` | [app/dominio/leiloes.py:236](app/dominio/leiloes.py#L236), [app/dominio/financeiro.py:144](app/dominio/financeiro.py#L144) | `test_arremate_sai_com_taxa_valor_liquido_codigo_e_prazo`, `test_taxa_usa_o_percentual_gravado_no_leilao_e_arredonda_para_centavos` |
| **RF14** · status de cada carta para o vendedor — **parcial** | `Carta.status` | [app/dominio/leiloes.py:33](app/dominio/leiloes.py#L33), [app/apresentacao.py:109](app/apresentacao.py#L109), [app/rotas/anuncios.py:40](app/rotas/anuncios.py#L40), [meus_leiloes.html](app/templates/anuncios/meus_leiloes.html) | Feitos: aguardando depósito, recusada, aprovada, em leilão, arrematada, devolvida ao vendedor, cancelada, paga e entregue. `test_vendedor_acompanha_a_carta_ate_o_arremate`, `test_rf12_entrega_com_o_codigo_repassa_o_valor_liquido_ao_vendedor`, `test_rf20_vendedor_cancela_o_leilao_que_aguarda_aprovacao`. **Falta** reofertada (RF21) |
| **RF15** · o lojista configura taxa, incremento mínimo, prazo de pagamento e prazo de aceite da reoferta | `ConfiguracaoLoja` | [app/rotas/admin.py:339](app/rotas/admin.py#L339), [app/administracao.py:111](app/administracao.py#L111), [app/dominio/loja.py:9](app/dominio/loja.py#L9), [app/schema.sql:45](app/schema.sql#L45) | `test_rf15_e_rn17_configuracao_vale_para_os_leiloes_criados_depois`, `test_rf15_configuracao_invalida_nao_e_gravada`; roteiro, passo 12. O prazo da reoferta fica gravado, mas ainda não é usado. A chave Pix da loja fica na mesma tela ([app/administracao.py:111](app/administracao.py#L111)): `test_admin_salva_os_dados_pix_normalizados`, `test_configuracao_pix_invalida_nao_salva_nenhum_campo` |
| **RF16** · histórico dos leilões finalizados, com vencedor, valor, taxa, datas e desfecho | `Leilao`, `Transacao` | [app/rotas/admin.py:309](app/rotas/admin.py#L309), [app/administracao.py:189](app/administracao.py#L189) | `test_rf16_historico_lista_os_leiloes_finalizados_com_o_desfecho`; roteiro, passo 17. Sem o desfecho "reofertado" |
| **RF17** · carteira e extrato (só consulta) | `Carteira` (`saldo`, `gerarExtrato()`), `MovimentacaoCarteira` | [app/dominio/financeiro.py:66](app/dominio/financeiro.py#L66), [app/rotas/minha_conta.py:47](app/rotas/minha_conta.py#L47) | `test_carteira_mostra_saldo_zero_e_extrato_vazio`, `test_carteira_lista_as_movimentacoes_gravadas`, `test_gerar_extrato…` |
| **RF18** · extrato financeiro por período: arremates, taxas retidas, repasses e saques | `Transacao`, `Saque` | [app/rotas/admin.py:324](app/rotas/admin.py#L324), [app/administracao.py:202](app/administracao.py#L202) | `test_rf18_extrato_financeiro_soma_o_periodo`; roteiro, passo 17 |
| **RF19** · log das operações com usuário, operação, valor, IP e hora, consultado pelo administrador | `LogOperacao` | [app/rotas/comum.py:133](app/rotas/comum.py#L133), [app/repositorios/loja.py:44](app/repositorios/loja.py#L44), [app/rotas/admin.py:370](app/rotas/admin.py#L370), [app/schema.sql:147](app/schema.sql#L147) | `test_rf19_log_registra_usuario_operacao_valor_ip_e_hora`, `test_lance_recusado_nao_entra_no_log`; roteiro, passo 17 |
| **RF20** · o vendedor cancela o leilão que criou | `Leilao.cancelar()`, `Leilao.status`, `Carta.atualizarStatus()` | [app/dominio/leiloes.py:216](app/dominio/leiloes.py#L216), [app/anuncio.py:135](app/anuncio.py#L135), [app/rotas/anuncios.py:139](app/rotas/anuncios.py#L139), [meus_leiloes.html](app/templates/anuncios/meus_leiloes.html) | [tests/test_cancelar_leilao.py](tests/test_cancelar_leilao.py): `test_rf20_leilao_sem_lances_e_cancelado_e_a_carta_fica_cancelada`, `test_rf20_leilao_com_lance_nao_e_cancelado`, `test_rf20_vendedor_cancela_o_leilao_ativo_que_nao_recebeu_lances`, `test_rf20_so_o_vendedor_cancela_o_proprio_leilao`; `test_vendedor_cancela_o_leilao_depois_de_confirmar`; roteiro, passo 11. Regra adotada: só o vendedor cancela, e só enquanto o leilão não tem lances |
| **RF21** · prazo de pagamento vencido — **parcial** | `Transacao.expirar()`, `Cliente.registrarDescumprimento()` | [app/andamento.py:22](app/andamento.py#L22), [app/dominio/financeiro.py:177](app/dominio/financeiro.py#L177), [app/dominio/contas.py:106](app/dominio/contas.py#L106) | Feito: (a) o descumprimento e (c) a devolução da carta ao vendedor. `test_rf21_prazo_de_pagamento_vencido_marca_descumprimento_e_devolve_a_carta`. O arremate com um Pix que o comprador avisou não expira enquanto a loja não responde ([app/repositorios/leiloes.py:149](app/repositorios/leiloes.py#L149)): `test_pix_informado_mantem_arremate_e_carta_apos_prazo`, `test_recusa_apos_prazo_libera_expiracao_na_proxima_requisicao`. **Falta** (b), a reoferta ao segundo colocado, e as notificações |
| **RF22** · o cliente solicita o saque com a chave Pix; o lojista registra a transferência ou recusa | `Carteira.solicitarSaque()`, `Saque` | [app/rotas/minha_conta.py:53](app/rotas/minha_conta.py#L53), [app/rotas/admin.py:184](app/rotas/admin.py#L184), [:195](app/rotas/admin.py#L195), [app/administracao.py:173](app/administracao.py#L173), [app/dominio/financeiro.py:86](app/dominio/financeiro.py#L86) | `test_rf22_cliente_pede_saque_e_o_lojista_paga_ou_recusa`; roteiro, passo 15 |
| **RN01** · mínimo = lance inicial ou maior lance + incremento | `Leilao.calcularLanceMinimo()`, `Leilao.validarLance(valor)` | [app/dominio/leiloes.py:127](app/dominio/leiloes.py#L127), [:133](app/dominio/leiloes.py#L133) | [test_regras_lance.py:46–93](tests/test_regras_lance.py#L46): mínimo aceito, abaixo recusado, primeiro lance, mensagem; `test_primeiro_lance_usa_o_lance_inicial` |
| **RN02** · lance com menos de 3 min prorroga o fim em 3 min | `Leilao.dataFimPrevista` (`receberLance`, auxiliar) | [app/dominio/leiloes.py:175](app/dominio/leiloes.py#L175) | [test_regras_lance.py:174–198](tests/test_regras_lance.py#L174); `test_rn02_lance_nos_ultimos_3_minutos_prorroga_o_fim`; `test_rn02_prorrogacao_atualiza_o_cronometro` |
| **RN03** · lance irrevogável | `Lance` (imutável) | [app/dominio/leiloes.py:91](app/dominio/leiloes.py#L91), gatilhos em [app/schema.sql:114](app/schema.sql#L114) | `test_lance_registrado_nao_pode_ser_alterado`, `test_cliente_nao_reduz_o_proprio_lance`, `test_rn03_banco_recusa_alterar_ou_apagar_lance` |
| **RN04** · carta válida para leilão tem nome, jogo, edição, condição, lance mínimo inicial e fotos | `Cliente.cadastrarCarta()`, `Leilao.lanceInicial` | [app/dominio/contas.py:70](app/dominio/contas.py#L70), [app/anuncio.py:66](app/anuncio.py#L66) | `test_rn04_carta_sem_um_dado_obrigatorio_e_recusada`, `test_rn04_lance_minimo_inicial_tem_de_ser_maior_que_zero`, `test_dado_invalido_e_apontado_no_campo_e_nada_e_criado`, `test_pokemon_sem_imagem_no_catalogo_fica_fora_da_busca`, `test_foto_invalida_e_apontada_no_campo_e_nada_e_criado` |
| **RN05** · leilão com início e fim previsto | `Leilao.dataInicio`, `Leilao.dataFimPrevista` | [app/dominio/leiloes.py:113](app/dominio/leiloes.py#L113), [app/schema.sql:98](app/schema.sql#L98) | `test_rn05_fim_previsto_precisa_ser_depois_do_inicio`, `test_rn05_fim_previsto_tem_de_ser_depois_do_inicio_e_estar_no_futuro`, `test_rn05_datas_do_leilao_sao_conferidas` |
| **RN06** · prazo para pagar; vencido, descumprimento e reoferta — **parcial** | `Transacao.prazoPagamento`, `Transacao.expirar()` | [app/andamento.py:22](app/andamento.py#L22), [app/dominio/financeiro.py:177](app/dominio/financeiro.py#L177) | `test_rn06_arremate_nao_pago_no_prazo_expira_e_marca_descumprimento`. Sem a reoferta: a carta volta direto ao vendedor. Com um Pix avisado, o prazo espera a resposta da loja, e depois dele o lojista diz se o Pix entrou dentro ou depois do prazo ([app/dominio/financeiro.py:162](app/dominio/financeiro.py#L162)): `test_recebimento_atrasado_credita_carteira_e_deixa_arremate_expirar` |
| **RN07** · a carta só é entregue com o código de retirada e a transação paga | `Transacao.registrarEntrega()` | [app/dominio/financeiro.py:166](app/dominio/financeiro.py#L166) | `test_rn07_entrega_exige_o_codigo_de_retirada_e_o_pagamento`, `test_rf12_entrega_com_o_codigo_repassa_o_valor_liquido_ao_vendedor` |
| **RN08** · o repasse acontece quando o lojista registra a entrega, e só aí | `Carteira.creditar()` | [app/administracao.py:154](app/administracao.py#L154) | `test_rf12_entrega_com_o_codigo_repassa_o_valor_liquido_ao_vendedor` (saldo zero antes da entrega, R$ 180,00 depois, e nada de novo ao repetir) |
| **RN09** · a taxa da loja incide sobre o valor final e sai do repasse | `Transacao.valorLiquido` | [app/dominio/financeiro.py:144](app/dominio/financeiro.py#L144) | `test_arremate_sai_com_taxa_valor_liquido_codigo_e_prazo` |
| **RN11** · sem lance no próprio leilão | `Cliente.darLance()` (vendedor da `Carta`) | [app/dominio/contas.py:53](app/dominio/contas.py#L53) | `test_vendedor_nao_da_lance_no_proprio_leilao` (domínio e HTTP), `test_rn11_vendedor_nao_da_lance_no_leilao_que_criou` |
| **RN12** · o leilão só entra em andamento com a carta depositada na loja e aprovada | `Leilao.status` (pendente → aprovado → ativo), `Leilao.iniciar()`, `Leilao.validarLance(valor)` | [app/dominio/leiloes.py:184](app/dominio/leiloes.py#L184) (`aprovar`), [:226](app/dominio/leiloes.py#L226) (`iniciar`), [:139](app/dominio/leiloes.py#L139) (só o ativo recebe lance), [app/andamento.py:10](app/andamento.py#L10), [app/administracao.py:31](app/administracao.py#L31) e [app/rotas/admin.py:63](app/rotas/admin.py#L63) (aprovação pelo lojista) | `test_rn12_leilao_so_entra_em_andamento_depois_de_aprovado`, `test_rn12_leilao_pendente_so_e_visto_pelo_vendedor`, `test_lojista_ve_o_leilao_pendente_e_aprova`, `test_leilao_aprovado_antes_do_inicio_fica_agendado_e_comeca_sozinho`; [test_regras_lance.py:103–133](tests/test_regras_lance.py#L103); `test_leilao_fora_do_prazo_nao_recebe_lance`, `test_leilao_que_nao_esta_ativo_nao_recebe_lance`; roteiro, passo 11 |
| **RN13** · empate: vale o lance registrado primeiro (ms) | `Leilao.getMaiorLance()` | [app/dominio/leiloes.py:119](app/dominio/leiloes.py#L119), transação `BEGIN IMMEDIATE` em [app/rotas/leiloes.py:145](app/rotas/leiloes.py#L145) | `test_empate_de_valor_vale_o_lance_registrado_primeiro`, `test_rn13_dois_lances_simultaneos_de_mesmo_valor_so_um_e_aceito`, `test_empate_de_valor_arremata_quem_deu_o_lance_primeiro` |
| **RN14** · só o administrador acessa as funções administrativas | `Administrador` | [app/rotas/comum.py:216](app/rotas/comum.py#L216), [app/dominio/contas.py:39](app/dominio/contas.py#L39) | `test_rn14_visitante_e_mandado_para_o_login`, `test_rn14_cliente_nao_acessa_as_telas_do_administrador`, `test_rnf07_cliente_nao_executa_acoes_do_administrador`, `test_administrador_nao_compra_nem_vende` |
| **RN15** · conta bloqueada não dá lance nem cria leilão | `Cliente.podeDarLance()`, `Cliente.criarLeilao()` | [app/dominio/contas.py:50](app/dominio/contas.py#L50), [:67](app/dominio/contas.py#L67), [app/rotas/anuncios.py:54](app/rotas/anuncios.py#L54) | [test_regras_lance.py:141–157](tests/test_regras_lance.py#L141); `test_cliente_bloqueado_nao_da_lance`; `test_rn15_conta_bloqueada_nao_cria_leilao`, `test_rn15_conta_bloqueada_nao_ve_a_busca_nem_cria_leilao`. O bloqueio não impede a conta de cancelar o próprio leilão (RF20) |
| **RN16** · saque só até o saldo disponível | `Carteira.solicitarSaque()`, `Carteira.disponivel` | [app/dominio/financeiro.py:86](app/dominio/financeiro.py#L86) | `test_rn16_e_rn19_saque_bloqueia_o_valor_ate_a_resposta_da_loja`, `test_rf22_cliente_pede_saque_e_o_lojista_paga_ou_recusa` |
| **RN17** · incremento e taxa da loja valem para os leilões criados depois da mudança | `Leilao.incrementoMinimo`, `Leilao.taxaPercentual`, `ConfiguracaoLoja` | [app/anuncio.py:125](app/anuncio.py#L125), [app/dominio/leiloes.py:18](app/dominio/leiloes.py#L18) (valores iniciais) | `test_rf15_e_rn17_configuracao_vale_para_os_leiloes_criados_depois`, `test_usa_o_incremento_gravado_no_leilao`, `test_criar_leilao_nasce_pendente_com_o_incremento_da_loja` |
| **RN18** · o saldo paga arremates, no todo ou em parte, e só é debitado na confirmação | `Cliente.pagarArremate()`, `Carteira.debitar()` | [app/dominio/contas.py:95](app/dominio/contas.py#L95), [app/pagamento.py:56](app/pagamento.py#L56) | `test_rn18_saldo_da_carteira_e_debitado_so_quando_o_pagamento_e_confirmado`, `test_rf11_e_rn18_pagamento_usa_o_saldo_da_carteira_e_completa_no_gateway`, `test_rn18_saldo_completa_o_pagamento_e_so_e_debitado_na_confirmacao`, `test_saldo_parcial_reduz_o_pix_sem_debitar_a_carteira` |
| **RN19** · o valor do saque fica bloqueado e volta ao saldo se o saque for recusado | `Carteira.bloqueado`, `Carteira.recusarSaque()` | [app/dominio/financeiro.py:106](app/dominio/financeiro.py#L106), [app/schema.sql:32](app/schema.sql#L32) | `test_rn16_e_rn19_saque_bloqueia_o_valor_ate_a_resposta_da_loja`, `test_rf22_cliente_pede_saque_e_o_lojista_paga_ou_recusa` |
| **RNF01** · leilão e área de lance responsivos | — | [app/static/css/app.css](app/static/css/app.css) (breakpoints em 1080, 1000, 900 e 767 px), [app/static/js/app.js:15](app/static/js/app.js#L15) (menu) | [tests/test_rnf01_responsivo.py](tests/test_rnf01_responsivo.py) → [evidencias/rnf01/](evidencias/rnf01/); a página do Pix em [tests/test_pix_no_navegador.py](tests/test_pix_no_navegador.py) |
| **RNF03** · dados persistentes em banco | todas as classes do escopo | [app/schema.sql](app/schema.sql), [app/repositorios/](app/repositorios/) | os testes de rotas gravam e releem pelo SQLite |
| **RNF04** · senha com hash, nunca em texto puro | `Usuario.senhaHash` | [app/dominio/senhas.py:15](app/dominio/senhas.py#L15) | `test_grava_so_o_hash_da_senha`, `test_hash_nao_contem_a_senha_e_tem_salt` |
| **RNF05** · implementado em Python | — | Flask + Jinja + SQLite | — |
| **RNF06** · LGPD (minimização de dados) | `Lance` → licitante anônimo; `Cliente.cpf` mascarado | [app/apresentacao.py:113](app/apresentacao.py#L113), [app/dominio/cpf.py](app/dominio/cpf.py) | `test_licitantes_aparecem_anonimizados`, `test_perfil_mostra_dados…_com_cpf_mascarado` |
| **RNF07** · autorização verificada no servidor | — | regras no domínio, chamadas em cada POST; CSRF em [app/rotas/__init__.py:37](app/rotas/__init__.py#L37); perfil de administrador em [app/rotas/comum.py:216](app/rotas/comum.py#L216); login exigido em [app/rotas/comum.py:203](app/rotas/comum.py#L203) | `test_lance_sem_token_csrf_e_recusado`, `test_exige_login`, `test_sair_exige_post_com_token`, `test_rnf07_cliente_nao_executa_acoes_do_administrador` |

## Classes do diagrama no código

Classes, atributos e métodos usam os nomes do diagrama (camelCase) para a rastreabilidade ficar direta.
Rotas, repositórios e templates seguem o padrão do Python (snake_case).

| Classe | Arquivo | Implementado | Fora da v2 (depende de classes fora do escopo) |
|---|---|---|---|
| `Usuario` (abstrata) | [app/dominio/contas.py:17](app/dominio/contas.py#L17) | todos os atributos; `autenticar()`. Não pode ser instanciada | `alterarSenha`, `atualizarPerfil`, `desativar` (sem telas no escopo) |
| `Administrador` | [app/dominio/contas.py:39](app/dominio/contas.py#L39) | herda de `Usuario`; entra com nome de usuário; as operações dele estão em [app/administracao.py](app/administracao.py) | métodos próprios do diagrama (não conferidos) |
| `Cliente` | [app/dominio/contas.py:44](app/dominio/contas.py#L44) | `cpf`, `bloqueado`, `descumprimentos`; `podeDarLance()`, `darLance()`, `cadastrarCarta()`, `criarLeilao()`, `pagarArremate()`, `registrarDescumprimento()`; Carteira composta (1:1) | — |
| `Jogo` | [app/dominio/leiloes.py:64](app/dominio/leiloes.py#L64) | `id`, `nome`; 1 Jogo → 0..* Carta | — |
| `Carta` | [app/dominio/leiloes.py:70](app/dominio/leiloes.py#L70) | todos os atributos, `fotos` como lista; `adicionarFoto()`, `atualizarStatus()`; Cliente 1 → 0..* Carta. A mais que o diagrama: `atributos`, os pares (filtro, valor) pelos quais os leilões do jogo são filtrados | `estaDisponivel` |
| `Leilao` | [app/dominio/leiloes.py:99](app/dominio/leiloes.py#L99) | todos os atributos; `calcularLanceMinimo()`, `validarLance()`, `getMaiorLance()`, `iniciar()`, `encerrar()`, `cancelar()`; Carta 1 → 0..* Leilao; composição com Lance; Leilao 1 → 0..1 Transacao | `reofertarSegundoColocado` |
| `Lance` | [app/dominio/leiloes.py:91](app/dominio/leiloes.py#L91) | `id`, `valor`, `dataHora`; Cliente 1 → 0..* Lance | — |
| `Carteira` | [app/dominio/financeiro.py:54](app/dominio/financeiro.py#L54) | `id`, `saldo`, `bloqueado`; `gerarExtrato()`, `creditar()`, `debitar()`, `possuiSaldo()`, `solicitarSaque()`; composição com MovimentacaoCarteira e Saque | — |
| `MovimentacaoCarteira` | [app/dominio/financeiro.py:29](app/dominio/financeiro.py#L29) | todos os atributos | — |
| `Transacao` | [app/dominio/financeiro.py:126](app/dominio/financeiro.py#L126) | `valor`, `taxa`, `valorLiquido`, `codigoRetirada`, `prazoPagamento`, `dataPagamento`, `dataEntrega`, `status`; `confirmarPagamento()`, `registrarEntrega()`, `expirar()`; comprador e vendedor (`Cliente`) | reoferta; atributos escolhidos sem o diagrama |
| `Saque` | [app/dominio/financeiro.py:44](app/dominio/financeiro.py#L44) | `valor`, `chavePix`, `dataSolicitacao`, `status`, `dataResposta` | — |
| `ConfiguracaoLoja` | [app/dominio/loja.py:9](app/dominio/loja.py#L9) | `taxaPercentual`, `incrementoMinimo`, `prazoPagamentoHoras`, `prazoReofertaHoras`. A mais que o diagrama: `pixTipo`, `pixChave`, `pixRecebedor` e `pixCidade`, a chave Pix em que a loja recebe | — |
| `LogOperacao` | [app/dominio/loja.py:39](app/dominio/loja.py#L39) | `usuarioId`, `operacao`, `valor`, `ip`, `dataHora`, `detalhe` | — |

**Tipos:** BigDecimal é `decimal.Decimal` com duas casas (no banco, centavos inteiros); DateTime é
`datetime` em UTC com milissegundos; Date é `date`.

**Métodos auxiliares, fora do diagrama:**
- `Leilao.estaAberto` (status ativo e dentro do prazo);
- `Leilao.motivoDeRecusa` e `Leilao.explicarRecusa` (qual regra o valor viola e a mensagem para a tela);
- `Leilao.receberLance` (o "recebe" da composição, que aplica a RN02);
- `Leilao.podeSerCancelado` e `Leilao.impedimentoParaCancelar` (se o leilão ainda pode ser cancelado e, se
  não pode, a mensagem para a tela);
- `Usuario.ehOMesmo` (a mesma pessoa, ainda que carregada em objetos diferentes);
- `Leilao.aprovar` e `Leilao.recusar` (a decisão da loja, RF05), `Cliente.podeCriarLeilao` (RN15) e
  `Carteira.pagarSaque`/`recusarSaque` (a resposta do lojista ao saque, RF22);
- `Transacao.aguardaDepoisDoPrazo` (o arremate que passou do prazo à espera da conferência de um Pix) e
  `ConfiguracaoLoja.recebePix` (a loja tem chave Pix cadastrada).

**O que divergia da v1 e foi corrigido:** o jogo era um texto solto na carta e passou a ser a classe
`Jogo`. A carta tinha uma imagem só e agora tem `fotos`. Cada carta só podia ter um leilão (1:1) e agora
pode ter vários (Carta 1 → 0..* Leilao). O lance mínimo inicial, o incremento e as datas passaram a
se chamar `lanceInicial`, `incrementoMinimo`, `dataInicio` e `dataFimPrevista`. Usuario e Cliente deixaram de ser um campo `perfil` e viraram herança, com a Carteira composta.

## Da v1 para a v2

| Tema | v1 | v2 |
|---|---|---|
| Escopo | RF07 + RN01 + RNF01 | ver leilões ativos, dar lance, criar conta/entrar e Minha Conta |
| Domínio | funções soltas (`validar_lance`) | classes do diagrama: Usuario, Cliente, Jogo, Carta, Leilao, Lance, Carteira, MovimentacaoCarteira |
| Regras do lance | RN01 (estrita) e RN11 | RN01, RN02, RN03, RN05, RN11, RN12, RN13, RN15 e RN17 |
| RN01 | "superior a": o lance igual a atual + incremento era recusado | `calcularLanceMinimo()` = maior lance + incremento, e esse valor é aceito (o campo já vem preenchido com ele) |
| Login | um seletor de usuário simulava o login | cadastro e login reais, com senha em hash, sessão e Sair |
| Navegação | menu lateral com 12 itens desabilitados de telas futuras | topo fixo com o título, a busca (jogo e nome ou código da carta), Meus lances e Entrar/Criar conta ou Minha Conta; o menu recolhe no celular |
| Lista | leilões em andamento e agendados | só ativos, na página inicial, na busca e na página de cada jogo |
| Página do leilão | título, foto, ficha e painel | trilha, galeria com miniaturas e foto ampliada, painel de lance, abas Lances/Detalhes/Descrição e "Outros leilões de {Jogo}" |
| Participantes | "Ana S." | "Licitante 1, 2, 3…"; o próprio cliente vê "Você" |
| Visual | tema claro Wise (verde-limão) | tema escuro em azul e dourado, com a paleta complementar do Adobe Color, degradês e sombras ([DESIGN.md](DESIGN.md), v4) |
| Persistência | SQL dentro do serviço | repositórios ([app/repositorios/](app/repositorios/)); esquema versionado (`PRAGMA user_version`) |
| Testes | 65 | 176 |

## Decisões

- **Hash de senha no servidor.** O enunciado pedia Web Crypto e repositório em localStorage *caso não
  houvesse backend*. Como há (Flask), o hash é gerado no servidor com PBKDF2-HMAC-SHA256 (o mesmo
  algoritmo do Web Crypto), `hashlib` da biblioteca padrão, salt aleatório de 16 bytes e 600 mil
  iterações; só `senhaHash` é gravado. **Em produção, o recomendado é bcrypt ou argon2 no servidor.** Gerar
  o hash no navegador faria do próprio hash a senha: quem lesse o banco entraria com ele.
- **Sessão:** cookie assinado do Flask (`HttpOnly`, `SameSite=Lax`), renovado a cada login. Sobrevive ao
  recarregamento. Em produção, o cookie também precisa de `Secure` e o site precisa de HTTPS (RNF07).
- **Login sem dica:** e-mail inexistente e senha errada recebem a mesma mensagem e levam o mesmo tempo.
- **Carga inicial:** jogos, cartas, leilões e lances de outros clientes. Esses clientes não têm senha
  utilizável (ninguém entra com eles) e nas telas aparecem só como "Licitante N". Os lances da carga passam
  por `Cliente.darLance()`, então já respeitam as regras.
- **Encerramento automático:** não há um processo agendado. Antes de atender qualquer pedido, o servidor
  encerra os leilões ativos cujo prazo terminou ([app/rotas/__init__.py:45](app/rotas/__init__.py#L45)),
  então nenhuma tela mostra como ativo um leilão vencido. `dataFimReal` e a data do arremate recebem o
  instante em que o prazo terminou, não o do processamento. O encerramento roda numa transação
  `BEGIN IMMEDIATE` que relê os leilões com o banco travado: um lance que prorrogou o prazo (RN02) adia o
  encerramento, e dois pedidos simultâneos geram um único arremate (há ainda `UNIQUE` em `transacoes.leilao_id`).
- **Arremate:** vence o maior lance; no empate, o registrado primeiro (RN13). O leilão sem lances é
  encerrado sem arremate e a carta fica "devolvida ao vendedor". O arremate já sai com a taxa da loja, o
  valor líquido do vendedor, o código de retirada e o prazo de pagamento.
- **Catálogo de cartas:** quem cria o leilão não digita os dados da carta: escolhe a carta no catálogo do
  jogo. As fontes são o TCGdex (Pokémon), o Scryfall (Magic), o YGOPRODeck (Yu-Gi-Oh!) e a OPTCG API
  (One Piece). A pokemontcg.io, de onde vieram as fotos da carga inicial, respondia com erro a buscas com
  mais de uma palavra ("dark charizard"), por isso a busca de Pokémon usa o TCGdex. O formulário envia só o
  jogo e o identificador da carta; o servidor busca de novo no catálogo o nome, a edição e a imagem, então
  ninguém cadastra uma carta com dados alterados no navegador. O servidor só fala com os endereços dessas
  APIs ([app/catalogo/http.py](app/catalogo/http.py)).
- **Sugestões e filtro:** ao escolher o jogo, a tela já mostra os lançamentos recentes dele, que ficam
  guardados por seis horas para não consultar a API a cada visita. O filtro consulta o catálogo inteiro do
  jogo, não só as sugestões. Em Pokémon o código é o número da carta e o total da coleção (`90/112`); em
  One Piece, o código da carta ou o começo dele (`OP02`, `OP02-025`). Magic e Yu-Gi-Oh! filtram só pelo nome.
- **Valor médio de mercado:** vem da mesma API da carta e aparece no formulário na moeda de origem, sem
  conversão para reais: o preço de mercado do TCGplayer, em dólares, e, quando ele falta, o do Cardmarket,
  em euros. É só uma referência: não entra no leilão, e o formulário abre mesmo sem ele.
- **Página inicial, busca e página de jogo:** a página inicial, a busca (`/leiloes`) e a página de cada
  jogo (`/jogos/<slug>`) usam a mesma lista ([_leiloes.html](app/templates/_leiloes.html)). A busca do topo
  procura no nome da carta e no código, que é o trecho entre parênteses da edição; o nome da coleção fica
  de fora, para "dragon" não trazer as cartas da "Legend of Blue Eyes White Dragon". Os jogos são os do
  catálogo, por isso One Piece aparece mesmo sem leilão.
- **Filtros das cartas:** cada jogo declara, no módulo dele em [app/catalogo/](app/catalogo/), as
  características pelas quais as cartas são filtradas (`Filtro`: chave, rótulo, opções e de qual
  especificação o valor sai). A mesma definição serve às duas telas. Na **página de cada jogo**, o painel
  mostra só as opções que algum leilão ativo tem, com o total de leilões; dentro de um filtro vale qualquer
  opção marcada e, entre filtros, a carta precisa atender a todos. Para isso cada carta leiloada guarda os
  pares (filtro, valor) na tabela `carta_atributos`, tirados das especificações do catálogo quando o leilão
  é criado. Na **busca de Criar leilão** o painel é o mesmo ([_filtros.html](app/templates/_filtros.html)),
  com todas as opções do jogo e sem os totais; as opções marcadas vão para a API do jogo e valem com ou sem
  nome digitado. As APIs não são uniformes: o GraphQL do TCGdex não filtra pelo tipo do Pokémon (a lista
  filtrada vem da API REST dele, que aceita várias opções separadas por "|", e os dados das cartas vêm do
  GraphQL); o Scryfall recebe as opções como "(c:r or c:u)"; o YGOPRODeck aceita listas separadas por
  vírgula, menos no nível, que vira um pedido por nível; e a OPTCG API aceita um valor por filtro e ignora
  alguns quando vêm combinados, então o primeiro filtro com várias opções vira um pedido por opção. Por
  isso a loja confere, carta a carta, o que cada API devolve antes de mostrar. Sem JavaScript, as duas telas filtram pelo botão do formulário; com ele, a lista muda a cada
  escolha, sem recarregar. Os valores aparecem como vêm nas cartas em inglês (Fire, Spellcaster, Slash); as
  cores do Magic e a categoria do Pokémon, que a loja já traduzia, ficam em português.
- **Cartas de antes dos filtros:** ao atualizar um banco que já existia, as cartas da carga inicial recebem
  os atributos conhecidos, e as cadastradas por vendedores, os que ainda estiverem no começo da descrição
  ("Tipo: Fire; Raridade: Rare."), que é onde as especificações do catálogo foram gravadas. Nas cartas de
  Magic antigas, a cor sai do custo de mana. O que o vendedor apagou da descrição não tem como voltar.
- **Capas dos jogos:** são recortes quadrados da arte de uma carta de cada jogo, em
  `app/static/img/jogos/<slug>.webp`. Três vêm das fotos da carga inicial; a de One Piece vem da imagem
  oficial da carta OP01-003 em onepiece-cardgame.com, recortada acima da marca "SAMPLE". Um jogo sem
  arquivo de capa aparece só com o nome.
- **Logos dos jogos:** nos quadrados da página inicial, a logo oficial de cada jogo fica no lugar do nome
  (`app/static/img/jogos/logos/<slug>.webp`), e o nome continua como texto alternativo da imagem. As de
  Pokémon Trading Card Game e Magic: The Gathering vêm do Wikimedia Commons; as de Yu-Gi-Oh! Trading Card
  Game e One Piece Card Game, da Wikipédia em inglês. Foram convertidas para WebP com fundo transparente, e a
  do One Piece, que é preta, vai em branco para aparecer sobre a capa. Um jogo sem arquivo de logo aparece
  com o nome escrito.
- **Imagens do catálogo:** a imagem grande é baixada e vira a foto da carta (`instance/fotos/`); as
  miniaturas da busca são baixadas uma vez e servidas pela loja (`instance/catalogo/`). Nenhuma página
  aponta direto para os sites das APIs, o que o YGOPRODeck exige. Em Yu-Gi-Oh! a API devolve a carta com
  todas as edições em que saiu, e o vendedor escolhe a sua.
- **Aprovação da loja (RN12):** o leilão nasce "pendente", visível só para o vendedor e para o
  administrador. O lojista aprova (o que registra o depósito) ou recusa com um motivo, em
  **Administração › Leilões**. O leilão aprovado começa sozinho na data de início; se a aprovação sair
  depois dela, começa na aprovação.
- **Cancelamento (RF20):** só o vendedor cancela, em **Vender**, e só enquanto o leilão não tem lances:
  aguardando aprovação, agendado ou já ativo. Com lance não há cancelamento, porque o lance é irrevogável
  (RN03). O leilão fica "cancelado", a carta fica "cancelada" e `dataFimReal` guarda o instante do
  cancelamento. O botão abre uma confirmação antes de enviar, sem JavaScript (`<details>`). A conferência
  roda com o banco travado, então um lance que chega junto com o cancelamento impede o cancelamento. Se a
  carta já estava na loja, o vendedor a retira no balcão; essa devolução não é registrada no sistema.
- **Exclusão do leilão cancelado:** depois de cancelar, o vendedor pode **Excluir do site** aquele leilão,
  em **Vender**, com uma confirmação. A carta, as fotos enviadas, os atributos e o leilão são apagados do
  banco e do disco, e o leilão some também do histórico da loja. Só vale para o leilão que o próprio
  vendedor cancelou, que por isso nunca teve lances nem arremate: o recusado pela loja continua na lista,
  com o motivo da recusa. O que fica é uma linha no log de auditoria (RF19), com o número do leilão e o
  nome da carta, que só a loja vê. A regra foi pedida pelo dono do projeto, sem um requisito numerado.
- **Data de início:** o formulário vem preenchido com o horário em que foi aberto, e um início até 15
  minutos no passado é aceito, para não barrar quem demora a preencher.
- **Administrador (RN14):** é um `Usuario` de outro tipo, não um cliente com permissão a mais: não compra,
  não vende e não tem carteira. Entra com um nome de usuário, guardado no campo de e-mail. Toda rota de
  `/admin` confere o perfil no servidor; cliente recebe 403 e visitante vai para o login.
- **Pagamento (RF11):** o saldo da carteira e o gateway podem ser combinados. Sem credencial configurada, o
  gateway é um objeto local ([app/pagamento.py](app/pagamento.py)) que confirma na hora, sem cobrar. As
  regras são conferidas antes da cobrança, e o saldo só é debitado com o pagamento confirmado (RN18). São
  três modos, nesta ordem: Mercado Pago, se a credencial existe; Pix pela chave da loja, se a chave está
  cadastrada; gateway local, se não há nenhum dos dois.
- **Pix pela chave da loja:** escolhido pelo dono do projeto para a loja receber sem conta em provedor de
  pagamento. A loja monta o código do Pix estático do Banco Central ([app/pix.py](app/pix.py)): a chave, o
  nome e a cidade do recebedor, o valor exato e um identificador por código, com o CRC no fim; o QR Code é
  desenhado no servidor, em SVG, pela biblioteca `segno`, a única dependência nova. O tipo da chave é
  escolhido pelo lojista porque onze dígitos podem ser um CPF ou um celular com DDD. Cada código gerado fica
  gravado (tabela `cobrancas_pix`) com o texto que mostrou: trocar a chave só vale para os códigos seguintes.
  Como o site não enxerga a conta do banco, quem diz que o dinheiro entrou é o lojista, na aba **Pix**, e
  cada resposta entra no log (RF19). O comprador avisa que pagou; daí até a resposta da loja o arremate não
  expira, para a demora da loja não virar descumprimento do comprador (RN06). Avisar e gerar código só valem
  antes do prazo, então avisar sem pagar segura a carta só até a loja responder. Depois do prazo, a resposta
  do lojista diz quando o Pix entrou: dentro do prazo, quita; depois, o valor vai para a carteira e o
  arremate expira. Como no Mercado Pago, o Pix que entra e não pode mais quitar o arremate (já pago,
  expirado, saldo combinado usado em outra coisa) é creditado na carteira do comprador. O lojista também
  confirma um código que o comprador pagou e não avisou, ou um que ele mesmo tinha recusado, e acha qualquer
  código pelo identificador. Limites conhecidos: nada confere o extrato, então a confirmação vale o que o
  lojista viu; o código estático pode ser pago duas vezes, e a segunda transferência é devolvida fora do
  site; o identificador da transferência no banco (EndToEndId) não é guardado, então nada impede o lojista
  de confirmar por engano dois códigos com uma transferência só. Quem tira a chave sem ter o Mercado Pago
  volta ao gateway local, que não cobra: a opção diz isso na tela.
- **Mercado Pago:** com `MERCADOPAGO_ACCESS_TOKEN`, a loja usa o Checkout Pro
  ([app/mercado_pago.py](app/mercado_pago.py)), falando com a API por HTTPS, sem SDK. **Pagar** grava uma
  cobrança (tabela `cobrancas`) com uma referência aleatória e leva o comprador à página do Mercado Pago,
  onde ele escolhe Pix ou cartão (boleto fica de fora, porque leva dias para compensar, e a cobrança expira
  junto com o prazo de pagamento do arremate). O arremate só fica pago quando a loja consulta a API do
  Mercado Pago e ela responde que o pagamento daquela referência foi aprovado, em reais e no valor certo: o
  que vem no endereço de volta e no aviso (webhook) serve só para saber qual pagamento consultar, então
  ninguém quita um arremate forjando um endereço ou um aviso. Por isso o webhook dispensa login e token
  CSRF, e a assinatura do aviso não é conferida. A confirmação roda com o banco travado: a volta do
  comprador e o aviso, que chegam quase juntos, pagam uma vez só. Se o dinheiro entra e o arremate não pode
  mais ser quitado (prazo vencido, arremate já pago por outra cobrança, saldo combinado usado em outra
  coisa), o valor recebido é creditado na carteira do comprador, em vez de se perder. A forma de pagamento
  registrada é a que o Mercado Pago informa.
- **E-mail do código de retirada:** quando o pagamento é confirmado (na hora, pela volta do comprador, pelo
  botão de conferir ou pelo aviso do Mercado Pago), a loja manda ao e-mail do comprador o código de retirada
  ([app/correio.py](app/correio.py)), por SMTP, com a biblioteca padrão. O envio roda depois de o pagamento
  estar gravado: uma falha do servidor de e-mail vai para o log e não desfaz nada, porque o código continua
  em Arremates. Como só quem resolve a cobrança manda o e-mail, o aviso repetido do Mercado Pago não manda
  outro; um pagamento que vira crédito na carteira não manda nenhum. O código vai no texto e não no
  assunto, que aparece nas notificações do celular. Sem servidor configurado, um objeto local faz o papel
  dele e não manda nada. A função foi pedida pelo dono do projeto; é uma parte do RF23, que continua sem a
  central de notificações.
- **E-mails do leilão:** a aprovação, a recusa (com o motivo) e o encerramento também viram e-mail, pedidos
  pelo dono do projeto ([app/correio.py](app/correio.py), [tests/test_notificacoes.py](tests/test_notificacoes.py)).
  Valem as mesmas regras do e-mail do código de retirada: o envio roda depois de a mudança estar gravada, uma
  falha vai para o log e não desfaz nada, e só o pedido que fez a mudança manda o e-mail, então nada é
  repetido. O vendedor não recebe o nome de quem arrematou, nem o comprador o de quem vendeu (RNF06), e o
  código de retirada continua só no e-mail do pagamento. Quem deu lance e perdeu não é avisado. O
  encerramento acontece no pedido de qualquer visitante, e por isso esses e-mails só levam o endereço da
  loja quando `LEILAO_URL_PUBLICA` está definida: o endereço do pedido não é usado, para ninguém pôr o
  próprio domínio nos links. Os endereços em `.invalid`, que são os das contas da carga inicial, são pulados.
  O envio é síncrono, como o do pagamento: com o servidor de e-mail lento, o visitante cujo pedido encerra
  leilões espera os envios (até 10 segundos por operação de cada mensagem).
- **Entrega e repasse:** o código de retirada tem 8 caracteres, sem os que se confundem ao ditar (I, L, O,
  0 e 1). Ele é gerado no encerramento, mas o comprador só o vê depois de pagar, porque antes disso não
  serve para nada. O lojista nunca vê o código: cada carta paga vira um card de entrega pendente na página
  Leilões e na aba Entregas, e a página da entrega pede o código que o comprador apresenta e o confere com
  aquele arremate. O repasse do valor líquido acontece dentro do registro da entrega, na mesma transação
  do banco (RN08).
- **Prazo de pagamento sem reoferta:** vencido o prazo, o sistema marca o descumprimento e devolve a carta
  ao vendedor. A reoferta ao segundo colocado (RF21) não foi feita; o prazo de aceite dela já é
  configurável, mas ainda não tem efeito.
- **Log de auditoria (RF19):** cada operação de cliente ou do lojista grava usuário, valor, IP e hora. O
  que o sistema faz sozinho (iniciar, encerrar, expirar) entra sem usuário e sem IP. Lance recusado não
  entra no log.
- **Visual (v4 do DESIGN.md):** a paleta é a harmonia complementar montada no Adobe Color, com cinco cores:
  o azul profundo `#000881` (botões e itens ativos), o marinho `#111442` (cards), o azul claro `#8088FF`
  (links, foco e contornos), o dourado `#D7B948` (valores em dinheiro) e o dourado escuro `#826700` (o filete
  dourado). As demais são tons dessas cinco. Verde, vermelho e o vermelho dos botões de cancelar e excluir
  ficam só para estado e ação. As superfícies têm degradê, contorno fino e sombra. A mudança foi só de cores e estilos
  ([app/static/css/app.css](app/static/css/app.css)): a estrutura das páginas e as medidas são as mesmas.
- **Marca CardHammer:** o topo do site e a aba do navegador mostram o símbolo da CardHammer, recolorido
  para a paleta do site, com o nome ao lado no topo ([app/static/img/marca/](app/static/img/marca/),
  [base.html](app/templates/base.html)). O título das páginas e o rodapé continuam com "Leilão TCG", o nome
  do projeto na especificação.
- **Erro e sucesso:** vermelho e verde reforçam o estado, que continua dito também por ícone e texto (ver
  DESIGN.md).
- **Fotos:** cada carta da carga inicial tem três fotos (frente, detalhe da arte e detalhe do canto),
  recortadas da imagem em alta resolução e normalizadas na proporção 63:88.
- **Fotos do vendedor:** ao criar o leilão, o vendedor anexa até 6 fotos da carta dele (JPEG, PNG ou WebP,
  até 8 MB cada). Elas são opcionais, porque a carta sempre passa pela conferência no balcão (RN12), e
  entram depois da imagem do catálogo, que continua sendo a capa nas listas. O formato é reconhecido pelos
  primeiros bytes do arquivo, e o nome gravado é gerado pela loja: o nome e o tipo que o navegador manda não
  são usados. O navegador reduz as fotos grandes para 1600 px antes do envio; sem JavaScript, vai o arquivo
  original. O lojista vê as fotos no card do leilão pendente e na página da carta; na página do leilão elas
  aparecem inteiras (sem o corte na proporção da carta), em uma galeria um pouco menor que a anterior, cuja
  coluna de miniaturas rola quando há muitas fotos.
- **Esquema do banco:** [app/schema.sql](app/schema.sql) cria a versão 4; o que mudou depois fica em um
  arquivo por versão ([app/schema_v5.sql](app/schema_v5.sql), as cobranças do Mercado Pago,
  [app/schema_v6.sql](app/schema_v6.sql), os atributos das cartas, e [app/schema_v7.sql](app/schema_v7.sql),
  o Pix da loja), aplicado também nos bancos que já existem. O código de uma versão anterior não abre um
  banco já atualizado: ele o recria, com a carga inicial. Guarde uma cópia de `instance/leilao.sqlite3` antes
  de voltar a um commit mais antigo.
- **Lance e carteira:** o lance não consulta o saldo da Carteira, como no diagrama (há um teste para isso).

## Referências de design e usabilidade

Diretrizes de interface e boas práticas de acessibilidade e usabilidade aplicadas no projeto.
O diagnóstico, o plano e a referência visual aprovados estão em
[docs/v2/etapa1-plano.md](docs/v2/etapa1-plano.md) e [docs/v2/referencia/](docs/v2/referencia/). A auditoria
das telas novas e a validação do RNF01 estão em [evidencias/auditoria-interface.md](evidencias/auditoria-interface.md).

## Créditos das imagens

As imagens das cartas são marcas e propriedade das respectivas editoras (The Pokémon Company, Wizards of
the Coast, Konami e Bandai). Foram usadas aqui só como exemplo das fotos que um vendedor enviaria, em um projeto
acadêmico sem fins comerciais. Fontes: [pokemontcg.io](https://pokemontcg.io), [TCGdex](https://tcgdex.dev),
[Scryfall](https://scryfall.com), [YGOPRODeck](https://ygoprodeck.com) e [OPTCG API](https://optcgapi.com). A fonte Roboto (SIL Open Font License) é servida localmente.

As logos de Pokémon, Magic: The Gathering, Yu-Gi-Oh! e One Piece Card Game são marcas registradas das mesmas
empresas. Aparecem na página inicial só para identificar cada jogo, neste projeto acadêmico sem fins
comerciais, e não indicam vínculo nem endosso delas. Fontes dos arquivos:
[Wikimedia Commons](https://commons.wikimedia.org) e [Wikipédia](https://en.wikipedia.org).
