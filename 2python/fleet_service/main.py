import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from strawberry.fastapi import GraphQLRouter

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.grpc_server import start_grpc_server
from fleet_service.schema import schema


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = make_engine()
    await init_db(engine)
    app.state.session_factory = make_session_factory(engine)
    grpc_server, _ = await start_grpc_server(app.state.session_factory, int(os.environ.get("FLEET_GRPC_PORT", "50063")))
    yield
    await grpc_server.stop(grace=1)
    await engine.dispose()


app = FastAPI(title="fleet-service", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def get_context(request: Request) -> dict:
    return {"session_factory": request.app.state.session_factory}


app.include_router(GraphQLRouter(schema, context_getter=get_context, graphql_ide=None), prefix="/graphql")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
