# Operação do Carteira BR

## Instalação local

```bash
python scripts/setup_env.py
docker compose up -d --build
docker compose ps
```

O assistente de configuração preserva valores existentes e gera segredos ausentes em `.env`, com permissão 0600, sem exibi-los. Acesse http://localhost:3000. Usuário padrão: admin; consulte APP_PASSWORD no seu `.env`. Nunca publique esse arquivo. A porta web está vinculada a 127.0.0.1; API e PostgreSQL não publicam portas.

O banco recebe a senha como valor separado, usando URL.create no código; caracteres especiais não são concatenados a uma URL SQL.

## Atualização diária e retomada

APP_SYNC_HOUR é 23, no fuso APP_TIMEZONE (America/Sao_Paulo). O worker verifica a última execução que deveria ter ocorrido: se o servidor estava desligado, retoma a última data pendente ao iniciar, sem fabricar um histórico de posições para todos os dias perdidos.

Etapas: preços B3, snapshot, balanços CVM, capitalização, indicadores, dados prudenciais, scores, integridade e backup. Há bloqueio exclusivo PostgreSQL entre workers e recálculo manual. Etapas concluídas não são repetidas na mesma data agendada. Etapas interrompidas são identificadas e retomadas com unicidade dos dados. Falhas são registradas por etapa; dados ausentes não recebem zero.

COTAHIST traz preços oficiais não ajustados por proventos. A data de pregão original é preservada. A consulta considera arquivos recentes para atravessar finais de semana/feriados; não cria cotações em datas sem negociação. A brapi v2 é complemento opcional, habilitado por BRAPI_TOKEN, sem contratar plano pago.

A estimativa de capitalização CVM+B3 está suspensa: o CSV de composição não informa se as ações estão em unidades ou milhares. Observações antigas desse método são preservadas para auditoria, mas não são usadas. Capitalização brapi pode refletir negociação intradiária; o fechamento da carteira continua sendo o oficial B3.

Snapshots guardam quantidades/preço médio cadastrados, valores conhecidos, data agendada e instante real de captura. Não reconstroem compras e vendas, dividendos, lucro realizado ou rentabilidade histórica. Capturas agendadas passadas nunca usam uma cotação de data futura.

## Backup diário cifrado

O worker executa pg_dump em formato customizado, usando um snapshot PostgreSQL exportado em transação REPEATABLE READ. Contagens de tabelas e versão Alembic vêm do mesmo snapshot, para a restauração poder ser conferida mesmo se a carteira mudar durante o dump.

O dump é cifrado/autenticado com Fernet (biblioteca cryptography). Arquivos temporários em claro usam permissão 0600 e são removidos ao terminar. O limite do MVP é 256 MB em claro, pois Fernet exige o conteúdo em memória. Backups maiores falham com diagnóstico, sem dizer que houve backup válido. Não há remoção automática de backups antigos.

- Arquivos cifrados: volume encrypted_backups, em /app/data/backups.
- Chave: volume separado backup_keys, arquivo /app/keys/backup.key, criado automaticamente com permissão 0600; alternativamente BACKUP_KEY configurada pelo operador.
- Nunca envie a chave junto dos arquivos cifrados. Guarde uma cópia privada da chave fora da máquina; sem ela, o backup não pode ser recuperado.

Exportar para uma pasta privada escolhida pelo operador:

```bash
mkdir -m 700 -p backups-export
docker compose cp worker:/app/data/backups/. ./backups-export/
docker compose cp worker:/app/keys/backup.key ./backup-key.private
chmod 600 ./backup-key.private
```

Esses caminhos são ignorados no versionamento. Se BACKUP_KEY foi fornecida por ambiente, guarde esse valor no seu gerenciador privado; o arquivo automático pode não existir. Trocar a chave não recifra backups anteriores: preserve as chaves usadas por eles.

Testar uma restauração completa, sem sobrescrever produção:

