"""PDF-intag: nedladdning, validering, textextraktion.
Regel: ladda ner direkt – Metas bilagslänkar upphör att gälla.
Inskannade PDF:er (ingen text) markeras som OCR-behov, aldrig som säker text."""
from pathlib import Path

import pymupdf  # PyMuPDF (fitz är deprecated)
import httpx

import config

MAX_BYTES = config.MAX_PDF_MB * 1024 * 1024


class PdfError(ValueError):
    pass


def download_pdf(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=30) as r:
        r.raise_for_status()
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    dest.unlink(missing_ok=True)
                    raise PdfError(f"PDF för stor (max {config.MAX_PDF_MB} MB)")
                f.write(chunk)
    with open(dest, "rb") as fh:
        header_ok = fh.read(4) == b"%PDF"
    if not header_ok:
        raise PdfError("Filen är inte en PDF")
    return dest


def extract_text(path: Path) -> dict:
    """Returnera text per sida + flagga om text saknas (inskannad PDF)."""
    doc = pymupdf.open(path)
    if len(doc) > config.MAX_PDF_PAGES:
        raise PdfError(f"PDF har för många sidor (max {config.MAX_PDF_PAGES})")
    pages = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text().strip()
        pages.append({"page": i, "text": text})
    total = sum(len(p["text"]) for p in pages)
    return {
        "pages": pages,
        "page_count": len(doc),
        "char_count": total,
        # Ingen text alls = troligen inskannad bild-PDF. Kräv OCR / ny fil, gissa aldrig.
        "needs_ocr": total < 50,
        "text": "\n\n".join(f"--- Sida {p['page']} ---\n{p['text']}" for p in pages),
    }


def download_image(url: str, dest: Path) -> Path:
    """Ladda ner en bildbilaga (foto/skärmbild av offerten). Validerar
    bildhuvudet – filen körs aldrig, den bara läses som bild."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=30) as r:
        r.raise_for_status()
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    dest.unlink(missing_ok=True)
                    raise PdfError(f"Bild för stor (max {config.MAX_PDF_MB} MB)")
                f.write(chunk)
    with open(dest, "rb") as fh:
        head = fh.read(16)
    ok = (head.startswith(b"\xff\xd8") or head.startswith(b"\x89PNG")
          or head.startswith(b"GIF8")
          or (head.startswith(b"RIFF") and head[8:12] == b"WEBP"))
    if not ok:
        dest.unlink(missing_ok=True)
        raise PdfError("Bilagan är inte en bild (JPEG/PNG/WebP/GIF)")
    return dest


def render_pdf_pages(path: Path, out_dir: Path, prefix: str, max_pages: int = 10) -> list[Path]:
    """Rendera PDF-sidor till PNG. Används för inskannade PDF:er utan text,
    så att bildanalysen kan läsa dem i stället för att ge upp."""
    doc = pymupdf.open(path)
    out = []
    for i, page in enumerate(doc, start=1):
        if i > max_pages:
            break
        pix = page.get_pixmap(dpi=150)
        dest = out_dir / f"{prefix}-sida{i}.png"
        pix.save(dest)
        out.append(dest)
    return out
