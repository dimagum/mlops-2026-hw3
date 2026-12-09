from fastapi import FastAPI

app = FastAPI(title="NimbusDesk Support Agent")


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
