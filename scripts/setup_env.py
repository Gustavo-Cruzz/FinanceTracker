"""Create local secrets without displaying them. Preserve existing configured values."""
from pathlib import Path
import secrets
import os

path=Path('.env')
source=path.read_text() if path.exists() else Path('.env.example').read_text()
lines=source.splitlines()
for key in ['DB_PASSWORD','APP_PASSWORD','PROXY_SHARED_SECRET']:
    indexes=[i for i,line in enumerate(lines) if line.startswith(key+'=')]
    existing=lines[indexes[0]].split('=',1)[1] if indexes else ''
    if not existing or existing.startswith(('troque_','substituir_')):
        replacement=key+'='+secrets.token_urlsafe(32)
        if indexes:lines[indexes[0]]=replacement
        else:lines.append(replacement)
path.write_text('\n'.join(lines)+'\n');path.chmod(0o600)
print('Configuração privada pronta em .env; credenciais preservadas ou geradas, sem exibição.')
