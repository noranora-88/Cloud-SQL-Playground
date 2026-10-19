import argparse
import hashlib
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit


def verify(base_url, manifest):
    parsed = urlsplit(base_url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
        raise ValueError('Supply an HTTPS origin without credentials, query or path')
    rows = []
    for name, item in manifest.items():
        if name.startswith('/') or '..' in name.split('/') or ':' in name or '\\' in name:
            raise ValueError('Invalid manifest asset path')
        for compressed in (False, True):
            request = urllib.request.Request(base_url.rstrip('/') + '/' + name, headers={'Accept-Encoding': 'gzip' if compressed else 'identity'})
            with urllib.request.urlopen(request, timeout=25) as response:
                gzip_used = compressed and 'gzip_file' in item
                expected = item['gzip_sha256'] if gzip_used else item['sha256']
                assert response.status == 200 and hashlib.sha256(response.read()).hexdigest() == expected
                assert (response.headers.get('Content-Encoding') == 'gzip') == gzip_used
                assert response.headers.get('X-Content-Type-Options') == 'nosniff'
                assert response.headers.get('Content-Type', '').split(';')[0] == item['content_type'].split(';')[0]
                rows.append({'path': name, 'gzip': gzip_used, 'pass': True})
    for route in ('/', '/login', '/history', '/share/release-route-check'):
        request = urllib.request.Request(base_url.rstrip('/') + route, headers={'Accept-Encoding': 'identity'})
        with urllib.request.urlopen(request, timeout=25) as response:
            assert hashlib.sha256(response.read()).hexdigest() == manifest['index.html']['sha256']
            assert response.headers.get('Cache-Control') == 'no-cache'
            rows.append({'path': route, 'pass': True})
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    options = parser.parse_args()
    try:
        checks = verify(options.base_url, json.loads(options.manifest.read_text(encoding='utf-8')))
        print(json.dumps({'passed': True, 'total': len(checks), 'checks': checks}))
    except Exception as error:
        print(json.dumps({'passed': False, 'error_type': type(error).__name__, 'details': 'Raw response and target omitted'}))
        raise SystemExit(1)
