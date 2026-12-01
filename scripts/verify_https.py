"""Verify HTTPS/auth/origin guards with an ephemeral local CA; no public deployment."""
import os
import secrets
import ssl
import subprocess
import tempfile
import time
from pathlib import Path
import httpx

settings=dict(line.split('=',1) for line in Path('.env').read_text().splitlines() if '=' in line and not line.startswith('#'))
run=secrets.token_hex(4)
web='carteira-https-web-'+run;proxy='carteira-https-proxy-'+run
network='carteira-br_internal'
environment={**os.environ,'DOCKER_CONFIG':'/tmp/carteira-docker-config','PROXY_SHARED_SECRET':settings['PROXY_SHARED_SECRET']}
containers=[]
def command(args,**kwargs):return subprocess.run(args,env=environment,check=True,capture_output=True,text=True,**kwargs)
with tempfile.TemporaryDirectory(prefix='carteira-tls-') as temporary:
    root=Path(temporary)
    source=Path('deploy/Caddyfile').read_text().replace('web:3000',web+':3000').replace('{$APP_DOMAIN}','localhost').replace('{$CADDY_EMAIL}','admin@example.test')
    # Localhost uses Caddy's internal CA, without contacting any ACME provider.
    source=source.replace('localhost {','localhost {\n    tls internal')
    config=root/'Caddyfile';config.write_text(source)
    try:
        command(['docker','run','-d','--name',web,'--label','carteira.br.verification=true','--network',network,'-e','API_INTERNAL_URL=http://api:8000','-e','APP_ORIGIN=https://localhost:3443','-e','PROXY_SHARED_SECRET','carteira-br-web'])
        containers.append(web)
        command(['docker','run','-d','--name',proxy,'--label','carteira.br.verification=true','--network',network,'-p','127.0.0.1:3443:443','-v',str(config)+':/etc/caddy/Caddyfile:ro','caddy:2-alpine'])
        containers.append(proxy)
        certificate=root/'ca.crt'
        for attempt in range(60):
            result=subprocess.run(['docker','cp',proxy+':/data/caddy/pki/authorities/local/root.crt',str(certificate)],env=environment,capture_output=True)
            if result.returncode==0:break
            time.sleep(.5)
        else:raise RuntimeError('Local HTTPS certificate was not generated')
        context=ssl.create_default_context(cafile=str(certificate))
        for attempt in range(60):
            try:
                with httpx.Client(verify=context,timeout=2) as client:
                    response=client.get('https://localhost:3443/')
                    if response.status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.5)
        else:raise RuntimeError('Local HTTPS site did not become ready')
        with httpx.Client(base_url='https://localhost:3443',verify=context,auth=(settings.get('APP_USER','admin'),settings['APP_PASSWORD']),timeout=30) as client:
            assert client.get('/api/v1/portfolio',auth=('admin','wrong')).status_code==401
            response=client.get('/api/v1/portfolio')
            assert response.status_code==200,response.text
            assert response.headers['strict-transport-security']=='max-age=31536000'
            assert client.post('/api/v1/positions',json={},headers={'Origin':'https://localhost:3443'}).status_code==422
            assert client.post('/api/v1/positions',json={},headers={'Origin':'https://other.example'}).status_code==403
            assert client.post('/api/v1/positions',content='x'*70000,headers={'Origin':'https://localhost:3443'}).status_code==413
        print('PASS: verified TLS certificate, HTTPS login/API, HSTS, same-origin changes and 64 KB body limit')
    finally:
        for name in reversed(containers):subprocess.run(['docker','rm','-f',name],env=environment,capture_output=True)
        print('Ephemeral HTTPS verification containers removed')
