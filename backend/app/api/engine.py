"""Tela 引擎控制代理路由。

H3-Maker 本身不感知本地 INT4 还是 AutoDL NVFP4，只通过可配置的 engine base_url
与远端/本地运行的 scripts/tela_agent.py 通信。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/engine", tags=["engine"])

DEFAULT_ENGINE_URL = os.environ.get("H3MAKER_TELA_ENGINE_URL", "http://127.0.0.1:8765").rstrip("/")


class EngineConfigUpdate(BaseModel):
    base_url: str = Field(..., min_length=1, max_length=500)


class EngineStartRequest(BaseModel):
    mode: str = Field(..., min_length=1, max_length=64)


def _config_path(request: Request) -> Path:
    data_dir: Path = request.app.state.settings.data_dir
    return data_dir / "engine_config.json"


def _load_base_url(request: Request) -> str:
    path = _config_path(request)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            url = str(data.get("base_url", "")).strip().rstrip("/")
            if url:
                return url
        except Exception:
            pass
    return DEFAULT_ENGINE_URL


def _save_base_url(request: Request, base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_url", "message": "引擎地址必须以 http:// 或 https:// 开头"},
        )
    path = _config_path(request)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"base_url": cleaned}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cleaned


def _call_agent(base_url: str, method: str, endpoint: str, payload: dict[str, Any] | None = None, timeout: int = 10) -> dict[str, Any]:
    url = f"{base_url}{endpoint}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        msg = f"引擎服务返回 {exc.code}"
        try:
            err_body = json.loads(exc.read().decode("utf-8"))
            if isinstance(err_body.get("error"), dict) and err_body["error"].get("message"):
                msg = str(err_body["error"]["message"])
        except Exception:
            pass
        raise HTTPException(status_code=502, detail={"code": "engine_error", "message": msg}) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "engine_unreachable", "message": f"无法连接引擎服务 ({base_url}): {exc}"},
        ) from exc


@router.get("/config")
def get_engine_config(request: Request):
    return {"base_url": _load_base_url(request)}


@router.put("/config")
def update_engine_config(body: EngineConfigUpdate, request: Request):
    saved = _save_base_url(request, body.base_url)
    return {"base_url": saved}


@router.get("/status")
def get_engine_status(request: Request):
    base_url = _load_base_url(request)
    try:
        data = _call_agent(base_url, "GET", "/engine/status", timeout=4)
        data["base_url"] = base_url
        return data
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        return {
            "online": False,
            "base_url": base_url,
            "profile": None,
            "state": "offline",
            "active_mode": None,
            "pid": None,
            "last_error": detail.get("message", "引擎服务离线"),
            "supported_modes": [],
            "gpu": {"available": False, "gpus": []},
        }


@router.post("/start")
def start_engine(body: EngineStartRequest, request: Request):
    base_url = _load_base_url(request)
    data = _call_agent(base_url, "POST", "/engine/start", {"mode": body.mode}, timeout=130)
    data["base_url"] = base_url
    return data


@router.post("/stop")
def stop_engine(request: Request):
    base_url = _load_base_url(request)
    data = _call_agent(base_url, "POST", "/engine/stop", {}, timeout=30)
    data["base_url"] = base_url
    return data


@router.post("/release-vram")
def release_engine_vram(request: Request):
    base_url = _load_base_url(request)
    data = _call_agent(base_url, "POST", "/engine/release-vram", {}, timeout=30)
    data["base_url"] = base_url
    return data
