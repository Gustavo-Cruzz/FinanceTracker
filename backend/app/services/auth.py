import hashlib
import hmac
import os
import secrets
from datetime import datetime,timezone
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models import AuthThrottle

WINDOW=900

def client_address(request):
    address=request.headers.get('x-client-address','')
    signature=request.headers.get('x-client-signature','')
    secret=os.environ.get('PROXY_SHARED_SECRET','')
    if secret and address and len(address)<=200:
        expected=hmac.new(secret.encode(),address.encode(),hashlib.sha256).hexdigest()
        if secrets.compare_digest(signature,expected):return address
    return request.client.host if request.client else 'unknown'

def authenticate(request,credentials,db):
    if credentials is None:raise HTTPException(401,'Credenciais inválidas',headers={'WWW-Authenticate':'Basic'})
    current=datetime.now(timezone.utc)
    secret=os.environ.get('PROXY_SHARED_SECRET','local-only')
    address=client_address(request)
    keys=[(hmac.new(secret.encode(),('client:'+address).encode(),hashlib.sha256).hexdigest(),5),('global-account',30)]
    rows=[]
    # Always lock in a stable order to avoid authentication deadlocks under concurrency.
    for key,limit in sorted(keys):
        row=db.scalar(select(AuthThrottle).where(AuthThrottle.client_key==key).with_for_update())
        if row is None:
            try:
                with db.begin_nested():
                    row=AuthThrottle(client_key=key,failures=0,window_started_at=current);db.add(row);db.flush()
            except IntegrityError:
                row=db.scalar(select(AuthThrottle).where(AuthThrottle.client_key==key).with_for_update())
        start=row.window_started_at
        if start.tzinfo is None:start=start.replace(tzinfo=timezone.utc)
        remaining=WINDOW-int((current-start).total_seconds())
        if remaining<=0:row.failures=0;row.window_started_at=current;remaining=WINDOW
        if row.failures>=limit:
            db.commit()
            raise HTTPException(429,'Muitas tentativas de acesso. Aguarde e tente novamente.',headers={'Retry-After':str(max(1,remaining))})
        rows.append(row)
    password=os.environ.get('APP_PASSWORD','')
    user=os.environ.get('APP_USER','admin')
    valid_user=secrets.compare_digest(credentials.username.encode(),user.encode())
    valid_password=secrets.compare_digest(credentials.password.encode(),password.encode())
    if not password or not (valid_user and valid_password):
        for row in rows:row.failures+=1
        db.commit()
        raise HTTPException(401,'Credenciais inválidas',headers={'WWW-Authenticate':'Basic'})
    for row in rows:row.failures=0
    db.commit()
