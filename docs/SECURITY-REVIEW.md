# Security review — autenticação, proxy e backups

Escopo: `backend/app/services/auth.py`, `backend/app/services/backup.py`, endpoints de operações/autenticação, proxy Next.js e configuração Caddy. A revisão seguiu a skill security-review e os fluxos efetivos de entrada, configuração e persistência.

Não foram identificadas vulnerabilidades exploráveis com alta confiança no escopo revisado após os ajustes. Isso não representa uma garantia universal de segurança.

Evidência aplicada:

- Rotas privadas dependem da autenticação; mensagens não distinguem erro de usuário/senha. Comparação em tempo constante. Tentativas são limitadas por cliente e globalmente no PostgreSQL; cabeçalhos de identidade só são confiáveis com HMAC do servidor web. Locks/SAVEPOINT preservam os contadores sob concorrência.
- O perfil VPS substitui X-Forwarded-For e só publica o proxy HTTPS; API e PostgreSQL não têm portas públicas. O perfil local publica apenas loopback.
- Alterações no proxy exigem origem configurada e corpo limitado a 64 KB, inclusive streaming sem Content-Length. Não há CORS permissivo com credenciais nem estado financeiro em localStorage.
- SQL vindo de parâmetros de rota usa ORM; nomes de bancos temporários de restauração são gerados pelo servidor e escapados com psycopg.sql.Identifier. Processos pg_dump/pg_restore recebem listas de argumentos sem shell e senha via ambiente, sem senha nos argumentos.
- Destino externo de backup vem de configuração privada do operador, não de input de API. Só aceita HTTPS sem credenciais na URL de autoridade, não segue redirecionamentos e envia apenas ciphertext. URL assinada e cabeçalho de autorização não são publicados nos logs normais.
- Backup usa criptografia autenticada de biblioteca mantida, com chave aleatória em local separado (0600), arquivo em claro temporário 0600 e limpeza ao terminar. O manifesto e o dump compartilham um snapshot transacional PostgreSQL.
- Caminhos de backup, chave e restauração são controlados pelo servidor; a API expõe somente metadados e resultados. Não há execução de código/fórmulas recebidas das fontes externas. React escapa rótulos e mensagens como texto.

Verificações: testes de autenticação/limite persistente/cabeçalhos falsos; origem e corpo grande; upload HTTPS só de ciphertext, sem segredos nos logs; alteração de token criptográfico rejeitada; restauração real de 18 tabelas e migração 006 em banco temporário; conexão HTTPS local com CA explicitamente confiada, login/API/HSTS e restrições de origem/tamanho.

Limites operacionais: uso remoto requer domínio/DNS e perfil HTTPS configurados. Ainda não foi configurado um destino externo real pelo operador; o upload foi testado com transporte controlado. A chave deve ser exportada de forma privada e guardada separadamente. Dados públicos/segredos de implantação não foram tratados como entrada arbitrária de um atacante para produzir falsos positivos de SSRF ou injeção.
