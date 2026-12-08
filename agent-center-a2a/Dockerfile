FROM python:3.12-slim AS builder
WORKDIR /build
COPY packages/ac-core /build/packages/ac-core
COPY agent-center-a2a/requirements.txt /build/requirements.txt
RUN pip install --no-cache-dir --prefix=/install /build/packages/ac-core -r /build/requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OTEL_INSTRUMENTATION_A2A_SDK_ENABLED=false
RUN groupadd -r appgroup && useradd -r -g appgroup appuser
WORKDIR /app
COPY --from=builder /install /usr/local
COPY agent-center-a2a /app
RUN chown -R appuser:appgroup /app
USER appuser
EXPOSE 3600
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3600/healthz')"
CMD ["python", "main.py"]
