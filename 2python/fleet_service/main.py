from fastapi import FastAPI

app = FastAPI(title="fleet-service")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
