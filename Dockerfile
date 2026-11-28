# ThermaGuard risk processor: runs as a Condense Application (Custom Transform).
# Reads vortex_telemetry_raw, publishes vortex_risk_decisions / _rejected / _system_health.
# Kafka settings come from the platform's environment variables (never baked into the image).
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REQUIRE_KAFKA=1 \
    HEALTH_PORT=8080

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY thermaguard ./thermaguard
COPY config ./config

RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8080

CMD ["python", "-m", "thermaguard.processor"]
