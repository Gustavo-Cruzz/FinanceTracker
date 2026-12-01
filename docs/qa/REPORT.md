# Verificação integrada — 2026-12-01

Projeto Docker `carteira-qa`, porta 3400, banco/volumes/credenciais próprios. A carteira do usuário não foi alterada pelos testes de navegador. Foram reaproveitados somente arquivos públicos do cache, sem chaves, backups ou segredos de produção.

## Fontes reais

Carteira fictícia: PETR4 100 × R$32,50; ITUB4 50 × R$35; EGIE3 80 × R$25. B3/CVM/BCB públicos, sem token brapi em QA. Scores observados: Petrobras 94,84, Itaú 76,23 e Engie 73,80; valores são resultados preliminares das regras, não recomendações.

Benchmark com cadastro CVM atual e mesma data-base: energia teve 21 pares elegíveis e 8–12 válidos conforme indicador; petróleo 3 elegíveis e 1–3 válidos; bancos 16 elegíveis e 2–3 válidos. Menos de três valores válidos não produz mediana. Amostras, exclusões e contas foram conferidas pelo fluxo da interface. Não há exigência de completar dados inexistentes para aumentar cobertura.

## Navegador

Playwright/Chromium, desktop 1440×1000 e celular 390×844. Cinco telas em estados vazio e preenchido, checagem de overflow da página, ausência de erros JavaScript, screenshots em `screenshots/`. Tabelas largas têm rolagem própria. Resultado: dois testes de telas vazias e quatro testes de carteira preenchida passaram. Fluxos adicionais: login inválido e recuperação com senha correta, logout, criar/editar/excluir PETR3 em QA, prévia exata de R$3.250,00, publicar versão de pesos e recalcular score com essa versão.

A verificação identificou e corrigiu contraste da navegação selecionada/hover e perda de query string no proxy, que impedia a consulta de proveniência de um par. O fluxo de inspeção de contas faz parte do teste de regressão de navegador.

## Backend e operação

60 testes Python passaram. Typecheck e build de produção Next.js passaram. Backup QA cifrado real restaurado em banco aleatório: 19 tabelas e migração 007 conferidas; banco temporário removido. Não houve restauração sobre produção.

Evidências anteriores complementares: advisory lock em duas conexões PostgreSQL, retomada/idempotência do agendador, COTAHIST real, modelos com fixtures reais, API/CRUD através do Compose, HTTPS com CA local confiada, HSTS, rejeição de origem externa e limite de corpo 64 KB.

Destino externo de backup e domínio público não foram fornecidos. Suporte/configuração e testes locais existem; não se afirma upload remoto real ou emissão de certificado público.

## Aplicação principal após reinício

Build/recriação de api, worker e web concluídos, PostgreSQL preservado. Quatro serviços ativos, API/banco healthy, migração 007 e `alembic check` sem divergências. Home, portfolio e sources responderam HTTP 200 com autenticação. Token comparado internamente com a configuração: carregado em api/worker, sem exposição do valor. Consulta brapi v2 autenticada para EGIE3 retornou HTTP 200 e o ativo solicitado. Etapa `daily_sector_benchmark` registrada como success. Stack QA encerrada; dados/volumes da aplicação principal preservados.
