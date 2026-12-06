FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN useradd --create-home --shell /usr/sbin/nologin --uid 10001 mantis

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY sample_docs ./sample_docs

RUN chown -R mantis:mantis /app

USER mantis

EXPOSE 8000

# The launcher defaults to 127.0.0.1. Docker port publishing cannot reach that
# address. Local mode refuses any other bind. Authenticated network mode may
# set MANTIS_BIND=0.0.0.0 so the host can publish 127.0.0.1:8000:8000.
CMD ["python", "-m", "app.serve"]
