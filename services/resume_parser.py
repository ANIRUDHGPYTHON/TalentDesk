from pathlib import Path
import fitz
from docx import Document

def extract_text(path):
    """PDF, DOCX and images. Scans and images need Tesseract OCR installed."""
    suffix = Path(path).suffix.lower()
    if suffix == ".docx":
        d = Document(path)
        lines = [p.text for p in d.paragraphs]
        lines += [cell.text for t in d.tables for row in t.rows for cell in row.cells]
        text = "\n".join(lines).strip()
    else:
        doc = fitz.open(path)
        if suffix != ".pdf":
            doc = fitz.open("pdf", doc.convert_to_pdf())
        pages = []
        for number, page in enumerate(doc, 1):
            part = page.get_text("text").strip()
            if not part and number <= 10:
                part = page.get_text(textpage=page.get_textpage_ocr(full=True, dpi=200)).strip()
            pages.append(f"[Page {number}]\n{part}" if part else "")
        text = "\n".join(pages).strip()
    if not text:
        raise ValueError("No readable text found")
    return text
