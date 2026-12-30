FROM python:3.12-slim
WORKDIR /app
ENV PIP_DEFAULT_TIMEOUT=120 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 -r requirements.txt

COPY *.py ./
COPY static ./static

RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
# Hosts such as Render set PORT; locally it is 8000.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
