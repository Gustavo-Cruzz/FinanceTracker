# Estado da implementação — 2026-12-01

Carteira BR v0.1 implementada conforme a especificação fornecida: quatro serviços privados, carteira agregada, fontes gratuitas B3/CVM/BCB, três modelos de saúde, comparação setorial auditável, cinco telas, execução diária, integridade, backup cifrado, restauração e perfil HTTPS.

A comparação foi ampliada além das empresas cadastradas para companhias Categoria A do mesmo setor cadastral CVM. Motor `cvm-calendar-v3`, benchmark `cvm-sector-v1`, migrações 001–007. Apenas setores necessários à carteira são coletados; preços dos pares não são buscados. Medianas exigem três pares válidos e mostram exclusões/fontes.

Verificação: 60 testes Python, typecheck/build, fontes reais industrial/bancos/utilities, backup/restauração de 19 tabelas/migração 007, navegador desktop/celular em QA isolado. Consulte [requirements-checklist.md](requirements-checklist.md) e [qa/REPORT.md](qa/REPORT.md).

O usuário forneceu BRAPI_TOKEN no `.env`. A configuração deve ser preservada e carregada por api/worker no rebuild/restart final. O token é complemento opcional; fontes gratuitas continuam disponíveis.

Domínio/DNS público e destino externo de backup são configurações do operador ainda não informadas. Não houve publicação pública ou upload remoto real. Fórmulas, cobertura e limitações: [FINANCIAL-METHODOLOGY.md](FINANCIAL-METHODOLOGY.md). Operação: [OPERATIONS.md](OPERATIONS.md).

Comandos: `DOCKER_CONFIG=/tmp/carteira-docker-config docker compose up -d --build`; Python de desenvolvimento em `/tmp/carteira-venv`; testes `python -m pytest -q tests`; frontend `npm --prefix frontend run typecheck`. QA usa exclusivamente `docker compose --env-file .qa.env -p carteira-qa`, porta 3400, sem alterar posições de produção. Scripts verify_stack/verify_free_pipeline exigem carteira vazia e não devem ser executados na carteira de um usuário ativo.
