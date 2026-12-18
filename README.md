# Carteira BR

Aplicação privada para uma carteira agregada de ações brasileiras. MVP self-hosted com dados públicos, atualizações diárias e avaliações rastreáveis.

## Instalação local para cada pessoa

Cada instalação cria **um usuário e uma carteira próprios**, com banco local separado. Não há cadastro pela tela nem sincronização automática entre computadores.

### 1. Pré-requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) com Docker Compose, ou Docker Engine com o plugin Compose, iniciado antes dos comandos.
- Git para clonar o repositório.
- Python 3 para gerar automaticamente as senhas. Se não tiver Python, use a alternativa manual abaixo.

No terminal, obtenha o endereço do repositório com quem o publicou e execute:

```bash
git clone <URL_DO_REPOSITORIO>
cd FinanceTracker
```

Se o clone tiver outro nome, use o nome da pasta criada. Confirme o Docker com `docker compose version`.

### 2. Criar seu login e a configuração privada

Na raiz do projeto, execute:

```bash
python3 scripts/setup_env.py
```

No Windows, use `py scripts/setup_env.py`. O comando cria `.env` a partir do exemplo, gera senhas individuais e preserva valores já configurados. Abra o arquivo `.env` em um editor de texto e consulte ou altere:

- `APP_USER`: nome de usuário para entrar na aplicação; o padrão é `admin`.
- `APP_PASSWORD`: senha do login, gerada pelo script. Você pode alterá-la por uma senha pessoal forte.
- `BRAPI_TOKEN`: token pessoal da brapi (o plano gratuito basta). B3, CVM e BCB funcionam sem ele, mas com o token a carteira ganha cotação durante o pregão, variação do dia, 3 meses de histórico desde o cadastro e valor de mercado (P/L, P/VP, EV/EBITDA).
- `BRAPI_PLAN`: `free` (padrão), `startup`, `pro` ou `business`. Ao trocar de plano, só altere este valor: tickers por requisição, histórico (3 meses, 1 ano, 10 anos), proventos e intervalo mínimo de atualização se ajustam sozinhos.

`DB_PASSWORD` e `PROXY_SHARED_SECRET` também são gerados automaticamente e devem continuar preenchidos. Use valores diferentes para cada pessoa. O `.env` é privado e não deve ser compartilhado ou enviado ao Git. Para editar os valores, prefira letras, números, `-` e `_`, evitando problemas de interpretação pelo Compose.

**Sem Python:** copie `.env.example` para `.env` usando seu gerenciador de arquivos ou terminal, abra `.env` e substitua `DB_PASSWORD`, `APP_PASSWORD` e `PROXY_SHARED_SECRET` por três valores aleatórios fortes e diferentes, cada um com pelo menos 32 caracteres. Defina `APP_USER` e, se desejar, `BRAPI_TOKEN`. Não deixe os textos de exemplo. Depois prossiga para o próximo passo.

### 3. Subir a aplicação

```bash
docker compose up -d --build
docker compose ps
```

A primeira execução baixa as imagens e pode demorar alguns minutos. Acesse **http://localhost:3000** e entre com `APP_USER` e `APP_PASSWORD` do seu `.env`. Cadastre ações em **Minha carteira**; a primeira coleta pode levar alguns minutos. A tela Administração mostra as tarefas e possíveis erros das fontes.

O banco PostgreSQL e a API ficam na rede privada do Docker; somente a interface é publicada em `127.0.0.1:3000` do próprio computador. O banco, os backups cifrados e sua chave ficam em **volumes Docker locais**, não no clone nem no Git. Cada pessoa deve cuidar dos próprios backups; consulte [operação e restauração](docs/OPERATIONS.md).

### Comandos úteis

```bash
docker compose ps             # estado dos serviços
docker compose logs -f worker # acompanhar atualizações
docker compose stop           # parar, preservando os dados
docker compose start          # voltar a iniciar
docker compose up -d --build  # aplicar atualizações do código
```

