"""Where the gRPC servers listen: both loopback addresses, or GRPC_HOST in a container (P8-F2-T1)."""
from sequoia_common.grpc_loopback import start_on_loopback


class RecordingServer:
    def __init__(self):
        self.addresses, self.started = [], False

    def add_insecure_port(self, address: str) -> int:
        self.addresses.append(address)
        return 50999

    async def start(self) -> None:
        self.started = True


async def test_without_grpc_host_it_listens_on_both_loopback_addresses_only(monkeypatch):
    monkeypatch.delenv("GRPC_HOST", raising=False)
    server = RecordingServer()
    assert await start_on_loopback(server, 0) == 50999
    assert server.addresses == ["127.0.0.1:0", "[::1]:50999"]
    assert server.started


async def test_with_grpc_host_it_listens_on_that_address_only(monkeypatch):
    monkeypatch.setenv("GRPC_HOST", "0.0.0.0")
    server = RecordingServer()
    assert await start_on_loopback(server, 50063) == 50999
    assert server.addresses == ["0.0.0.0:50063"]
    assert server.started


async def test_an_empty_grpc_host_is_no_grpc_host(monkeypatch):
    monkeypatch.setenv("GRPC_HOST", " ")
    server = RecordingServer()
    await start_on_loopback(server, 0)
    assert server.addresses[0] == "127.0.0.1:0"
