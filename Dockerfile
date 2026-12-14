FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    CONSTITUICAO_ENV=production \
    CONSTITUICAO_DB=/app/instance/cf-stf.sqlite3 \
    PORT=8080

WORKDIR /app

# Instala uv e dependências congeladas + gunicorn para produção WSGI
RUN pip install --no-cache-dir uv gunicorn

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .

# Copia banco inicial compilado (caso presente no contexto de build) e entrypoint
RUN mkdir -p /app/instance
COPY instance/ /app/instance/
COPY scripts/entrypoint_cloudrun.sh /app/entrypoint_cloudrun.sh
RUN chmod +x /app/entrypoint_cloudrun.sh \
    && useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8080

ENTRYPOINT ["/app/entrypoint_cloudrun.sh"]
