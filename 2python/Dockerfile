# One image per 2python service (P8-F2-T1). Build from the repo root, once per service:
#   docker build -f 2python/Dockerfile --build-arg SERVICE=fleet_service -t sequoia-python-fleet-service .
# SERVICE is the package name: api_gateway, user_service, fleet_service, booking_service or payment_service.
# Everything else comes from the environment when the container starts (AGENTS.md section 4): PORT, JWT_SECRET,
# <NAME>_DB_URL, REDIS_URL, the gRPC ports and targets, GATEWAY_UPSTREAMS. The image holds no secret and no database.
FROM python:3.12-slim

ARG SERVICE
RUN test -n "$SERVICE"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SERVICE=${SERVICE} \
    PORT=8080 \
    GRPC_HOST=0.0.0.0

# The layout of the repo is kept (/app/2python, /app/contracts): fleet-service reads contracts/seed/fleet.json by that path.
WORKDIR /app
COPY contracts/proto contracts/proto
COPY contracts/seed contracts/seed
COPY scripts/gen_proto.py scripts/gen_proto.py
COPY 2python 2python

# As in CI: install, generate sequoia_proto, install again so that the editable install finds it.
RUN pip install --no-cache-dir -e 2python \
    && python scripts/gen_proto.py \
    && pip install --no-cache-dir --no-deps -e 2python \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sequoia

USER 10001
WORKDIR /app/2python
EXPOSE 8080

# --no-proxy-headers: as scripts/dev.py starts api-gateway (X-Forwarded-For is never trusted by uvicorn itself).
CMD ["sh", "-c", "exec python -m uvicorn ${SERVICE}.main:app --host 0.0.0.0 --port ${PORT} --no-proxy-headers"]