`docker compose down` também preserva os volumes por padrão. **Não use `docker compose down -v` se quiser manter a carteira e as chaves**: essa opção remove os volumes. Limpezas de volumes do Docker também podem apagá-los.

Após alterar `APP_USER`, `APP_PASSWORD` ou `BRAPI_TOKEN` no `.env`, execute `docker compose up -d` para recriar os serviços com a nova configuração. `DB_PASSWORD` inicializa o banco apenas na primeira criação do volume: alterá-la depois no `.env` não muda a senha já gravada no PostgreSQL.

Os fechamentos vêm do arquivo público COTAHIST da B3; CVM e BCB também são gratuitos. A brapi v2 complementa com cotação atrasada, histórico, busca de tickers e, a partir do plano Startup, proventos (dividend yield, renda estimada e preço teto de Bazin calculado). O consumo é contado por mês: no plano gratuito (1.000 requisições/mês) o intervalo de atualização automática é recalculado para a cota durar até o fim do mês, e 10% ficam reservados para ações manuais. Uso e plano aparecem em Administração. A consulta ao VerificaAções pode retornar HTTP 403, reportado em Administração; o preço teto também pode ser informado manualmente.

## Antes de publicar o repositório

O `.gitignore` cobre `.env` e variantes, bancos SQLite, dumps, backups cifrados e chaves. O PostgreSQL padrão usa um volume Docker externo ao repositório. Isso protege arquivos **ainda não rastreados**: o Git continua acompanhando arquivos que já foram adicionados anteriormente.

Antes do primeiro push, revise `git status --short` e `git diff --cached --name-only`. Confirme que `.env`, bancos, backups, chaves e exportações não estão na lista. Se algum já estiver no índice, remova-o do controle com `git rm --cached -- CAMINHO` (sem apagar a cópia local) e confirme novamente. Se uma credencial já foi enviada a um repositório remoto, ela deve ser substituída; removê-la do último commit não apaga automaticamente o histórico remoto.

## O que está implementado

- FastAPI, SQLAlchemy, migração Alembic e PostgreSQL no Compose.
- Interface Next.js em português com login, visão geral (patrimônio, resultado, variação do dia, proventos, evolução por período, composição por ativo e setor), carteira com busca de tickers e página por empresa (cotação, indicadores, preço justo, saúde e balanços).
- Ações (ON/PN) e units (ticker terminado em 11, ISIN tipo CD) da B3.
- Valores monetários NUMERIC e serialização decimal exata na API.
- Capital investido, valorização não realizada e alocação; patrimônio incompleto fica explicitamente indisponível.
- API autenticada e proxy no servidor Next.js, sem credenciais do backend no bundle.
- Worker diário após 23h em America/Sao_Paulo, consultando somente ativos com posições, com bloqueio PostgreSQL e unicidade de preços.
- Registro de execuções por etapa e falhas por ativo. Etapas interrompidas são retomadas com operações idempotentes; resultados terminais não são repetidos no mesmo dia.
- Identidade cruzada B3/CVM no cadastro; classes da mesma empresa compartilham CNPJ e fundamentos.
- Ingestão ITR/DFP dos últimos três anos, com contas originais, versões, hashes, datas e escopos preservados.
- Indicadores consolidados, trimestres isolados e TTM com rastreabilidade dos fatos utilizados.
- Detalhes da empresa, evolução trimestral, gráfico de cotações, relatórios e inspeção de contas.
- Fontes, presença de token e agendamento visíveis na Administração.

