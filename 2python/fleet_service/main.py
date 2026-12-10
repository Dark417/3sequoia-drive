from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from strawberry.fastapi import GraphQLRouter

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.schema import schema


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = make_engine()
    await init_db(engine)
    app.state.session_factory = make_session_factory(engine)
    yield
    await engine.dispose()


app = FastAPI(title="fleet-service", lifespan=lifespan)


def get_context(request: Request) -> dict:
    return {"session_factory": request.app.state.session_factory}


app.include_router(GraphQLRouter(schema, context_getter=get_context, graphql_ide=None), prefix="/graphql")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
