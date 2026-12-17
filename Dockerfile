FROM python:3.13-slim

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts/docker-entrypoint.sh /app/docker-entrypoint.sh

RUN pip install --no-cache-dir . \
    && mkdir -p /home/appuser/.mcp-productivity /data \
    && chmod +x /app/docker-entrypoint.sh \
    && chown -R appuser:appuser /home/appuser /app /data

USER appuser
ENV PYTHONUNBUFFERED=1
ENV MCP_TRANSPORT=http
ENV HOST=0.0.0.0
ENV PORT=8080
ENV GOOGLE_TOKEN_PATH=/data/token.json

EXPOSE 8080

ENTRYPOINT ["/app/docker-entrypoint.sh"]
# Do not hardcode --port: Railway injects PORT; entrypoint adds --port $PORT.
CMD ["mcp-productivity", "--transport", "http", "--host", "0.0.0.0"]