- Fechamentos oficiais COTAHIST B3 sem token, com ISIN/moeda/fator e datas de pregão conferidos; brapi opcional.
- Capitalização de mercado fornecida pela brapi; a estimativa por composição CVM está suspensa até a escala de ações do documento ser verificável.
- Três modelos setoriais, pesos/curvas versionados, justificativas, alertas independentes e histórico de avaliações. A nota é exibida com pelo menos 70% dos pesos cobertos (marcada como parcial); critérios ausentes ficam fora e nunca valem zero. Bancos exigem capital e crédito do BCB.
- Tela Saúde funcional, pesos editáveis na Administração e alocação/alertas no dashboard.
- Snapshots diários, retomada após reinício, integridade lógica e backup cifrado diário.
- Restauração real verificada em banco temporário, com contagens e versão de migração comparadas.
- Limite persistente de tentativas de acesso, identidade do proxy assinada, corpo limitado e perfil Caddy HTTPS para VPS.

## Aportes e extrato da B3

A tela **Aportes** calcula quantidade, preço médio, aportes por mês e resultado das vendas a partir das operações:

1. Na [Área do Investidor da B3](https://www.investidor.b3.com.br), exporte o extrato de **Negociação** em Excel. Ele reúne todas as suas corretoras.
2. Em Aportes, escolha o arquivo e confira a prévia. Nada é gravado antes de você confirmar, e uma importação pode ser desfeita.
3. Resolva as pendências, se houver: saldo inicial para compras anteriores ao extrato, desdobramento, bonificação ou troca de código (por exemplo, ELET3 para AXIA3).

Uma posição já cadastrada só passa a ser calculada quando a quantidade bate com a das operações ou quando você escolhe usar o valor calculado. Entram ações e units; fundos, ETFs, BDRs, opções e direitos são ignorados e listados. O extrato não traz corretagem nem taxas. Regras de cálculo: [docs/FINANCIAL-METHODOLOGY.md](docs/FINANCIAL-METHODOLOGY.md).

Cada pessoa deve usar o próprio `BRAPI_TOKEN`: os [termos da brapi](https://brapi.dev/legal/terms-of-use) proíbem repassar o acesso à API a terceiros.

## Comparação e verificação

A tela Saúde compara indicadores com pares do mesmo setor cadastral CVM, data-base e consolidação. Mostra mediana, cobertura, exclusões e contas utilizadas; menos de três pares válidos deixa a mediana indisponível. O setor é amplo e não há filtro de liquidez ou ranking de toda a bolsa.

A verificação inclui 114 testes Python, Compose/PostgreSQL, fontes reais de três setores, restauração de backup e testes de navegador desktop/celular. Evidências e limites: [docs/requirements-checklist.md](docs/requirements-checklist.md) e [docs/qa/REPORT.md](docs/qa/REPORT.md).

Não exponha a instalação diretamente na internet: a autenticação Basic da API exige HTTPS quando utilizada remotamente. Com "Manter conectado neste navegador" (padrão), as credenciais ficam no `localStorage` e sobrevivem a recarregamentos e ao fechamento do navegador até você clicar em Sair; sem essa opção, ficam no `sessionStorage` da aba. Não use "Manter conectado" em computadores compartilhados. Não há apuração tributária, proventos atribuídos ou rentabilidade histórica.

## Desenvolvimento e testes

```bash
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt pytest
.venv/bin/python -m pytest -q tests
cd frontend
npm ci
npm run build
```

Testes da API usam SQLite isolado. Isso não substitui a verificação de locks e persistência em PostgreSQL.

Para testar o fluxo HTTP completo em uma carteira vazia, com o Compose ativo, execute `.venv/bin/python scripts/verify_stack.py`. O teste cria e remove uma posição temporária; ele recusa carteiras já preenchidas.

As fórmulas, limites de calendário contábil e recortes reais utilizados nos testes estão em [docs/FINANCIAL-METHODOLOGY.md](docs/FINANCIAL-METHODOLOGY.md). Exercícios fora de janeiro-dezembro e fórmulas sem dados suficientes permanecem sem cálculo.

Operação, HTTPS, agendamento, chave de backup, cópia externa e restauração: [docs/OPERATIONS.md](docs/OPERATIONS.md). A cópia externa requer um destino do operador; nenhum serviço foi contratado. O perfil HTTPS foi testado com CA local, sem publicar a aplicação na internet.
