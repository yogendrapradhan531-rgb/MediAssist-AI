"""
ocr_service.py
---------------
Phase 4: extracts text from an uploaded lab report (photo, scan or PDF)
so it can be folded into the AI's draft-generation prompt, instead of a
doctor typing lab values in by hand.

Optional environment variables (handy on Windows if the tools aren't on PATH):
  TESSERACT_CMD  full path to tesseract.exe, e.g. C:\\Program Files\\Tesseract-OCR\\tesseract.exe
  POPPLER_PATH   folder containing pdftoppm.exe (only needed for scanned PDFs)
"""

import io
import os

import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")

# Refuse absurdly large images (protects the server from "decompression bomb" files).
Image.MAX_IMAGE_PIXELS = 60_000_000
MAX_PDF_PAGES = 20
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")


class OCRUnavailableError(RuntimeError):
    """Raised when a required OCR tool (Tesseract / Poppler) isn't installed on the server."""


_TESSERACT_MISSING = (
    "Tesseract OCR is not installed on the server (or not on PATH). "
    "Install it, or set TESSERACT_CMD to the full path of tesseract.exe."
)


def _prepare(image: Image.Image) -> Image.Image:
    """Light clean-up that noticeably helps with phone photos of reports."""
    image = ImageOps.exif_transpose(image)  # respect the phone's rotation flag
    image = image.convert("L")              # grayscale
    if image.width < 1500:                  # small photos: upscale so text is big enough
        factor = 1500 / image.width
        image = image.resize((int(image.width * factor), int(image.height * factor)), Image.LANCZOS)
    return ImageOps.autocontrast(image)


def _ocr(image: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(_prepare(image)).strip()
    except pytesseract.TesseractNotFoundError:
        raise OCRUnavailableError(_TESSERACT_MISSING)


def extract_text_from_image_bytes(image_bytes: bytes) -> str:
    try:
        image = Image.open(io.BytesIO(image_bytes))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("The file is not a readable image (or it is too large).")

    # Multi-page TIFFs (common from scanners): read every page.
    pages = []
    for i in range(min(getattr(image, "n_frames", 1), MAX_PDF_PAGES)):
        image.seek(i)
        pages.append(_ocr(image.copy()))
    return "\n\n".join(p for p in pages if p).strip()


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    # 1) PDFs with real text (e.g. downloaded from a lab's website): read the text directly.
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES]).strip()
    except Exception:
        text = ""
    if len(text) >= 20:
        return text

    # 2) Scanned PDFs (just pictures of pages): render each page and OCR it. Needs Poppler.
    from pdf2image import convert_from_bytes
    from pdf2image.exceptions import PDFInfoNotInstalledError, PDFPageCountError, PDFSyntaxError

    try:
        pages = convert_from_bytes(
            pdf_bytes, dpi=300, last_page=MAX_PDF_PAGES, poppler_path=os.getenv("POPPLER_PATH") or None
        )
    except PDFInfoNotInstalledError:
        raise OCRUnavailableError(
            "This PDF is a scanned image. Reading it needs Poppler installed on the server "
            "(or upload a photo/screenshot of the report instead)."
        )
    except (PDFPageCountError, PDFSyntaxError):
        raise ValueError("The PDF could not be opened (it may be damaged or password-protected).")
    return "\n\n".join(t for t in (_ocr(p) for p in pages) if t).strip()


def extract_text(filename: str, file_bytes: bytes) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        return extract_text_from_pdf_bytes(file_bytes)
    if lower.endswith(IMAGE_EXTENSIONS):
        return extract_text_from_image_bytes(file_bytes)
    raise ValueError("Unsupported file type. Please upload a PDF or an image (PNG, JPG, TIFF, WEBP).")
