import fitz

def extract_text(path):
    """Extract text from a text-based PDF. OCR for scanned PDFs is not included."""
    doc = fitz.open(path)
    try:
        pages = []
        for page in doc:
            pages.append(page.get_text("text"))
        text = "\n".join(pages).strip()
        if not text:
            raise ValueError("No selectable text found in PDF")
        return text
    finally:
        doc.close()
