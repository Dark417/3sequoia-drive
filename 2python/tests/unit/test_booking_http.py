import httpx
import pytest

from booking_service.main import app


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_healthz(client):
    r = await client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/", "/reservations", "/quote", "/docs", "/openapi.json", "/redoc"])
async def test_only_graphql_and_healthz(client, path):
    assert (await client.get(path)).status_code == 404
