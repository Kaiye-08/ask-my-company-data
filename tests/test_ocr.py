import io
import types

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from PIL import Image

from test_api import client, login, pdf, upload  # noqa: F401  (also sets up the environment)

import rag


def scan(pages=1):
    """A PDF whose pages are pictures, with no text layer."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i in range(pages):
        c.drawImage(ImageReader(Image.new("RGB", (20, 20), (i, 0, 0))), 50, 50)
        c.showPage()
    c.save()
    return buf.getvalue()


def fake_reply(text):
    rag._client.models.generate_content = lambda **kw: types.SimpleNamespace(text=text)


def test_scanned_page_is_read_and_indexed(client):  # noqa: F811
    fake_reply("Warranty is 2 years")
    h = login(client, "asha")
    assert upload(client, h, scan()).status_code == 201
    fake_reply("2 years [1]")
    r = client.post("/ask", headers=h, json={"question": "warranty?"}).json()
    assert r["sources"][0]["text"] == "Warranty is 2 years"


def test_blank_scan_and_too_many_pages_are_rejected(client):  # noqa: F811
    h = login(client, "asha")
    fake_reply("NONE")
    assert upload(client, h, scan()).status_code == 400
    assert upload(client, h, scan(rag.MAX_SCANNED_PAGES + 1)).status_code == 413
    assert client.get("/documents", headers=h).json() == []


def test_text_pdfs_do_not_use_ocr():
    assert rag.extract(io.BytesIO(pdf("hello")))[0][2] is None
