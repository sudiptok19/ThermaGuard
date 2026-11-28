# ThermaGuard services, each run as a Condense Application (Custom Transform) from this image:
#   SERVICE=processor (default)  risk engine: vortex_telemetry_raw -> vortex_risk_decisions
#                                (+ _telemetry_rejected / _system_health)
#   SERVICE=notifier             rider notifier: vortex_risk_decisions -> vortex_rider_alerts
# Kafka settings come from the platform's environment variables (never baked into the image).
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REQUIRE_KAFKA=1 \
    HEALTH_PORT=8080

# Dependencies are vendored in wheels/ (hash-pinned in requirements-processor.txt) because the
# Condense build environment cannot reach PyPI; --no-index means no network is needed.
COPY requirements-processor.txt ./
COPY wheels ./wheels
RUN pip install --no-cache-dir --no-index --find-links ./wheels --require-hashes \
        -r requirements-processor.txt \
    && rm -rf ./wheels

COPY thermaguard ./thermaguard
COPY config ./config

RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8080

CMD ["python", "-m", "thermaguard"]
