"""Encrypted custom-format pg_dump. Keys never accompany backup uploads."""
import hashlib
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse
import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select,text
from app.database import Base
from app.providers.cvm import canonical
from app.models import BackupArtifact

class BackupError(ValueError):pass

def cipher():
    configured=os.environ.get('BACKUP_KEY')
    if configured:return Fernet(configured.encode())
    path=Path(os.environ.get('BACKUP_KEY_FILE','/app/keys/backup.key'))
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:pass
    else:
        with os.fdopen(descriptor,'wb') as file:file.write(Fernet.generate_key())
    return Fernet(path.read_bytes().strip())

def postgres_env(url,database=None):
    if not url.drivername.startswith('postgresql'):raise BackupError('Backup PostgreSQL requer banco PostgreSQL')
    environment=dict(os.environ)
    environment.update({'PGHOST':url.host or 'db','PGPORT':str(url.port or 5432),'PGUSER':url.username or 'carteira','PGPASSWORD':url.password or '', 'PGDATABASE':database or url.database,'PGCONNECT_TIMEOUT':'15'})
    return environment

def create_dump(engine):
    descriptor,filename=tempfile.mkstemp(suffix='.dump')
    os.close(descriptor)
    try:
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as connection:
            with connection.begin():
                snapshot=connection.scalar(text('SELECT pg_export_snapshot()'))
                counts={table:connection.scalar(text('SELECT COUNT(*) FROM "'+table+'"')) for table in Base.metadata.tables}
                version=connection.scalar(text('SELECT version_num FROM alembic_version'))
                result=subprocess.run(['pg_dump','--format=custom','--no-owner','--no-acl','--snapshot='+snapshot,'--file',filename],env=postgres_env(engine.url),capture_output=True,timeout=300)
                if result.returncode!=0:raise BackupError('pg_dump falhou; verifique conexão e versão do cliente PostgreSQL')
        path=Path(filename)
        if path.stat().st_size>256*1024*1024:raise BackupError('Backup excedeu 256 MB; configure solução de streaming antes de ampliar o volume')
        data=path.read_bytes()
        if not data.startswith(b'PGDMP'):raise BackupError('pg_dump retornou formato inesperado')
        return data,{'alembic_version':version,'tables':counts}
    finally:Path(filename).unlink(missing_ok=True)

def upload(path,client=None):
    template=os.environ.get('BACKUP_UPLOAD_URL_TEMPLATE','')
    if not template:return False,None
    if '{filename}' not in template:raise BackupError('BACKUP_UPLOAD_URL_TEMPLATE deve conter {filename}')
    url=template.replace('{filename}',path.name)
    parsed=urlparse(url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:raise BackupError('Destino de backup deve usar HTTPS; credenciais devem ir no cabeçalho separado')
    headers={'Content-Type':'application/octet-stream'}
    authorization=os.environ.get('BACKUP_UPLOAD_AUTHORIZATION')
    if authorization:headers['Authorization']=authorization
    # Signed URLs and Authorization must never appear in normal request logs.
    logging.getLogger('httpx').setLevel(logging.WARNING)
    own=client is None
    client=client or httpx.Client(timeout=120,follow_redirects=False)
    try:
        with path.open('rb') as file:
            response=client.put(url,headers=headers,content=file)
        if not 200<=response.status_code<300:raise BackupError(f'Upload do backup cifrado falhou (HTTP {response.status_code})')
    except httpx.HTTPError:
        raise BackupError('Conexão com destino de backup cifrado falhou') from None
    finally:
        if own:client.close()
    return True,parsed.hostname

def run_backup(db,day,client=None):
    root=Path(os.environ.get('BACKUP_DIR','/app/data/backups'))
    root.mkdir(parents=True,exist_ok=True)
    record=db.scalar(select(BackupArtifact).where(BackupArtifact.backup_date==day))
    if record:
        path=root/record.filename
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=record.sha256:raise BackupError('Artefato de backup ausente ou com hash divergente')
    else:
        plaintext,manifest=create_dump(db.get_bind())
        encrypted=cipher().encrypt(plaintext)
        # Verify authenticated decryption before publishing the artifact.
        if cipher().decrypt(encrypted)!=plaintext:raise BackupError('Autoverificação da cifra falhou')
        name='carteira-'+day.isoformat()+'.dump.fernet'
        path=root/name
        descriptor,temporary=tempfile.mkstemp(dir=root)
        try:
            with os.fdopen(descriptor,'wb') as file:file.write(encrypted)
            Path(temporary).replace(path)
        finally:Path(temporary).unlink(missing_ok=True)
        record=BackupArtifact(backup_date=day,filename=name,sha256=hashlib.sha256(encrypted).hexdigest(),size_bytes=len(encrypted),uploaded=False,manifest_json=canonical(manifest))
        db.add(record);db.commit()
    if not record.uploaded:
        record.uploaded,record.destination_host=upload(path,client)
        db.commit()
    return record


def verify_restore(db,artifact):
    import secrets
    import json
    import psycopg
    from psycopg import sql
    from app.models import now
    path=Path(os.environ.get('BACKUP_DIR','/app/data/backups'))/artifact.filename
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=artifact.sha256:raise BackupError('Hash do backup diverge do registro')
    plaintext=cipher().decrypt(path.read_bytes())
    descriptor,filename=tempfile.mkstemp(suffix='.dump')
    with os.fdopen(descriptor,'wb') as file:file.write(plaintext)
    url=db.get_bind().url
    target='carteira_verify_'+secrets.token_hex(8)
    parameters={'host':url.host or 'db','port':url.port or 5432,'user':url.username,'password':url.password,'dbname':'postgres','connect_timeout':15}
    created=False
    try:
        with psycopg.connect(**parameters,autocommit=True) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(target)));created=True
            try:
                result=subprocess.run(['pg_restore','--exit-on-error','--no-owner','--no-acl','--dbname',target,filename],env=postgres_env(url,database=target),capture_output=True,timeout=300)
                if result.returncode:raise BackupError('Restauração de teste falhou; o banco de produção não foi alterado')
                with psycopg.connect(**{**parameters,'dbname':target}) as restored:
                    expected=json.loads(artifact.manifest_json)
                    for table,count in expected['tables'].items():
                        found=restored.execute(sql.SQL('SELECT COUNT(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]
                        if found!=count:raise BackupError('Contagem divergente após restauração da tabela '+table)
                    version=restored.execute('SELECT version_num FROM alembic_version').fetchone()[0]
                    if version!=expected['alembic_version']:raise BackupError('Versão de migração divergente após restauração')
            finally:
                if created:admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(target)))
        artifact.restore_verified_at=now();db.commit()
        return {'tables_verified':len(expected['tables']),'alembic_version':version,'temporary_database_removed':True}
    finally:Path(filename).unlink(missing_ok=True)
