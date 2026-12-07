# RPCR v2 — contrato operacional experimental

A aba Estratégia BTC é indicativa, não transmite ordens e não altera o diário. V1
continua em backend/estrategia_btc.py e gui/janela_estrategia.py para regressão.

## Política inicial
Bear / Lateral / Bull: 25 / 50 / 80% BTC, tolerância de 5 p.p., custo estimado
0,15% por lado, mínimo maior entre 10 USDT e 1% do patrimônio operacional,
destino fronteira, política Defensiva. Nenhum regime é presumido no primeiro uso.
O usuário confirma a tendência de sua fonte externa. Livre e Conservadora
também estão disponíveis. A política Defensiva só admite venda abaixo do
ponto de equilíbrio em Bear. Bloqueio não é garantia de exposição máxima.

## Matemática
Patrimônio V=QP+C; peso w=QP/V. Se fora da banda, destino a escolhido pelo
usuário. Compra bruta (aV-QP)/(1+af), venda bruta (QP-aV)/(1-af);
gatilho teórico aC/[Q(1-a)] quando definido. Preço de equilíbrio PM/(1-f).
Quantidade truncada a oito casas antes de verificar mínimo e projeção.
Teto de compra inclui custo; teto de venda considera valor bruto.
Reservas absolutas protegidas; BTC externo excluído. USDT externo somente
por opção explícita e pressupõe disponibilidade. Preços atuais validados
pelo PriceManager. Inconsistências do diário ou PM desconhecido em BTC
existente bloqueiam indicação. Cotações e saldos operacionais não são
uma garantia de disponibilidade na corretora.

## Auditoria local
estrategia-rpcr-v2.json contém revisões completas da configuração e do
regime com data UTC; estrategia-rpcr-decisoes-v2.jsonl contém entradas,
revisão e decisão; estrategia-rpcr-ultima-v2.json é cache de deduplicação.
Reconhecimento de venda defensiva não equivale a ordem nem execução.
O backup portátil inclui os três arquivos quando presentes e verifica seus
hashes SHA-256 antes da recuperação em uma pasta nova. Backups anteriores
continuam recuperáveis. Nenhum dado pessoal deve ser versionado no Git.

## Validação
Testes unitários e smoke gráfico isolado. Backtesting anterior foi
exploratório em BTC/USD diário, com indicador substituto de tendência.
Não equivale à homologação do motor operacional em BTC/USDT 4h,
nem demonstra rentabilidade futura. Impostos não estão no cálculo.
Nenhuma publicação ou integração automática na main.

## Replay com motor compartilhado

`python -m backend.rpcr_backtest historico.csv --politica Defensiva --atraso 7`
aceita CSV diário com date_utc, open, close, regime. Regime deve ser o sinal
realmente disponível no fechamento daquela data, nunca uma rotulagem retroativa.
A execução é na abertura seguinte (mais atraso opcional). Saída JSON com curva,
drawdown, operações, prejuízos e parâmetros. Não inclui impostos. Não há GUI
de backtesting nem fonte de sinais históricos embutida nesta etapa.

## Candidata à distribuição 1.1.0

RPCR é um módulo experimental e indicativo. Não envia ordens. A publicação
oficial exige nova validação dos pacotes para esta versão e aprovação
administrativa do SHA exato de main no ambiente production. Não reutilizar
arquivos v1.0.3 como atualização. A validação com os sinais históricos reais do indicador externo permanece pendente.

## Marco operacional declarado
Histórico documental ativo exige confirmação de BTC e USDT negociáveis, PM documentado (se BTC positivo), custódia e referência de extrato/custo. O marco é exclusivo da estratégia, não é somado ao histórico. Prefixo do diário e demais posições/custódias são identificados por SHA-256. Somente lançamentos posteriores ao marco entram no cálculo. Alterações anteriores, retroatividade, custódias alteradas e taxas desconhecidas bloqueiam até nova conferência. Compras e vendas de outras moedas impactam caixa USDT; USDC não é USDT. USDT externo deve estar desativado. O backup portátil inclui o histórico de marcos. Se o diário global recusar novos registros, não contorne sua validação: reconfirme os saldos reais. Confirme disponibilidade na corretora antes de executar.
Candidata 1.1.2: confirme os saldos pelo botão no cabeçalho da aba Estratégia BTC. O usuário precisa manter operações posteriores restritas ao conjunto de contas declarado, e reconfirmar o marco após transferências não representadas no diário.
