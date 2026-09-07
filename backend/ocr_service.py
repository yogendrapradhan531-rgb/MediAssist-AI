"""
ocr_service.py
---------------
Phase 4 (optional stretch goal): extracts text from an uploaded lab
report so it can be folded into the AI's draft-generation prompt,
instead of a doctor typing lab values in by hand.
"""

import io
from PIL import Image
import pytesseract


def extract_text_from_image_bytes(image_bytes: bytes) -> str:
    image = Image.open(io.BytesIO(image_bytes))
    return pytesseract.image_to_string(image).strip()


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    text = ""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(pdf_bytes))
        text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception:
        text = ""

    if text:
        return text

    try:
        from pdf2image import convert_from_bytes
        pages = convert_from_bytes(pdf_bytes)
        return "\n".join(pytesseract.image_to_string(p) for p in pages).strip()
    except Exception as e:
        return f"[OCR fallback failed: {e}]"


def extract_text(filename: str, file_bytes: bytes) -> str:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return extract_text_from_pdf_bytes(file_bytes)
    if lower.endswith((".png", ".jpg", ".jpeg", ".bmp", ".tiff")):
        return extract_text_from_image_bytes(file_bytes)
    raise ValueError(f"Unsupported file type: {filename}")
