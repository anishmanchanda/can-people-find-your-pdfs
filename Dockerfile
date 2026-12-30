FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY zero_results zero_results
RUN useradd app
USER app
CMD ["sh", "-c", "python -m zero_results serve --port ${PORT:-8000}"]
