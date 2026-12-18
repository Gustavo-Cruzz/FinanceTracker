# Auditoria do objetivo — Carteira BR v0.1

Verificação em 2026-12-01 contra a especificação original fornecida. Dados de teste reais são públicos; posições fictícias de QA ficam em projeto Docker separado da carteira do usuário.

| Requisito | Implementação e evidência |
| --- | --- |
| Quatro containers privados | Next.js/TypeScript, FastAPI/SQLAlchemy, PostgreSQL 17 e worker independente; Compose só publica web em loopback. |
| Carteira agregada | CRUD autenticado, quantidade/preço médio NUMERIC, prévia exata e exclusão que preserva histórico. Testes API/PostgreSQL e navegador. |
| Patrimônio, valorização e alocação | Decimal, dados incompletos explicitamente indisponíveis; dashboard real e testes de cálculo. Sem lucro realizado, proventos atribuídos ou retorno anterior ao cadastro. |
| Identidade dos ativos | Instrumento B3/ISIN, CNPJ/código CVM cruzados, classes compartilham empresa. Testes e cadastro real PETR4/ITUB4/EGIE3. |
| Cotação diária gratuita | COTAHIST B3, conferência de layout/ISIN/moeda/fator/trailer; brapi v2 opcional. Arquivos reais e pipeline dos três setores. |
| Balanços versionados | ITR/DFP/DVA, contas brutas, escopos, datas, versões e hashes. Testes reais de retificação/idempotência. |
| Indicadores e TTM | Mesmo motor consolidado, trimestres/TTM sem dupla contagem, referências e contas auditáveis; nulos para calendários/fórmulas incompatíveis. |
| Três modelos transparentes | Industrial, utilities e bancos; regras/curvas/pesos versionados, detalhes, faixas, lacunas e alertas independentes. Scores reais dos três modelos e testes. |
| Comparação e tendências | Histórico de avaliações, evolução trimestral e gráfico quando há duas cotações; benchmark CVM além da carteira com mesma data-base, amostras/exclusões/proveniência. Mediana exige três pares. |
| Cinco telas responsivas | Vazio/preenchido em desktop/celular, login inválido, CRUD, prévia e publicação/reavaliação de regras; Playwright e screenshots em docs/qa. |
| Atualização diária | 23h America/Sao_Paulo, somente posições/setores necessários, advisory lock, data agendada, retomada e idempotência; tests e execução real PostgreSQL. |
| Qualidade e diagnóstico | Datas/fontes, atrasos, ausência, tarefas e erros na Administração; integridade lógica diária. |
| Snapshot diário | Captura real separada da referência; sem preço futuro ou reconstrução de operações anteriores. Testes e snapshot QA. |
| Backup cifrado e restauração | pg_dump com snapshot consistente e manifesto, Fernet, chave separada; restauração real conferiu 19 tabelas e migração 007 e removeu banco temporário. |
| Cópia externa | Upload HTTPS de ciphertext configurável e testado com transporte controlado; destino real depende do operador e não foi configurado. |
| Autenticação e HTTPS | Limites persistentes, identidade HMAC do proxy, Origin/corpo limitado; TLS local com CA confiada e Caddy para VPS. Domínio/DNS público não informado. |

Na verificação de 2026-12-01, 60 testes Python passaram (114 em 2026-12-18, com o esquema na migração 011); TypeScript e build Next.js passaram. Os testes de navegador usam `.qa.env` e porta 3400; não executar scripts destrutivos de carteira vazia em uma carteira de produção preenchida. Detalhes de cobertura e limitações em [qa/REPORT.md](qa/REPORT.md), [FINANCIAL-METHODOLOGY.md](FINANCIAL-METHODOLOGY.md) e [OPERATIONS.md](OPERATIONS.md).

Os modelos são preliminares e as comparações usam o setor cadastral CVM atual, sem filtro de liquidez ou reconstrução histórica do universo. Informações ausentes nunca são preenchidas com zero. Não houve contratação de serviço, publicação em domínio público ou upload para destino externo real.
