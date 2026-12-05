from contextlib import asynccontextmanager
from typing import AsyncIterator
from fastapi import FastAPI
import uvicorn
from app.database import close_mongo_connection, connect_to_mongo
from app.routes import router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    connect_to_mongo()
    try:
        yield
    finally:
        close_mongo_connection()


app = FastAPI(title="DCIC-Flix26 Catalog Service", lifespan=lifespan)
app.include_router(router)


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8001)

