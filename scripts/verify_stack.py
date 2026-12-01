"""Smoke test for an empty local installation; temporary position is removed."""
from decimal import Decimal
from pathlib import Path
import httpx

settings = dict(line.split('=', 1) for line in Path('.env').read_text().splitlines() if '=' in line and not line.startswith('#'))
with httpx.Client(base_url='http://localhost:3000', auth=(settings.get('APP_USER', 'admin'), settings['APP_PASSWORD']), headers={'Origin': 'http://localhost:3000'}, timeout=20) as client:
    assert client.get('/').status_code == 200
    assert client.get('/api/v1/portfolio', auth=('admin', 'invalid')).status_code == 401
    assert not client.get('/api/v1/portfolio').json()['positions'], 'Use only an empty verification portfolio'
    created = client.post('/api/v1/positions', json={'ticker':'PETR4','quantity':'100','average_price':'32.50'})
    assert created.status_code == 201, (created.status_code, created.text)
    position_id = created.json()['id']
    try:
        summary = client.get('/api/v1/portfolio').json()
        assert isinstance(summary['invested'], str)
        assert Decimal(summary['invested']) == Decimal('3250')
        if summary['positions'][0]['price'] is None:
            assert summary['market_value'] is None
        else:
            assert Decimal(summary['market_value']) == Decimal(summary['positions'][0]['price']) * 100
        assert client.patch(f'/api/v1/positions/{position_id}', json={'quantity':'50'}).status_code == 200
        assert client.post('/api/v1/positions', json={'ticker':'VALE3','quantity':'1','average_price':'1'}, headers={'Origin':'https://other.example'}).status_code == 403
        print('PASS: web, authentication, PostgreSQL CRUD, decimal valuation, origin protection')
    finally:
        assert client.delete(f'/api/v1/positions/{position_id}').status_code == 204
