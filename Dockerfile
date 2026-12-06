# Immutable linux/amd64 manifest; no pip, node, build tools, or runtime downloads.
FROM python:3.12.16-slim@sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --chown=10001:10001 run.py pyproject.toml requirements.lock README.md SUBMISSION.md THIRD_PARTY_NOTICES.md ./
COPY --chown=10001:10001 src/ ./src/
COPY --chown=10001:10001 tests/ ./tests/
COPY --chown=10001:10001 policies/ ./policies/
COPY --chown=10001:10001 data/ ./data/
COPY --chown=10001:10001 benchmarks/ ./benchmarks/
COPY --chown=10001:10001 docs/ ./docs/
COPY --chown=10001:10001 licenses/ ./licenses/
RUN mkdir -p /app/output && chown 10001:10001 /app/output
USER 10001:10001
EXPOSE 8765
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 CMD ["python", "-c", "import urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2); assert r.status == 200"]
ENTRYPOINT ["python", "run.py"]
CMD ["serve", "--host", "0.0.0.0"]
