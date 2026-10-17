"""Serve allowlisted, precompressed static assets; no AWS SDK or credentials."""
import base64
import json
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / 'assets.json').read_text(encoding='utf-8'))
FILES = {name: (ROOT / 'static' / name).read_bytes() for name in MANIFEST}
GZIP_FILES = {name: (ROOT / 'static' / item['gzip_file']).read_bytes()
              for name, item in MANIFEST.items() if 'gzip_file' in item}


def accepts_gzip(headers):
    """Honor explicit gzip;q=0 even when a wildcard permits other encodings."""
    value = next((str(v) for k, v in (headers or {}).items()
                  if k.lower() == 'accept-encoding'), '')
    qualities = {}
    for item in value.split(','):
        coding, *parameters = item.strip().lower().split(';')
        quality = 1.0
        for parameter in parameters:
            key, _, amount = parameter.strip().partition('=')
            if key == 'q':
                try:
                    quality = float(amount)
                except ValueError:
                    quality = 0
                if not 0 <= quality <= 1:
                    quality = 0
        qualities[coding] = min(quality, qualities.get(coding, 1))
    return qualities.get('gzip', qualities.get('*', 0)) > 0


def handler(event, context):
    method = event.get('requestContext', {}).get('http', {}).get('method', '')
    path = unquote(event.get('rawPath', ''))
    headers = {'X-Content-Type-Options': 'nosniff',
               'Referrer-Policy': 'strict-origin-when-cross-origin'}
    if method not in ('GET', 'HEAD'):
        return {'statusCode': 405, 'headers': dict(headers, Allow='GET, HEAD'), 'body': ''}
    if not path.startswith('/') or '\\' in path or '..' in path.split('/'):
        return {'statusCode': 404, 'headers': headers, 'body': ''}
    name = path[1:]
    if path in ('/', '/login', '/history') or (
            path.startswith('/share/') and len(path.split('/')) == 3 and path.split('/')[-1]):
        name = 'index.html'
    if name not in FILES:
        return {'statusCode': 404, 'headers': headers, 'body': ''}
    data = FILES[name]
    headers.update({'Content-Type': MANIFEST[name]['content_type'],
                    'Cache-Control': 'no-cache' if name == 'index.html' else 'public, max-age=3600',
                    'Vary': 'Accept-Encoding'})
    if name in GZIP_FILES and accepts_gzip(event.get('headers')):
        data = GZIP_FILES[name]
        headers['Content-Encoding'] = 'gzip'
    return {'statusCode': 200, 'headers': headers, 'isBase64Encoded': True,
            'body': '' if method == 'HEAD' else base64.b64encode(data).decode('ascii')}
