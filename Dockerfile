# syntax=docker/dockerfile:1

# ================================
# Stage 1: Builder
# ================================
FROM python:3.12-slim AS builder

WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency files
COPY pyproject.toml ./

# Create venv and install dependencies
RUN uv venv /opt/venv && \
    uv pip install --python=/opt/venv/bin/python \
    aiormq==6.9.2 \
    mlflow==2.18.0 \
    scikit-learn==1.6.1 \
    numpy==2.2.1 \
    boto3==1.42.4 \
    psycopg2-binary==2.9.11 \
    "pydantic>=2.12.5" \
    "pydantic-settings>=2.12.0"

# ================================
# Stage 2: Runtime
# ================================
FROM python:3.12-slim AS runtime

WORKDIR /app

# Copy venv from builder
COPY --from=builder /opt/venv /opt/venv

# Copy application code
COPY src/worker/ ./worker/

# Environment variables
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Create non-root user
RUN useradd -m -u 1000 appuser && \
    chown -R appuser:appuser /app
USER appuser

# Run worker
CMD ["python", "-m", "worker.main"]