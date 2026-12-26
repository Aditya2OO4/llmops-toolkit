from fastapi import FastAPI

from shop import api

app = FastAPI()
app.include_router(api.router, prefix="/api")


@app.get("/healthz")
def healthz():
    return {"ok": True}
