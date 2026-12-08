FROM python:3.12-slim AS builder
WORKDIR /build
COPY packages/ac-core /build/packages/ac-core
COPY agent-center-mcp/requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir --prefix=/install /build/packages/ac-core -r /build/requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd -r appgroup && useradd -r -g appgroup appuser
WORKDIR /app
COPY --from=builder /install /usr/local
COPY agent-center-mcp /app
RUN chown -R appuser:appgroup /app
USER appuser
EXPOSE 18099
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:18099/healthz')"
CMD ["python", "main.py"]
