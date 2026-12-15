"""Start a gRPC server on both loopback addresses (fleet-service and user-service)."""
import grpc


async def start_on_loopback(server: grpc.aio.Server, port: int = 0) -> int:
    """Listen on 127.0.0.1 and ::1 (port 0 = pick a free one) and start. Returns the port.

    Python/FastAPI-specific: bind both loopback addresses explicitly, because on Windows `localhost`
    resolves to ::1 first and grpc's own "localhost" bind is not guaranteed to cover both.
    """
    port = server.add_insecure_port(f"127.0.0.1:{port}")
    if port == 0:
        raise RuntimeError("could not bind the gRPC port on 127.0.0.1")
    try:
        server.add_insecure_port(f"[::1]:{port}")
    except RuntimeError:
        pass  # no IPv6 loopback on this host; then clients cannot resolve localhost to it either
    await server.start()
    return port
