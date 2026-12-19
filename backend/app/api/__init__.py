"""API 包：/api/v1 路由装配。"""

from fastapi import APIRouter

from .assets import router as assets_router
from .core import router as core_router
from .engine import router as engine_router
from .settings import router as settings_router
from .workbench import router as workbench_router

router = APIRouter()
router.include_router(core_router)
router.include_router(assets_router)
router.include_router(workbench_router)
router.include_router(settings_router)
router.include_router(engine_router)

__all__ = ["router"]
