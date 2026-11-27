"""
ocr_service.py
---------------
Phase 4: extracts text from an uploaded lab report (photo, scan or PDF)
so it can be folded into the AI's draft-generation prompt, instead of a
doctor typing lab values in by hand. A doctor still verifies the extracted
text against the original file before relying on it.

OCR engine: Tesseract, called through PyTesseract.

Optional environment variables (handy on Windows if the tools aren't on PATH):
  TESSERACT_CMD  full path to tesseract.exe, e.g. C:\\Program Files\\Tesseract-OCR\\tesseract.exe
  POPPLER_PATH   folder containing pdftoppm.exe (only needed for scanned PDFs)
"""

import io
import os
from concurrent.futures import ThreadPoolExecutor

import pytesseract
from PIL import Image, ImageChops, ImageFilter, ImageOps, UnidentifiedImageError

if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")

# Refuse absurdly large images (protects the server from "decompression bomb" files).
Image.MAX_IMAGE_PIXELS = 60_000_000
MAX_PDF_PAGES = 20
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
TESSERACT_CONFIG = os.getenv("TESSERACT_CONFIG", "--psm 6").strip()
_MIN_OCR_WIDTH = 1500
_MAX_OCR_DIM = 2800
_NOISE_PIXEL_DIFF = 30
_NOISE_RATIO_THRESHOLD = 0.018


class OCRUnavailableError(RuntimeError):
    """Raised when a required OCR tool (Tesseract / Poppler) isn't installed on the server."""


_TESSERACT_MISSING = (
    "Tesseract OCR is not installed on the server (or not on PATH). "
    "Install it, or set TESSERACT_CMD to the full path of tesseract.exe."
)


def _denoise_if_noisy(image: Image.Image) -> Image.Image:
    """Apply a 3x3 median filter only when impulse/speckle noise is detected."""
    if image.width < 3 or image.height < 3:
        return image
    median = image.filter(ImageFilter.MedianFilter(3))
    diff = ImageChops.difference(image, median)
    noisy_pixels = sum(diff.histogram()[_NOISE_PIXEL_DIFF + 1 :])
    if noisy_pixels / (image.width * image.height) > _NOISE_RATIO_THRESHOLD:
        return median
    return image


def _prepare(image: Image.Image, *, skip_exif: bool = False) -> Image.Image:
    """Adaptive clean-up for phone photos, noisy scans, and multi-megapixel images."""
    if not skip_exif:
        image = ImageOps.exif_transpose(image)  # respect the phone's rotation flag
    if image.mode != "L":
        image = image.convert("L")  # grayscale
    image = _denoise_if_noisy(image)
    if image.width < _MIN_OCR_WIDTH:  # small photos: upscale so text is big enough
        factor = _MIN_OCR_WIDTH / image.width
        image = image.resize((int(image.width * factor), int(image.height * factor)), Image.LANCZOS)
    elif max(image.width, image.height) > _MAX_OCR_DIM:  # huge phone photos: cap size so OCR stays fast
        scale = _MAX_OCR_DIM / max(image.width, image.height)
        image = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.LANCZOS)
    return ImageOps.autocontrast(image)


def _ocr(image: Image.Image, *, skip_exif: bool = False) -> str:
    try:
        prepared = _prepare(image, skip_exif=skip_exif)
        if TESSERACT_CONFIG:
            return pytesseract.image_to_string(prepared, config=TESSERACT_CONFIG).strip()
        return pytesseract.image_to_string(prepared).strip()
    except pytesseract.TesseractNotFoundError:
        raise OCRUnavailableError(_TESSERACT_MISSING)


def _ocr_pages(pages: list[Image.Image], *, skip_exif: bool = False) -> str:
    if not pages:
        return ""
    if len(pages) == 1:
        return _ocr(pages[0], skip_exif=skip_exif)
    workers = min(4, len(pages), os.cpu_count() or 2)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        texts = list(pool.map(lambda p: _ocr(p, skip_exif=skip_exif), pages))
    return "\n\n".join(t for t in texts if t).strip()


def extract_text_from_image_bytes(image_bytes: bytes) -> str:
    try:
        image = Image.open(io.BytesIO(image_bytes))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("The file is not a readable image (or it is too large).")

    frames = min(getattr(image, "n_frames", 1), MAX_PDF_PAGES)
    if frames <= 1:
        return _ocr(image)

    # Multi-page TIFFs (common from scanners): extract frames then OCR in parallel.
    pages = []
    for i in range(frames):
        image.seek(i)
        pages.append(image.copy())
    return _ocr_pages(pages)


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

    # 2) Scanned PDFs (just pictures of pages): render each page in grayscale and OCR in parallel. Needs Poppler.
    from pdf2image import convert_from_bytes
    from pdf2image.exceptions import PDFInfoNotInstalledError, PDFPageCountError, PDFSyntaxError

    try:
        pages = convert_from_bytes(
            pdf_bytes,
            dpi=300,
            last_page=MAX_PDF_PAGES,
            grayscale=True,
            thread_count=min(4, os.cpu_count() or 2),
            poppler_path=os.getenv("POPPLER_PATH") or None,
        )
    except PDFInfoNotInstalledError:
        raise OCRUnavailableError(
            "This PDF is a scanned image. Reading it needs Poppler installed on the server "
            "(or upload a photo/screenshot of the report instead)."
        )
    except (PDFPageCountError, PDFSyntaxError):
        raise ValueError("The PDF could not be opened (it may be damaged or password-protected).")
    return _ocr_pages(pages, skip_exif=True)


def extract_text(filename: str, file_bytes: bytes) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        return extract_text_from_pdf_bytes(file_bytes)
    if lower.endswith(IMAGE_EXTENSIONS):
        return extract_text_from_image_bytes(file_bytes)
    raise ValueError("Unsupported file type. Please upload a PDF or an image (PNG, JPG, TIFF, WEBP).")
