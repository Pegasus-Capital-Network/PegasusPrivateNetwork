"""Verify the exact PR commit and all media over HTTP without submitting leads.

Serves the freshly built local `dist/` directory (self-hosted workflow, no
Netlify dependency) unless PREVIEW_BASE_URL is explicitly provided.
"""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
from verify_site import CONTRACT, ROOT, Page, validate_html
import hashlib
import json
import os
import sys

number, commit = sys.argv[1:3]
assert number.isdigit() and len(commit) == 40


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


server = None
base = os.environ.get('PREVIEW_BASE_URL', '').strip()
if base:
    if not base.endswith('/'):
        base += '/'
else:
    dist = ROOT / 'dist'
    assert dist.is_dir(), 'dist/ not found; run python3 scripts/build_site.py first'
    handler = partial(QuietHandler, directory=str(dist))
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    port = server.server_address[1]
    Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{port}/'


def get(path):
    req = Request(base + path, headers={'Cache-Control': 'no-cache', 'User-Agent': 'Pegasus-preview-verification'})
    with urlopen(req, timeout=20) as response:
        assert response.status == 200
        return response.read()


try:
    html = get('').decode()
    page = Page(html)
    assert any(
        t == 'meta' and a.get('name') == 'ppn-commit' and a.get('content') == commit
        for t, a in page.tags
    ), f'Served preview commit mismatch; expected {commit}'
    validate_html(html, served=True)

    def check(item):
        path, expected = item
        assert hashlib.sha256(get(path)).hexdigest() == expected, f'Preview binary mismatch: {path}'
        return path

    with ThreadPoolExecutor(max_workers=6) as pool:
        paths = list(pool.map(check, CONTRACT['assets'].items()))
    for path in ('styles.css', 'script.js'):
        assert get(path), f'Empty asset: {path}'
    print(json.dumps({'preview': base, 'commit': commit, 'media_verified': len(paths), 'form': 'request-access; no test lead sent'}, indent=2))
finally:
    if server is not None:
        server.shutdown()
        server.server_close()
