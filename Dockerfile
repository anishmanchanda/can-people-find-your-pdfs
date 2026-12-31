FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hin poppler-utils && rm -rf /var/lib/apt/lists/*
ENV CHECK_WORKERS=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY zero_results zero_results
RUN useradd app
USER app
CMD ["sh", "-c", "python -m zero_results serve --port ${PORT:-8000}"]
