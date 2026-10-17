"""Package explicit Vite output with deterministic gzip; never deploy anything."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import zipfile

TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'application/javascript',
         '.css': 'text/css', '.woff': 'font/woff', '.woff2': 'font/woff2'}


def package(dist, output):
    dist = Path(dist).resolve()
    output = Path(output).resolve()
    if not (dist / 'index.html').is_file():
        raise ValueError('Expected a Vite dist directory with index.html')
    if output.exists():
        raise FileExistsError('Preserve existing packages; choose a new output path')
    files, metadata = {}, {}
    for path in sorted(dist.rglob('*')):
        if not path.is_file():
            continue
        name = path.relative_to(dist).as_posix()
        if path.is_symlink() or path.suffix not in TYPES or any(part.startswith('.') for part in Path(name).parts):
            raise ValueError('Unapproved static file: ' + name)
        data = path.read_bytes()
        files[name] = data
        metadata[name] = {'content_type': TYPES[path.suffix], 'sha256': hashlib.sha256(data).hexdigest()}
        if path.suffix in ('.html', '.js', '.css') and len(data) >= 1024:
            compressed = gzip.compress(data, mtime=0)
            if len(compressed) < len(data):
                files[name + '.gz'] = compressed
                metadata[name]['gzip_file'] = name + '.gz'
                metadata[name]['gzip_sha256'] = hashlib.sha256(compressed).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED) as archive:
        archive.write(Path(__file__).resolve().parents[1] / 'deployment/static_app.py', 'static_app.py')
        archive.writestr('assets.json', json.dumps(metadata, sort_keys=True))
        for name, data in files.items():
            archive.writestr('static/' + name, data)
    return {'status': 'LOCAL_PACKAGE_NOT_DEPLOYED', 'assets': len(metadata),
            'gzip_assets': sum('gzip_file' in item for item in metadata.values()),
            'zip_sha256': hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(package(args.dist, args.output), indent=2))
