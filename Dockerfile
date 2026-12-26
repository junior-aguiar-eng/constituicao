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
RUN uv export --locked --no-dev --no-emit-project --format requirements.txt -o /tmp/requirements.txt \
    && uv pip install --system --no-cache --no-deps --require-hashes -r /tmp/requirements.txt \
    && uv pip install --system --no-cache --no-deps . \
    && rm -f /tmp/requirements.txt

# Diretório gravável para o snapshot SQLite (restaurado do GCS no Cloud Run ou montado via volume)
COPY scripts/entrypoint_cloudrun.sh /app/entrypoint_cloudrun.sh
COPY scripts/executar_vigilancia_cloud.sh /app/executar_vigilancia_cloud.sh
RUN mkdir -p /app/instance \
    && chmod +x /app/entrypoint_cloudrun.sh /app/executar_vigilancia_cloud.sh \
    && useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8080

ENTRYPOINT ["/app/entrypoint_cloudrun.sh"]
