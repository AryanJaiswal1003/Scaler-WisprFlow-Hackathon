"""Generate a PDF with Chromium's text shaping and embedded Noto fonts."""
import base64
import logging
import os
import shutil
import subprocess
import tempfile
import unicodedata
from functools import lru_cache
from html import escape
from pathlib import Path
from threading import RLock

from fontTools.ttLib import TTFont
import pypdfium2

FONT_DIRECTORY = Path(__file__).parent / "fonts"
FAMILIES = ("NotoSans", "NotoSansDevanagari", "NotoSansKannada", "NotoSansTamil", "NotoSansTelugu", "NotoSansMalayalam")
_pdfium_lock = RLock()
logger = logging.getLogger("nagarsuno.pdf")


class UnsupportedPDFText(ValueError):
    pass


class PDFRendererUnavailable(RuntimeError):
    pass


class PDFTextIntegrityError(ValueError):
    pass


def _browser_works(path: str) -> bool:
    try:
        probe = subprocess.run([path, "--version"], capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


@lru_cache(maxsize=1)
def chromium_executable() -> str | None:
    configured = os.getenv("NAGARSUNO_CHROMIUM_PATH")
    if configured:
        candidate = str(Path(configured))
        if Path(candidate).is_file() and _browser_works(candidate):
            return candidate
        return None

    if os.name == "nt":
        names = ("chrome", "msedge", "chromium", "chromium-browser", "google-chrome")
    else:
        # GitHub Actions Ubuntu runners often have a working google-chrome on PATH,
        # while chromium/chromium-browser may resolve to a non-functional wrapper.
        names = ("google-chrome", "chrome", "chromium", "chromium-browser", "msedge")

    for name in names:
        path = shutil.which(name)
        if path and _browser_works(path):
            return path

    if os.name == "nt":
        for path in (
            Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
        ):
            if path.is_file() and _browser_works(str(path)):
                return str(path)
    return None


def _sanitize_renderer_stderr(value: bytes, *, temp_root: Path | None = None) -> str:
    text = value.decode("utf-8", errors="replace")
    if temp_root is not None:
        text = text.replace(str(temp_root), "<tempdir>")
    # Avoid flooding logs; keep the tail which usually contains the root cause.
    limit = 4000
    return text[-limit:]


@lru_cache(maxsize=1)
def font_assets():
    coverage = set()
    css = []
    for family in FAMILIES:
        path = FONT_DIRECTORY / f"{family}-Regular.ttf"
        with TTFont(path, lazy=True) as font:
            coverage.update(font.getBestCmap())
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        css.append(f"@font-face{{font-family:'{family}';src:url(data:font/ttf;base64,{encoded}) format('truetype')}}")
    return coverage, "".join(css)


def render_dossier_pdf(content: str, dossier_id: str, version: int, content_hash: str) -> bytes:
    if len(content) > 200000: raise UnsupportedPDFText("Dossier exceeds the PDF size limit")
    browser = chromium_executable()
    if not browser: raise PDFRendererUnavailable("Chromium is not installed or configured")
    try:
        coverage, css = font_assets()
    except (OSError, ValueError) as exc:
        raise PDFRendererUnavailable("PDF font assets are unavailable") from exc
    for char in content:
        if not char.isspace() and char not in "\u200c\u200d" and ord(char) not in coverage:
            raise UnsupportedPDFText(f"Unsupported character U+{ord(char):04X}")
    fonts = ",".join(f"'{family}'" for family in FAMILIES)
    paragraphs = "".join(f"<p>{escape(line)}</p>" if line else '<p class="blank">&nbsp;</p>' for line in content.split("\n"))
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
{css}
@page{{size:A4;margin:18mm}} body{{font-family:{fonts};font-size:10pt;line-height:1.45;color:#17212b}}
h1{{font-size:17pt;margin:0 0 8mm}} .meta{{font-size:8pt;color:#526174;overflow-wrap:anywhere;margin-bottom:8mm}}
.content p{{white-space:pre-wrap;overflow-wrap:anywhere;margin:0}} .blank{{min-height:1em}}
</style></head><body><h1>NagarSuno escalation dossier</h1>
<div class="meta">Dossier: {escape(dossier_id)} | Version: {version} | Approval hash: {escape(content_hash)}</div>
<div class="content">{paragraphs}</div></body></html>"""
    with tempfile.TemporaryDirectory(prefix="nagarsuno-pdf-") as directory:
        root = Path(directory)
        source, target, profile = root / "dossier.html", root / "dossier.pdf", root / "profile"
        source.write_text(html, encoding="utf-8")
        args = [browser, "--headless", "--disable-gpu", "--disable-extensions", "--disable-background-networking", "--no-first-run", "--no-pdf-header-footer", f"--user-data-dir={profile}", f"--print-to-pdf={target}", source.as_uri()]
        if os.name != "nt" and os.getenv("NAGARSUNO_CHROMIUM_DISABLE_DEV_SHM", "").strip() == "1":
            args.insert(2, "--disable-dev-shm-usage")
        if os.name != "nt" and os.getenv("NAGARSUNO_CHROMIUM_NO_SANDBOX", "").strip() == "1":
            args.insert(1, "--no-sandbox")
        elif os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() == 0:
            args.insert(1, "--no-sandbox")
        try:
            result = subprocess.run(args, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PDFRendererUnavailable("PDF renderer failed to start or timed out") from exc
        if result.returncode or not target.is_file():
            logger.warning(
                "Chromium PDF renderer failed (exit_code=%s, pdf_created=%s, browser=%s, stderr_tail=%s)",
                result.returncode,
                target.is_file(),
                Path(browser).name,
                _sanitize_renderer_stderr(result.stderr, temp_root=root),
            )
            raise PDFRendererUnavailable("PDF renderer failed")
        output = target.read_bytes()
        try:
            with _pdfium_lock:
                document = pypdfium2.PdfDocument(output)
                try:
                    extracted = "".join(page.get_textpage().get_text_range() for page in document)
                finally:
                    document.close()
        except Exception as exc:
            raise PDFRendererUnavailable("Generated PDF could not be checked") from exc
        def normalized(value):
            return "".join(char for char in unicodedata.normalize("NFC", value) if not char.isspace())
        # PDFium marks certain line-final hyphens with U+FFFE during extraction.
        if normalized(content) not in normalized(extracted.replace("\ufffe", "-")):
            raise PDFTextIntegrityError("PDF text could not be recovered faithfully")
        return output
