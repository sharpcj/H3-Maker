"""Tela 引擎客户端（对接本地 INT4 或 AutoDL 5090 上的 scripts/tela_agent.py）。

职责：
1. 从 data/engine_config.json 读取全局引擎地址；
2. 执行任务前显式调用 POST /engine/start 切换至目标工作模式（同模式热驻留，跨模式自动释放显存再启动）；
3. 调用 Tela OpenAI 兼容视频接口（POST /v1/videos -> GET /v1/videos/{id} -> GET /v1/videos/{id}/content）生成并下载视频。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_ENGINE_URL = os.environ.get("H3MAKER_TELA_ENGINE_URL", "http://127.0.0.1:8765").rstrip("/")


def load_engine_base_url(data_dir: Path) -> str:
    path = data_dir / "engine_config.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            url = str(data.get("base_url", "")).strip().rstrip("/")
            if url:
                return url
        except Exception:
            pass
    return DEFAULT_ENGINE_URL


class TelaClientError(RuntimeError):
    pass


class TelaClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def _request_json(
        self, method: str, endpoint: str, payload: dict[str, Any] | None = None, timeout: int = 60
    ) -> dict[str, Any]:
        url = f"{self.base_url}{endpoint}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise TelaClientError(f"Tela 请求失败 ({exc.code} {endpoint}): {detail}") from exc
        except Exception as exc:
            raise TelaClientError(f"无法连接 Tela 引擎 ({url}): {exc}") from exc

    def ensure_mode(self, mode: str) -> dict[str, Any]:
        """确保远端/本地 tela_agent 已启动并运行目标模式。"""
        return self._request_json("POST", "/engine/start", {"mode": mode}, timeout=130)

    def stop_engine(self) -> dict[str, Any]:
        return self._request_json("POST", "/engine/stop", {}, timeout=30)

    def release_vram(self) -> dict[str, Any]:
        return self._request_json("POST", "/engine/release-vram", {}, timeout=30)

    def get_loaded_model_id(self) -> str | None:
        """从当前运行中的 tela serve 查询实际加载的模型 ID（屏蔽 int4 / nvfp4 差异）。"""
        try:
            data = self._request_json("GET", "/v1/models", timeout=10)
            items = data.get("data") or []
            if items and isinstance(items[0], dict) and items[0].get("id"):
                return str(items[0]["id"])
        except Exception:
            pass
        return None

    def submit_video(self, mode: str, payload: dict[str, Any]) -> dict[str, Any]:
        """先切换到对应工作模式，再自动解析 tela serve 实际模型名并提交视频生成任务。"""
        self.ensure_mode(mode)
        req_payload = dict(payload)
        loaded_model = self.get_loaded_model_id()
        if loaded_model:
            req_payload["model"] = loaded_model
        return self._request_json("POST", "/v1/videos", req_payload, timeout=120)

    def get_video_status(self, video_id: str) -> dict[str, Any]:
        return self._request_json("GET", f"/v1/videos/{video_id}", timeout=30)

    def download_video(self, video_id: str, dest_path: Path) -> Path:
        url = f"{self.base_url}/v1/videos/{video_id}/content"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_bytes(resp.read())
                return dest_path
        except Exception as exc:
            raise TelaClientError(f"下载生成视频失败 ({video_id}): {exc}") from exc

    def generate_and_download(
        self,
        mode: str,
        payload: dict[str, Any],
        dest_path: Path,
        poll_interval_s: float = 2.0,
        timeout_s: float = 900.0,
    ) -> dict[str, Any]:
        """一站式提交、轮询直到完成并下载 MP4。"""
        submitted = self.submit_video(mode, payload)
        video_id = str(submitted.get("id") or "")
        if not video_id:
            raise TelaClientError(f"Tela 未返回视频任务 ID: {submitted}")

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            info = self.get_video_status(video_id)
            status = str(info.get("status", "")).lower()
            if status in ("completed", "succeeded", "done"):
                self.download_video(video_id, dest_path)
                return {"video_id": video_id, "status": status, "path": str(dest_path), "raw": info}
            if status in ("failed", "error", "cancelled"):
                err = info.get("error") or info
                raise TelaClientError(f"Tela 视频生成失败 ({video_id}): {err}")
            time.sleep(poll_interval_s)

        raise TelaClientError(f"等待 Tela 视频生成超时 ({video_id})")
