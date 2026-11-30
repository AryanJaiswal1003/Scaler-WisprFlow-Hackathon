import pytest
from test_api import client

from app.pdf_export import PDFTextIntegrityError, UnsupportedPDFText, chromium_executable, render_dossier_pdf
from fixture_data import draft_json, map_point

pytestmark = pytest.mark.skipif(chromium_executable() is None, reason="Chromium is required for PDF rendering")


def test_pdf_preserves_mixed_scripts_and_paginates():
    import pypdfium2
    import unicodedata
    sample = "Road repair\nसड़क की मरम्मत\nರಸ್ತೆ ದುರಸ್ತಿ\nசாலை பழுது\nరోడ్డు మరమ్మత్తు\nറോഡ് നന്നാക്കൽ"
    content = sample + "\n" + ("Synthetic line with reference 12345.\n" * 120) + "Final reference 98765"
    pdf = render_dossier_pdf(content, "synthetic-id", 1, "a" * 64)
    document = pypdfium2.PdfDocument(pdf)
    assert len(document) > 1
    extracted = "\n".join(page.get_textpage().get_text_range() for page in document)
    assert "Road repair" in extracted and "Final reference 98765" in extracted
    compact = lambda text: "".join(c for c in unicodedata.normalize("NFC", text) if not c.isspace())
    assert compact(sample) in compact(extracted)
    for page in document:
        width, height = page.get_size()
        text_page = page.get_textpage()
        for index in range(text_page.count_chars()):
            left, bottom, right, top = text_page.get_charbox(index)
            if (left, bottom, right, top) != (0, 0, 0, 0):
                assert left >= -2 and bottom >= -2 and right <= width + 2 and top <= height + 2
    document.close()


def test_pdf_rejects_unsupported_glyphs():
    with pytest.raises(UnsupportedPDFText):
        render_dossier_pdf("Uncovered emoji 🧪", "synthetic-id", 1, "a" * 64)

def test_pdf_fails_closed_if_text_layer_is_not_recoverable(monkeypatch):
    import app.pdf_export as pdf_export
    class InvalidDocument:
        def __iter__(self): return iter(())
        def close(self): pass
    monkeypatch.setattr(pdf_export.pypdfium2, "PdfDocument", lambda _: InvalidDocument())
    with pytest.raises(PDFTextIntegrityError):
        render_dossier_pdf("Synthetic content", "synthetic-id", 1, "a" * 64)


def test_pdfium_line_end_hyphen_is_checked_as_a_hyphen(monkeypatch):
    import app.pdf_export as pdf_export
    class TextPage:
        def get_text_range(self): return "Synthetic a\ufffeb"
    class Page:
        def get_textpage(self): return TextPage()
    class Document:
        def __iter__(self): return iter((Page(),))
        def close(self): pass
    monkeypatch.setattr(pdf_export.pypdfium2, "PdfDocument", lambda _: Document())
    assert render_dossier_pdf("Synthetic a-b", "synthetic-id", 1, "a" * 64).startswith(b"%PDF")


def test_approved_escalation_downloads_actual_pdf(client):
    from test_api import auth, login
    import pypdfium2
    citizen = auth(client, "pdf-citizen@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Synthetic pothole in test road", "location": "Test ward", **map_point()}).json()
    client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen)
    cid = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "pdf-case"}, json={"draft_id": draft["id"]}).json()["id"]
    task = client.get(f"/api/v1/cases/{cid}", headers=citizen).json()["tasks"][0]
    client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id})
    response = client.post(f"/api/v1/cases/{cid}/official-responses", headers=officer, json={"text": "Synthetic response"}).json()
    client.post(f"/api/v1/cases/{cid}/dispute", headers=citizen, json={"comment": "Issue remains", "assessment_version": response["assessment"]["version"]})
    dossier = client.post(f"/api/v1/cases/{cid}/escalations", headers={**citizen, "Idempotency-Key": "pdf-dossier"}).json()
    client.post(f"/api/v1/escalations/{dossier['id']}/approve", headers=citizen, json={"version": dossier["version"], "content_hash": dossier["content_hash"]})
    download = client.post(f"/api/v1/escalations/{dossier['id']}/export.pdf", headers=citizen)
    assert download.status_code == 200, download.text
    assert download.headers["content-type"] == "application/pdf" and download.headers["cache-control"] == "private, no-store"
    document = pypdfium2.PdfDocument(download.content)
    extracted = "".join(page.get_textpage().get_text_range() for page in document)
    assert "Issueremains" in "".join(extracted.split())
    document.close()
