"""Guards for the startup/latency optimisations (see wattly/parsing/mupdf.py)."""

from __future__ import annotations

import re
import subprocess
import sys

from wattly.desktop.update_ui import UpdaterApi


def test_static_assets_are_fingerprinted_and_cacheable(client):
    html = client.get("/").get_data(as_text=True)
    urls = re.findall(r'(/static/[^"\']+\?v=[^"\']+)', html)
    assert any("css/main.css?v=" in u for u in urls)
    assert any("vendor/chart.umd.min.js?v=" in u for u in urls)

    resp = client.get(urls[0])
    assert resp.status_code == 200
    assert "max-age=" in resp.headers["Cache-Control"]
    assert "no-cache" not in resp.headers["Cache-Control"]


def test_ocr_probe_does_not_import_pymupdf():
    """ocr_available() runs on every Settings view; loading libmupdf costs ~0.5 s."""
    code = (
        "import sys\n"
        "from wattly.parsing.ocr_engine import ocr_available\n"
        "ocr_available()\n"
        "assert 'pymupdf' not in sys.modules and 'fitz' not in sys.modules, 'imported'\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_js_api_exposes_only_methods():
    """pywebview recursively walks public attributes of js_api — keep the
    GTK window (and anything else heavy) private."""
    api = UpdaterApi()
    public_data = [n for n in dir(api)
                   if not n.startswith("_") and not callable(getattr(api, n))]
    assert public_data == []
