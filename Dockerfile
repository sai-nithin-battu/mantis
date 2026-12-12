FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1

WORKDIR /app

RUN useradd --create-home --shell /usr/sbin/nologin --uid 10001 mantis

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY sample_docs ./sample_docs

RUN chown -R mantis:mantis /app

USER mantis

EXPOSE 8000

# Render injects PORT. The default platform port is 10000. An unset PORT
# keeps the original local image on 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
