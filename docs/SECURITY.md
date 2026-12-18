# Operação privada

A composição publica somente 127.0.0.1:3000. Não altere para 0.0.0.0 sem HTTPS e controle de acesso na frente. API e banco não têm portas publicadas. Os contêineres de aplicação rodam sem root.

APP_PASSWORD e DB_PASSWORD devem ser distintos e longos. `.env` é ignorado e deve ter permissão 0600. Não inclua esse arquivo em issues ou relatórios. O proxy encaminha somente `/api/v1/*`, limita o corpo a 64 KB (3 MB apenas na importação do extrato) e exige mesma origem para mutações no navegador. A API exige credenciais próprias em cada operação. Dados financeiros não são armazenados no navegador. Com "Manter conectado" (padrão), a credencial fica no `localStorage` até o usuário sair; sem a opção, fica no `sessionStorage` da aba. Não use "Manter conectado" em computadores compartilhados.

Já implementados: limite persistente de tentativas de login, perfil Caddy HTTPS para VPS e backup diário cifrado. Antes do uso remoto, o operador ainda precisa configurar o domínio/DNS e o destino externo dos backups; veja [OPERATIONS.md](OPERATIONS.md).
