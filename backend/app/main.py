"""FastAPI 应用入口。

开发期由 Vite 代理 /api；本地发布时若 static_dir 存在则同源提供前端构建产物。
默认绑定回环地址（技术方案第 3/11 节）。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import router as api_router
from .config import Settings, get_settings
from .db import Database
from . import handlers, mock_handler, render_handlers  # noqa: F401  注册全部任务处理器

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_data_dirs()
    db = Database(settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("数据目录: %s", settings.data_dir)
        with db.session() as session:
            from .seeds import ensure_default_provider_configs

            if ensure_default_provider_configs(session):
                logger.info("已写入默认 mock 服务配置")
        yield
        db.engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = db

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        """请求关联 ID：写入响应头，便于诊断（技术方案第 8 节非功能需求）。"""
        import uuid

        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception):
        logger.exception("未处理异常: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"code": "internal_error", "message": "服务器内部错误"},
        )

    app.include_router(api_router, prefix="/api/v1")

    # 本地发布：同源提供前端构建产物（SPA 回退到 index.html）
    static_dir = settings.static_dir
    if static_dir and static_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="vite-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
