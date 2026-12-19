"""设置路由：服务配置与平台账号。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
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


# ---------- 大模型配置（支持多组保存与一键切换） ----------


class LlmConfigCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    base_url: str = Field(..., min_length=1, max_length=500)
    api_key: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=120)
    set_active: bool = True


def _llm_config_path(request: Request) -> Path:
    data_dir: Path = request.app.state.settings.data_dir
    return data_dir / "llm_config.json"


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}****{key[-4:]}"


def _load_llm_store(request: Request) -> dict:
    import uuid

    path = _llm_config_path(request)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return {"active_id": data.get("active_id"), "items": data["items"]}
            # 兼容旧版单条配置自动迁移
            if isinstance(data, dict) and data.get("base_url"):
                item_id = uuid.uuid4().hex[:12]
                return {
                    "active_id": item_id,
                    "items": [{
                        "id": item_id,
                        "name": "默认大模型",
                        "base_url": str(data.get("base_url", "")).strip(),
                        "api_key": str(data.get("api_key", "")).strip(),
                        "model": str(data.get("model", "")).strip(),
                    }],
                }
        except Exception:
            pass
    return {"active_id": None, "items": []}


def _save_llm_store(request: Request, store: dict) -> None:
    path = _llm_config_path(request)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")


def _format_llm_store(store: dict) -> dict:
    active_id = store.get("active_id")
    items = []
    for item in store.get("items", []):
        key = str(item.get("api_key", ""))
        items.append({
            "id": item["id"],
            "name": item.get("name", "未命名"),
            "base_url": item.get("base_url", ""),
            "model": item.get("model", ""),
            "has_api_key": bool(key),
            "api_key_masked": _mask_key(key),
            "is_active": item["id"] == active_id,
        })
    return {"active_id": active_id, "items": items}


def _read_llm_config(request: Request) -> dict[str, str]:
    """供内部调用方获取当前激活的大模型配置。"""
    store = _load_llm_store(request)
    active_id = store.get("active_id")
    items = store.get("items", [])
    chosen = next((i for i in items if i["id"] == active_id), None) or (items[0] if items else None)
    if not chosen:
        return {"base_url": "", "api_key": "", "model": ""}
    return {
        "base_url": str(chosen.get("base_url", "")).strip(),
        "api_key": str(chosen.get("api_key", "")).strip(),
        "model": str(chosen.get("model", "")).strip(),
    }


@router.get("/settings/llm", tags=["settings"])
def list_llm_configs(request: Request):
    return _format_llm_store(_load_llm_store(request))


@router.post("/settings/llm", status_code=201, tags=["settings"])
def create_llm_config(body: LlmConfigCreate, request: Request):
    import uuid

    base_url = body.base_url.strip().rstrip("/")
    if not (base_url.startswith("http://") or base_url.startswith("https://")):
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_url", "message": "大模型地址必须以 http:// 或 https:// 开头"},
        )
    store = _load_llm_store(request)
    item_id = uuid.uuid4().hex[:12]
    store["items"].append({
        "id": item_id,
        "name": body.name.strip(),
        "base_url": base_url,
        "api_key": body.api_key.strip(),
        "model": body.model.strip(),
    })
    if body.set_active or not store.get("active_id"):
        store["active_id"] = item_id
    _save_llm_store(request, store)
    return _format_llm_store(store)


@router.post("/settings/llm/{item_id}/activate", tags=["settings"])
def activate_llm_config(item_id: str, request: Request):
    store = _load_llm_store(request)
    if not any(i["id"] == item_id for i in store["items"]):
        raise _404("大模型配置不存在")
    store["active_id"] = item_id
    _save_llm_store(request, store)
    return _format_llm_store(store)


class LlmConfigUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    base_url: str = Field(..., min_length=1, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    model: str = Field(default="", max_length=120)


@router.put("/settings/llm/{item_id}", tags=["settings"])
def update_llm_config(item_id: str, body: LlmConfigUpdate, request: Request):
    base_url = body.base_url.strip().rstrip("/")
    if not (base_url.startswith("http://") or base_url.startswith("https://")):
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_url", "message": "大模型地址必须以 http:// 或 https:// 开头"},
        )
    store = _load_llm_store(request)
    target = next((i for i in store["items"] if i["id"] == item_id), None)
    if target is None:
        raise _404("大模型配置不存在")
    target["name"] = body.name.strip()
    target["base_url"] = base_url
    target["model"] = body.model.strip()
    if body.api_key is not None and body.api_key.strip():
        target["api_key"] = body.api_key.strip()
    _save_llm_store(request, store)
    return _format_llm_store(store)


@router.delete("/settings/llm/{item_id}", tags=["settings"])
def delete_llm_config(item_id: str, request: Request):
    store = _load_llm_store(request)
    before = len(store["items"])
    store["items"] = [i for i in store["items"] if i["id"] != item_id]
    if len(store["items"]) == before:
        raise _404("大模型配置不存在")
    if store.get("active_id") == item_id:
        store["active_id"] = store["items"][0]["id"] if store["items"] else None
    _save_llm_store(request, store)
    return _format_llm_store(store)


# ---------- 任务参数预设（持久化模板） ----------


class TaskPresetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    params: dict = Field(default_factory=dict)


def _presets_path(request: Request) -> Path:
    data_dir: Path = request.app.state.settings.data_dir
    return data_dir / "task_presets.json"


def _load_presets(request: Request) -> list[dict]:
    path = _presets_path(request)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data["items"]
        except Exception:
            pass
    return []


def _save_presets(request: Request, items: list[dict]) -> None:
    path = _presets_path(request)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2), encoding="utf-8")


@router.get("/settings/task-presets", tags=["settings"])
def list_task_presets(request: Request):
    return {"items": _load_presets(request)}


@router.post("/settings/task-presets", status_code=201, tags=["settings"])
def create_task_preset(body: TaskPresetCreate, request: Request):
    import uuid

    items = _load_presets(request)
    preset = {
        "id": uuid.uuid4().hex[:12],
        "name": body.name.strip(),
        "params": body.params,
    }
    items.insert(0, preset)
    _save_presets(request, items)
    return {"item": preset, "items": items}


@router.delete("/settings/task-presets/{preset_id}", tags=["settings"])
def delete_task_preset(preset_id: str, request: Request):
    items = _load_presets(request)
    next_items = [i for i in items if i.get("id") != preset_id]
    if len(next_items) == len(items):
        raise _404("参数预设不存在")
    _save_presets(request, next_items)
    return {"items": next_items}