```bash
docker compose exec worker python -m app.jobs.backup --verify-latest
```

O comando decifra o artefato, cria um banco com nome aleatório carteira_verify_…, executa pg_restore com parada em erro e confere todas as contagens e a versão Alembic do manifesto. O banco temporário é removido ao terminar; restore_verified_at só é gravado após aprovação. O usuário do PostgreSQL precisa poder criar esse banco de teste (na composição padrão ele pode). Em caso de queda forçada do processo, um banco temporário pode permanecer; inspecione antes de removê-lo. Não use esse prefixo para bancos próprios.

Para criar/verificar um backup por comando, após a execução diária terminar:

```bash
docker compose exec worker python -m app.jobs.backup --day 2026-12-01
```

O comando respeita o bloqueio e a unicidade diária. Datas devem representar uma execução atual real, não uma tentativa de reconstruir o banco do passado.

## Cópia externa

Configure um destino que aceite PUT HTTPS e um nome de arquivo por dia:

```dotenv
BACKUP_UPLOAD_URL_TEMPLATE=https://seu-destino.example/backup/{filename}
BACKUP_UPLOAD_AUTHORIZATION=Bearer_seu_valor_de_autorizacao
```

Use o valor de cabeçalho exigido por seu serviço (por exemplo `Bearer token` ou `Basic …`), em campo separado. A URL pode conter uma assinatura de acesso; ela não é registrada nos logs normais. Não há redirecionamentos e só o arquivo cifrado é enviado. A chave nunca acompanha o upload. Nenhum destino real é escolhido ou contratado pelo sistema.

Após alterar a configuração, recrie os serviços para atualizar os ambientes:

```bash
docker compose up -d
```

`uploaded` significa resposta HTTP 2xx do destino, e não prova retenção permanente ou restauração remota. Configure retenção/expiração no seu armazenamento e teste uma cópia recuperada desse local. Sem destino configurado, Administração mostra explicitamente que existe apenas a cópia local cifrada.

## VPS com HTTPS

Defina APP_DOMAIN (domínio sob seu controle) e CADDY_EMAIL no `.env`. Aponte os registros DNS para a VPS e permita acesso às portas 80/443 do proxy. Não publique 8000/5432. Inicie:

```bash
docker compose -f docker-compose.yml -f docker-compose.vps.yml up -d --build
```

Caddy obtém/renova certificados HTTPS e redireciona HTTP. O perfil configura APP_ORIGIN para o domínio HTTPS. Os volumes caddy_data/caddy_config preservam certificados. A configuração é baseada na [documentação oficial do Caddy](https://caddyserver.com/docs/automatic-https). A emissão pública depende de DNS/domínio/portas corretos; esses recursos não são contratados ou alterados automaticamente.

O proxy substitui X-Forwarded-For com o endereço de conexão. Next.js assina a identidade encaminhada com PROXY_SHARED_SECRET; a API só confia em identidade assinada. A limitação persiste em PostgreSQL: cinco falhas por cliente e trinta globais em uma janela de quinze minutos. Credenciais válidas limpam os contadores se ainda não houver bloqueio. Não há bypass por trocar um cabeçalho de IP sem assinatura. Uma sequência de falhas pode bloquear o proprietário até o fim da janela; acesso local ao banco permite diagnóstico. Requests sem credenciais não são tentativas de senha e retornam 401.

Requisições de alteração no proxy exigem Origin igual a APP_ORIGIN, com corpo máximo de 64 KB. Os dados financeiros não ficam em localStorage, não são colocados no HTML público e respostas de API são no-store. A API compara as credenciais em tempo constante e não publica mensagens que distingam usuário e senha incorretos.

## Limites das verificações

A integridade diária confere valores finitos, posições, presença/idade dos preços, validação de FKs e regras, e registra contagens. Não é um pg_checksums físico offline do cluster. Administração mostra data e resultado de cada rotina; consulte erros e dados pendentes antes de usar uma análise.
