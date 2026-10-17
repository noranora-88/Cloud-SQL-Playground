"""Local static package contract: no AWS, network or private fixture files."""
import base64
import gzip
import importlib.util
import tempfile
import unittest
from pathlib import Path
import zipfile

FRONTEND = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StaticPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='static-contract-', dir=FRONTEND / 'tests')
        cls.root = Path(cls.temp.name)
        assert cls.root.resolve().is_relative_to(FRONTEND.resolve())
        cls.dist = cls.root / 'dist'
        (cls.dist / 'assets').mkdir(parents=True)
        cls.original = ('const sql = "ข้อมูลจำลอง";\n' * 200).encode()
        (cls.dist / 'index.html').write_text('<main>SQL</main>', encoding='utf-8')
        (cls.dist / 'assets/editor.js').write_bytes(cls.original)
        (cls.dist / 'assets/font.woff2').write_bytes(b'font')
        cls.builder = load('static_builder', FRONTEND / 'scripts/package-static.py')
        cls.archive = cls.root / 'package.zip'
        cls.builder.package(cls.dist, cls.archive)
        cls.unpack = cls.root / 'unpack'
        with zipfile.ZipFile(cls.archive) as archive:
            assert archive.testzip() is None
            archive.extractall(cls.unpack)
        cls.app = load('static_runtime', cls.unpack / 'static_app.py')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def call(self, path='/assets/editor.js', encoding=None, method='GET'):
        return self.app.handler({'rawPath': path, 'headers': {'Accept-Encoding': encoding} if encoding else {},
                                 'requestContext': {'http': {'method': method}}}, None)

    def test_identity_preserves_bytes(self):
        response = self.call()
        self.assertEqual(base64.b64decode(response['body']), self.original)
        self.assertNotIn('Content-Encoding', response['headers'])
        self.assertEqual(response['headers']['Vary'], 'Accept-Encoding')

    def test_gzip_roundtrip_and_smaller_payload(self):
        response = self.call(encoding='br, GZip; q=1')
        compressed = base64.b64decode(response['body'])
        self.assertEqual(response['headers']['Content-Encoding'], 'gzip')
        self.assertEqual(gzip.decompress(compressed), self.original)
        self.assertLess(len(compressed), len(self.original))

    def test_explicit_refusal_and_invalid_quality(self):
        for encoding in ['gzip;q=0, *;q=1', 'gzip;q=bogus', 'gzip;q=nan', 'gzip;q=2', 'br', 'gzip;q=1,gzip;q=0']:
            with self.subTest(encoding=encoding):
                self.assertNotIn('Content-Encoding', self.call(encoding=encoding)['headers'])

    def test_wildcard_and_mixed_case_header(self):
        self.assertEqual(self.call(encoding='*;q=0.5')['headers']['Content-Encoding'], 'gzip')
        self.assertTrue(self.app.accepts_gzip({'aCcEpT-EnCoDiNg': 'gzip'}))

    def test_head_has_no_body_and_keeps_encoding(self):
        response = self.call(encoding='gzip', method='HEAD')
        self.assertEqual(response['body'], '')
        self.assertEqual(response['headers']['Content-Encoding'], 'gzip')

    def test_routes_and_small_or_binary_assets(self):
        for path in ['/', '/login', '/history', '/share/demo']:
            response = self.call(path, 'gzip')
            self.assertEqual(base64.b64decode(response['body']), b'<main>SQL</main>')
        self.assertNotIn('Content-Encoding', self.call('/assets/font.woff2', 'gzip')['headers'])

    def test_private_paths_and_sidecars_not_exposed(self):
        for path in ['/assets/editor.js.gz', '/static_app.py', '/assets.json', '/.env', '/%2e%2e/assets.json', '/assets/../static_app.py', '/api/query']:
            self.assertEqual(self.call(path)['statusCode'], 404)
        self.assertEqual(self.call(method='POST')['statusCode'], 405)

    def test_existing_package_is_preserved(self):
        original = self.archive.read_bytes()
        with self.assertRaises(FileExistsError):
            self.builder.package(self.dist, self.archive)
        self.assertEqual(self.archive.read_bytes(), original)

    def test_private_build_file_rejected(self):
        (self.dist / '.env').write_text('fixture only', encoding='utf-8')
        try:
            with self.assertRaises(ValueError):
                self.builder.package(self.dist, self.root / 'rejected.zip')
        finally:
            (self.dist / '.env').unlink()


if __name__ == '__main__':
    unittest.main()
