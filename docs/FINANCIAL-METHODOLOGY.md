# Proveniência e fórmulas financeiras

## Identidade e fontes

O código completo da ação e seu ISIN são conferidos no cadastro público de companhias listadas da B3. Somente instrumentos brasileiros de ações (ISIN BR…AC…) ativos e com cotação são aceitos. O CNPJ e o código CVM precisam concordar com o cadastro de emissores ativos negociados em bolsa publicado pela CVM. Classes com o mesmo CNPJ compartilham companhia e fundamentos. Não se infere CNPJ pelo prefixo do ticker.

As demonstrações são os ZIPs anuais ITR/DFP da [CVM](https://dados.cvm.gov.br/dataset/cia_aberta-doc-itr). O worker consulta diariamente o ano atual e os dois anteriores. Os arquivos da CVM têm política de atualização semanal; consultar diariamente não significa que novos balanços sejam publicados todos os dias. Os ZIPs completos são mantidos no cache do worker; só companhias que estão na carteira são ingeridas no banco.

## Relatórios preservados

Cada relatório é identificado por companhia, data-base, tipo, versão, escopo e SHA-256 do conteúdo contábil. Repetições são ignoradas. Uma mudança do conteúdo com o mesmo número de versão gera outro registro, preservando o anterior. Escopos individuais e consolidados, períodos comparativos, descrições e linhas originais são mantidos. A data de recebimento pela CVM, quando disponível, fica separada da ingestão e da data-base; é uma data, não uma hora de divulgação confirmada.

Todos os valores são convertidos para reais respeitando ESCALA_MOEDA (MIL ou UNIDADE). Moedas/escalas desconhecidas são rejeitadas. As tabelas financeiras usam NUMERIC e a API envia textos decimais. Não se usa zero para preencher ausência.

## Indicadores `cvm-calendar-v1`

A avaliação usa exclusivamente demonstrações consolidadas. Para cada data-base, escolhe a maior versão disponível, com desempate por ingestão e ID. Períodos individuais nunca são somados aos consolidados. Contas comparativas ficam armazenadas, mas não substituem silenciosamente o relatório original de outra data-base. A metodologia usa as versões mais recentes que foram ingeridas, portanto não deve ser usada como uma simulação histórica do que era conhecido em cada data.

Nesta versão, fluxos só são normalizados para exercícios de janeiro a dezembro e datas trimestrais de março, junho, setembro e dezembro. Outros calendários permanecem sem cálculo. Falta de denominador, base não positiva para um múltiplo ou conta ambígua retorna `null` com explicação.

- Trimestre isolado: acumulado do ano até o trimestre menos acumulado até o trimestre anterior; primeiro trimestre é o próprio acumulado.
- TTM: no fechamento anual, o fluxo anual; nas outras datas, acumulado atual + anual anterior − acumulado do mesmo período do ano anterior.
- ROE: lucro líquido TTM / média dos patrimônios líquidos atual e de 12 meses antes, ambos positivos.
- Margem líquida: lucro TTM / receita TTM positiva.
- Conversão de caixa: caixa operacional TTM / lucro TTM positivo. Prefere DFC indireta; usa direta somente na ausência da conta indireta.
- Liquidez corrente: ativo circulante / passivo circulante positivo.
- Capitalização contábil: patrimônio líquido / ativo total positivo.
- Dívida líquida financeira: empréstimos e financiamentos de curto e longo prazo menos caixa e equivalentes. O código da conta precisa concordar com sua descrição. Arrendamentos não são incluídos automaticamente.
- Dívida líquida / resultado operacional: usa o resultado operacional TTM, **não é dívida líquida/EBITDA**.
- Crescimento: TTM atual / TTM de 12 meses antes − 1; apenas quando a base anterior é positiva.

Cada cálculo armazena versão da fórmula, IDs dos fatos utilizados, referência do relatório, resultado, qualidade e data de cálculo. Recalcular com os mesmos fatos não duplica indicadores; retificações mantêm os cálculos anteriores para auditoria. A API retorna a revisão mais recente de cada indicador/período.

A interface sinaliza data-base com mais de 180 dias. Essa sinalização informa defasagem contábil, não um prazo regulatório universal. A versão inicial foi estendida com DVA, taxonomia bancária, fontes prudenciais e scores, descritos nas seções seguintes. As fórmulas continuam identificadas por versão e não substituem dados ausentes por zero.

## Testes com fonte real

`tests/fixtures/cvm/manifest.json` registra URLs, hashes dos ZIPs originais, companhia selecionada e transformação aplicada aos recortes offline. Apenas linhas de código CVM 9512 foram filtradas; valores e colunas originais foram mantidos. Testes confirmam escalas, trimestres, TTM, ausência, idempotência e preservação de retificações, inclusive conteúdo alterado sem mudança do número da versão.

# Extensão `cvm-calendar-v2` e modelos de saúde

A DVA foi acrescentada à ingestão. As demonstrações de bancos usam hierarquia própria: patrimônio BPP 2.08, lucro consolidado DRE 3.09 e lucro da controladora 3.09.01, com descrição verificada. Não se chama o resultado bancário antes dos tributos de EBIT industrial. A liquidez corrente não é inferida de depósitos/passivos financeiros.

## Novas fórmulas

- EBITDA calculado: resultado antes do resultado financeiro e dos tributos TTM menos a D&A negativa da DVA 7.04.01 TTM. Não é um EBITDA ajustado publicado/auditado pela companhia. O [conceito da CVM](https://conteudo.cvm.gov.br/legislacao/resolucoes/resol156.html) orienta a composição; diferenças de classificação e perímetro devem ser verificadas na reconciliação da companhia.
- Juros: DVA 7.08.03.01, remuneração de capitais de terceiros. Cobertura = resultado operacional TTM / juros positivos TTM da DVA. Não é cobertura de juros pagos em caixa nem de toda despesa financeira cambial.
- CAPEX identificado: saídas de caixa de aquisições, adições, compras ou aplicação no imobilizado/intangível, nas contas de investimentos da DFC. Exclui aquisições de empresas e alienações. Havendo pai e filhas compatíveis, usa o pai e não soma ambos. Contas não identificadas deixam o cálculo indisponível; não viram zero.
- FCF calculado: caixa operacional TTM menos esse CAPEX identificado. Não é FCF oficial ajustado; não inclui automaticamente todas as obrigações de concessão, arrendamentos ou aquisições societárias. Margem FCF = FCF / receita TTM positiva.
- ROIC financeiro: EBIT TTM após taxa efetiva de tributos entre 0 e 100%, dividido pelo capital financeiro médio (PL + empréstimos/financiamentos − caixa), entre a data atual e 12 meses antes; bases positivas. Arrendamentos não são agregados automaticamente. Taxa efetiva = −tributos sobre o lucro TTM / resultado antes dos tributos TTM positivo.
- P/L: capitalização de mercado informada pela brapi / lucro TTM atribuído aos sócios da controladora, quando positivo. A capitalização é armazenada por empresa, com data, hash e resposta original; não se somam capitalizações de classes diferentes.
- EV/EBITDA simplificado: (capitalização + dívida financeira líquida) / EBITDA calculado positivo. Não inclui ajustes automáticos de minoritários e arrendamentos; essa definição fica registrada no snapshot da avaliação.

## Fonte prudencial bancária

O serviço Olinda IFData retornou HTTP 500 nas consultas de dados desta sessão. A implementação usa os próprios arquivos públicos JSON consumidos pela [interface oficial IF.data do BCB](https://www3.bcb.gov.br/ifdata/), cujo catálogo `relatorios2025a2030` e endpoint `arquivos` responderam corretamente. As fórmulas JavaScript dos arquivos não são executadas.

O vínculo é exato entre o CNPJ básico da companhia B3/CVM e o registro individual BCB, seguido pelo código oficial de conglomerado prudencial. Não se faz busca aproximada por nome. Holding e conglomerado não têm necessariamente o mesmo perímetro contábil; ambos os registros e o vínculo ficam na proveniência da observação. A avaliação bancária escolhe uma data-base comum à CVM e aos indicadores prudenciais.

- Capital: índice de Basileia informado pelo BCB. Valores ausentes/não aplicáveis não recebem zero.
- Crédito: inadimplência arrastada dividida pela soma das carteiras C1 a C5 e carteira não informada da taxonomia IF.data desde 2025. Não é rotulada como simples atraso acima de 90 dias. Componentes precisam estar todos presentes e consistentes. Não se cruza automaticamente essa série com a taxonomia anterior a 2025.

As colunas de origem são conferidas contra seus metadados; se IDs/descrições mudarem, a coleta falha com diagnóstico em vez de reinterpretar números. O cache é diário. Só companhias bancárias presentes na carteira recebem registros no banco.

## Pesos padrão e cobertura

| Dimensão | Industrial | Utilities | Bancos |
| --- | ---: | ---: | ---: |
| Rentabilidade | 25% (ROE/ROIC) | 20% (ROE/ROIC) | 30% (ROE) |
| Endividamento | 25% | 30% | — |
| Geração de caixa | 25% | 25% | — |
| Crescimento/estabilidade | 15% | 15% | 15% |
| Capital regulatório | — | — | 25% |
| Qualidade de crédito | — | — | 25% |
| Valuation | 10% | 10% | 5% |

O arquivo `backend/app/services/scoring/rules.py` contém as curvas explícitas. Cada critério faz interpolação linear entre pontos, limitada pelas notas extremas. As notas são arredondadas para duas casas; o total é a soma dos pesos × notas, também com duas casas e arredondamento half-up. As faixas são 80–100 Saudável, 65–79,99 Estável, 45–64,99 Atenção e 0–44,99 Risco elevado.

Todos os critérios da versão ativa precisam de dados. Se um for ausente/não aplicável ou a data-base tiver mais de 180 dias, a nota total é nula e a classificação é Não avaliado; pesos não são redistribuídos. Capitalização com mais de sete dias também impede valuation atual. Setores financeiros sem modelo bancário compatível não recebem o modelo industrial silenciosamente. A data-base de referência, a data de mercado e o instante de avaliação são distintos.

São modelos preliminares de acompanhamento, sem calibração estatística universal. Pesos e curvas ficam versionados em `score_rules`; a interface permite publicar novos pesos com identificador novo, preservando as avaliações anteriores. A API também valida curvas explícitas e soma dos pesos igual a 1. Nos bancos, critérios de capital e crédito são obrigatórios.

## Alertas independentes e histórico

- Patrimônio líquido negativo gera alerta crítico mesmo sem score.
- Para indústria/utilities, caixa operacional TTM negativo nas três últimas datas-base disponíveis gera alerta crítico; são janelas sobrepostas, não três anos independentes.
- Prejuízo TTM gera aviso.
- Nos bancos, Basileia abaixo de 10% é faixa crítica preliminar do modelo, não declaração de violação do limite regulatório individual.
- Aumento da inadimplência arrastada de pelo menos 1,5 ponto percentual, ou de pelo menos 50% com aumento mínimo de 0,5 ponto percentual, gera alerta crítico entre as duas últimas observações disponíveis.

Um score alto não suprime alertas. Avaliações guardam regras, IDs de indicadores, capitalização, valores, lacunas e alertas. A mesma execução com os mesmos dados e dia é idempotente; dias, inputs ou versões diferentes geram histórico. Não são inventadas avaliações anteriores ao cadastro. A API não apresenta como atual uma nota que ficou velha, cuja regra mudou ou cujos inputs foram atualizados sem recálculo.

## Comparação setorial `cvm-sector-v1`

Além da comparação parcial de scores das companhias cadastradas, há medianas de indicadores das companhias ativas Categoria A negociadas em bolsa no mesmo setor cadastral CVM dos ativos mantidos. O cadastro é atual, não uma reconstrução histórica do universo. Esse setor é amplo e pode reunir negócios distintos; não há filtro de liquidez ou ranking de toda a B3. Preços e valuation dos pares não são coletados.

O mesmo motor contábil calcula os pares com consolidação, calendário e data-base iguais. A empresa selecionada é excluída da mediana. São mostrados número de pares elegíveis, válidos e excluídos por indicador; a mediana exige três valores válidos. Ausência, calendário incompatível e conta ambígua não recebem zero. Bancos comparam somente ROE, margem líquida, crescimento do lucro e patrimônio/ativo; não recebem indicadores industriais.

Cada agregado mantém versão do motor, data do cadastro da coorte, empresas, valores, contas utilizadas, versões dos relatórios, URLs e hashes SHA-256 dos ZIPs. A interface permite abrir a amostra e suas contas. A coleta só amplia fundamentos dos setores necessários à carteira, sem criar posições ou buscar cotações de toda a bolsa.

A versão `cvm-calendar-v3` aceita as hierarquias bancárias IFRS e convencional, sempre conferindo a descrição da conta: PL 2.08/2.03, lucro consolidado 3.09/3.11 e controladora 3.09.01/3.11.01. Correspondências ambíguas ficam nulas; resultado de operações continuadas não substitui automaticamente o lucro consolidado.

## Fechamentos gratuitos e capitalização calculada

O fechamento da posição vem de COTAHIST diário B3: PREULT do mercado à vista, BDI 02, moeda R$, normalizado pelo fator FATCOT e conferido pelo ISIN. A data do pregão é preservada; valores não são ajustados por proventos. A contagem do trailer dos arquivos diários distribuídos exclui cabeçalho/rodapé, conferida contra a quantidade de registros de cotação. A origem e o registro bruto ficam no histórico.

A composição de capital CVM mantém valores emitidos e em tesouraria por classe ordinária/preferencial, versão, data-base e linha original. Quando há apenas classes ON/PN com preço oficial disponível na mesma data, a capitalização alternativa é a soma de (ações emitidas menos tesouraria) × preço por classe. Essa estimativa usa composição de até 180 dias, não presume preços iguais para classes ausentes nem inventa ajustes de quantidades posteriores ao balanço. Subclasses preferenciais sem distribuição confiável impedem a estimativa. A avaliação expõe aviso, data e proveniência. Uma capitalização brapi da mesma data tem preferência.


**Correção de escala:** a capitalização CVM+B3 e cálculos por ação baseados na composição foram suspensos. A CVM admite escala em unidades ou milhares, não identificada no CSV de composição. Registros históricos são preservados, mas não usados como valores atuais. A brapi fornece capitalização com data e pode ser intradiária; fechamento de carteira permanece COTAHIST.

## Referência externa VerificaAções e Bazin

O worker tenta consultar a página pública de cada ação da carteira no primeiro cadastro e após a etapa diária de cotações. O valor de Graham e o preço teto de Bazin publicados pela fonte são identificados separadamente e armazenados com URL, data de captura, datas informadas na página e hash dos dados. A extração exige identificação do ticker e estrutura reconhecida; respostas de erro ou páginas alteradas não geram dados. HTTP 403 aparece nos trabalhos de Administração e não impede o restante do pipeline. Graham local e preço externo não são misturados.

A página de uma ação descreve Bazin como média anual de proventos de cinco anos dividida por 0,06, enquanto a página institucional de metodologia menciona proventos dos últimos 12 meses. Por essa divergência, o aplicativo apresenta o valor publicado como referência externa, sem afirmar que o recalculou ou preencher dividendos ausentes. Caso não exista observação válida, o preço teto permanece indisponível. O acesso à fonte a partir deste ambiente retornou HTTP 403 na validação inicial; não há garantia de disponibilidade futura.

Também é possível informar, editar ou remover manualmente o preço teto por ação. O valor manual tem prioridade na tela e é identificado com data; não modifica nem apaga o histórico de observações externas. Ao removê-lo, a tela volta a usar o valor da fonte, quando disponível.

## Livro de operações e preço médio

- **Fonte:** extrato de Negociação da B3 (`b3-negociacao`) e lançamentos manuais. O código fracionário (PETR4F) equivale ao lote padrão. Uma linha ilegível, ou em que quantidade × preço não confere com o valor, rejeita o arquivo inteiro.
- **Identidade:** data, tipo, código, instituição, quantidade e preço, mais a ordem entre linhas idênticas. Períodos sobrepostos não duplicam; duas execuções iguais no mesmo dia contam como duas.
- **Preço médio:** compras somam quantidade × preço + taxas ao custo. Vendas reduzem o custo na proporção vendida e não alteram o preço médio. Posição zerada reinicia o custo.
- **Resultado da venda:** quantidade × preço − taxas − custo proporcional, antes de impostos. Não há separação de day trade.
- **Ordem no dia:** o extrato não traz horário; aplicam-se saldo inicial, eventos, troca de código, compras e vendas, nessa ordem.
- **Eventos:** desdobramento e grupamento multiplicam a quantidade e mantêm o custo; bonificação soma quantidade e o custo informado; troca de código transfere quantidade e custo. São lançados manualmente.
- **Saldo inicial sugerido:** quantidade e custo que, aplicados antes da primeira operação, levam o cálculo à posição cadastrada. Só é gravado se o usuário registrar.
- **Aporte:** compras menos vendas no período, com taxas. Saldos iniciais não entram, porque não têm data de compra conhecida.
- **Pendências:** venda acima do saldo, quantidade divergente ou código não confirmado na B3/CVM nunca alteram a posição cadastrada.
