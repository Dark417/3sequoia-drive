import json
import pathlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from fleet_service.models import Location, Vehicle

SEED_FILE = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "seed" / "fleet.json"


async def load_seed(session: AsyncSession) -> None:
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    session.add_all(Location(**row) for row in data["locations"])
    session.add_all(
        Vehicle(
            id=v["id"], make=v["make"], model=v["model"], year=v["year"],
            vehicle_class=v["vehicleClass"], seats=v["seats"], transmission=v["transmission"],
            daily_rate_cents=v["dailyRateCents"], location_id=v["locationId"],
        )
        for v in data["vehicles"]
    )
    if session.bind.dialect.name == "postgresql":  # the rows above have explicit ids: the next one without an id comes after them
        await session.flush()
        for table in ("locations", "vehicles"):
            await session.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))"))
    await session.commit()
