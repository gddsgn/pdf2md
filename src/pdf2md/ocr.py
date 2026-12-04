"""OCR de páginas sem camada de texto (opcional: pip install pdf2md[ocr] + Tesseract)."""

from __future__ import annotations

import shutil


def available() -> bool:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


def ocr_page(pdf_path: str, page_index: int, lang: str = "por+eng", scale: float = 3.0) -> str:
    import pypdfium2 as pdfium
    import pytesseract

    pdf = pdfium.PdfDocument(pdf_path)
    try:
        image = pdf[page_index].render(scale=scale).to_pil()
        return pytesseract.image_to_string(image, lang=lang)
    finally:
        pdf.close()
