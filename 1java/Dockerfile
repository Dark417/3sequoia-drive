# One image per 1java service (P8-F2-T2): the boot jar in a JRE 21. Build the jars first, then from the repo root, once per service:
#   cd 1java && ./gradlew bootJar
#   docker build -f 1java/Dockerfile --build-arg SERVICE=fleet-service -t sequoia-java-fleet-service .
# SERVICE is the module name: api-gateway, user-service, fleet-service, booking-service or payment-service.
# Everything else comes from the environment when the container starts (AGENTS.md section 4): PORT, JWT_SECRET,
# <NAME>_DB_URL (a JDBC URL), REDIS_URL, the gRPC ports and targets, GATEWAY_UPSTREAMS. The image holds no secret and no database.
FROM eclipse-temurin:21-jre

ARG SERVICE
RUN test -n "$SERVICE" \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin sequoia

ENV PORT=8080 \
    GRPC_HOST=0.0.0.0

WORKDIR /app
COPY 1java/${SERVICE}/build/libs/${SERVICE}.jar app.jar

USER 10001
EXPOSE 8080

CMD ["sh", "-c", "exec java -jar app.jar --server.port=${PORT}"]
