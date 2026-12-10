from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.models import Location, Vehicle


async def test_seed_loads_once_and_vehicles_have_locations(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}")
    await init_db(engine)
    await init_db(engine)  # second call must not duplicate
    async with make_session_factory(engine)() as session:
        assert await session.scalar(select(func.count()).select_from(Location)) == 4
        vehicles = (await session.scalars(select(Vehicle).options(selectinload(Vehicle.location)))).all()
        assert len(vehicles) == 20
        assert all(v.location.code for v in vehicles)
    await engine.dispose()
