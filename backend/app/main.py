from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.services import sqlite_store, tracing
from app.services.harness.graph import close_checkpointer, init_checkpointer


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动钩子：初始化 LangGraph checkpoint + 应用级 SQLite store + 监控埋点上报
    await init_checkpointer()
    await sqlite_store.init()
    tracing.start_flusher()
    yield
    # 关闭钩子：释放连接 + 停止埋点上报
    await close_checkpointer()
    await sqlite_store.close()
    await tracing.stop_flusher()


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/", tags=["root"])
async def root() -> dict:
    return {"app": settings.app_name, "docs": "/docs"}
