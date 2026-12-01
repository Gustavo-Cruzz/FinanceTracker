# Operação privada

A composição publica somente 127.0.0.1:3000. Não altere para 0.0.0.0 sem HTTPS e controle de acesso na frente. API e banco não têm portas publicadas. Os contêineres de aplicação rodam sem root.

APP_PASSWORD e DB_PASSWORD devem ser distintos e longos. `.env` é ignorado e deve ter permissão 0600. Não inclua esse arquivo em issues ou relatórios. O proxy encaminha somente `/api/v1/*` e exige mesma origem para mutações no navegador. A API exige credenciais próprias em cada operação. Dados não são armazenados no navegador entre recargas.

Pendente: configurar proteção persistente contra tentativas de login, HTTPS e backups externos criptografados antes de uso remoto. Nenhuma dessas capacidades está sendo declarada pronta nesta etapa.
