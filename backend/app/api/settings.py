"""设置路由：服务配置与平台账号。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import schemas
from ..db import Database
from ..domain import PlatformAccount, ProviderConfig
from ..providers import build_provider, registered_adapters

router = APIRouter()


def get_session(request: Request):
    db: Database = request.app.state.db
    session = db.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# scope="function"：会话在端点返回后立即提交（早于响应发送给客户端），
# 避免“响应已到达但数据未提交”的竞态（FastAPI 0.168 依赖退出时序）。
SessionDep = Depends(get_session, scope="function")


def _404(message: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "not_found", "message": message})


# ---------- 服务配置 ----------


@router.get("/providers", tags=["settings"])
def list_providers(session: Session = SessionDep):
    rows = session.execute(
        select(ProviderConfig).order_by(ProviderConfig.capability, ProviderConfig.created_at)
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id, "capability": r.capability, "adapter_type": r.adapter_type,
                "name": r.name, "config": r.config, "is_default": r.is_default,
            }
            for r in rows
        ],
        "available_adapters": registered_adapters(),
    }


@router.post("/providers", status_code=201, tags=["settings"])
def create_provider(body: schemas.ProviderConfigCreate, session: Session = SessionDep):
    row = ProviderConfig(
        capability=body.capability,
        adapter_type=body.adapter_type,
        name=body.name,
        config=body.config,
        is_default=body.is_default,
    )
    session.add(row)
    session.flush()
    # 校验配置可用
    build_provider(row)
    if body.is_default:
        session.execute(
            update(ProviderConfig)
            .where(ProviderConfig.capability == body.capability, ProviderConfig.id != row.id)
            .values(is_default=False)
        )
    return {"id": row.id, "capability": row.capability, "adapter_type": row.adapter_type}


@router.post("/providers/{config_id}/set-default", tags=["settings"])
def set_default_provider(config_id: str, session: Session = SessionDep):
    row = session.get(ProviderConfig, config_id)
    if row is None:
        raise _404("服务配置不存在")
    session.execute(
        update(ProviderConfig)
        .where(ProviderConfig.capability == row.capability)
        .values(is_default=False)
    )
    row.is_default = True
    return {"ok": True}


@router.get("/providers/{config_id}/health-check", tags=["settings"])
def health_check_provider(config_id: str, session: Session = SessionDep):
    row = session.get(ProviderConfig, config_id)
    if row is None:
        raise _404("服务配置不存在")
    try:
        provider = build_provider(row)
        return provider.health_check()
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


# ---------- 平台账号 ----------


@router.get("/accounts", tags=["settings"])
def list_accounts(session: Session = SessionDep):
    rows = session.execute(
        select(PlatformAccount).order_by(PlatformAccount.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": r.id, "platform": r.platform, "name": r.name, "identity": r.identity,
            "auth_ref": r.auth_ref, "status": r.status, "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/accounts", status_code=201, tags=["settings"])
def create_account(body: schemas.AccountCreate, session: Session = SessionDep):
    row = PlatformAccount(
        platform=body.platform, name=body.name.strip(),
        identity=body.identity, auth_ref=body.auth_ref,
    )
    session.add(row)
    session.flush()
    return {"id": row.id, "name": row.name, "platform": row.platform, "status": row.status}


@router.patch("/accounts/{account_id}", tags=["settings"])
def patch_account(account_id: str, body: schemas.AccountUpdate, session: Session = SessionDep):
    row = session.get(PlatformAccount, account_id)
    if row is None:
        raise _404("账号不存在")
    if body.name is not None:
        row.name = body.name.strip()
    if body.identity is not None:
        row.identity = body.identity
    if body.auth_ref is not None:
        row.auth_ref = body.auth_ref
    if body.status is not None:
        row.status = body.status
    return {"id": row.id, "name": row.name, "status": row.status}
