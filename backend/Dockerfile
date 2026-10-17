FROM python:3.12-slim

# Tesseract for OCR, Poppler for scanned PDFs
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Run as a non-root user
RUN useradd --create-home app && mkdir -p /app/secrets && chown -R app /app
USER app

EXPOSE 8000
# Migrate once, before the server starts (so several workers never race to migrate)
ENV AUTO_MIGRATE=0
CMD ["sh", "-c", "python migrate.py && exec uvicorn main:app --host 0.0.0.0 --port 8000"]
