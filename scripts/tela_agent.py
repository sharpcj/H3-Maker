#!/usr/bin/env python3
"""
通用 Tela 引擎管理服务（本地 INT4 / AutoDL 5090 NVFP4 通用，零第三方依赖）

用法：
  # AutoDL (5090 NVFP4，默认)：
  python3 scripts/tela_agent.py --profile autodl --port 8765

  # 本地 (INT4)：
  python3 scripts/tela_agent.py --profile local --port 8765

对外提供：
  - GET  /engine/status        当前引擎模式、运行状态 + nvidia-smi 显卡状态
  - POST /engine/start         {"mode": "ref2va_fast" | "ref2va_hq" | "fl2va_fast" | "fl2va_hq" | "viggle_swap" | "viggle_edit"}
  - POST /engine/stop          停止当前 tela serve
  - POST /engine/release-vram  停止当前 tela serve 并等待驱动回收显存
  - /v1/*                      透传至当前运行中的 tela serve (127.0.0.1:18765)
"""

from __future__ import annotations

import argparse
import atexit
import http.client
import http.server
import json
import os
import signal
import socketserver
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Any

BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = int(os.environ.get("TELA_BACKEND_PORT", "18765"))


def build_mode_commands(profile: str, tela_bin: str, models_dir: str) -> dict[str, list[str]]:
    """根据 profile (autodl | local) 构建 6 种工作模式的 tela serve 启动命令。"""
    models_arg = ["--models", models_dir] if models_dir else []
    listen_arg = ["--listen", f"{BACKEND_HOST}:{BACKEND_PORT}"]

    if profile == "local":
        # 本地 INT4 / w4a8 量化配置
        return {
            "ref2va_fast": [
                tela_bin, "serve", *models_arg,
                "--checkpoint", "minimax-h3-ref2va-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--quant", "vae-video-dec=int8",
                "--lora", "anyflow2_h3_ref2va_33b_4step_bf16.safetensors:1.0:branch",
                "--sampler", "euler",
                "--steps", "4",
                "--cfg", "1.0",
                "--shift", "12/3",
                "--spark", "on",
                *listen_arg,
            ],
            "ref2va_hq": [
                tela_bin, "serve", *models_arg,
                "--checkpoint", "minimax-h3-ref2va-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--quant", "vae-video-dec=int8",
                "--lora", "anyflow2_h3_ref2va_33b_4step_bf16.safetensors:1.0:branch",
                "--sampler", "euler",
                "--steps", "8",
                "--cfg", "1.0",
                "--shift", "12/3",
                "--spark", "on",
                *listen_arg,
            ],
            "fl2va_fast": [
                tela_bin, "serve", *models_arg,
                "--checkpoint", "minimax-h3-fl2va-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--quant", "vae-video-dec=int8",
                "--lora", "anyflow2_h3_t2va_33b_4step_bf16.safetensors:1.0:branch",
                "--sampler", "euler",
                "--steps", "4",
                "--cfg", "1.0",
                "--shift", "12/3",
                "--spark", "on",
                *listen_arg,
            ],
            "fl2va_hq": [
                tela_bin, "serve", *models_arg,
                "--checkpoint", "minimax-h3-fl2va-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--quant", "vae-video-dec=int8",
                "--lora", "anyflow2_h3_t2va_33b_4step_bf16.safetensors:1.0:branch",
                "--sampler", "euler",
                "--steps", "8",
                "--cfg", "1.0",
                "--shift", "12/3",
                "--spark", "on",
                *listen_arg,
            ],
            "viggle_swap": [
                tela_bin, "serve", *models_arg,
                "--preset", "viggle-remake",
                "--checkpoint", "viggle-remake-swap-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--quant", "vae-video-dec=int8",
                "--spark", "on",
                "--lora", "none",
                "--steps", "6",
                *listen_arg,
            ],
            "viggle_edit": [
                tela_bin, "serve", *models_arg,
                "--preset", "viggle-remake",
                "--checkpoint", "viggle-remake-edit-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--quant", "vae-video-dec=int8",
                "--spark", "on",
                "--lora", "none",
                "--steps", "6",
                "--knots", "1.0,0.983607,0.96,0.923077,0.857143,0.705882,0.0",
                *listen_arg,
            ],
            "image": [
                tela_bin, "serve", *models_arg,
                "--checkpoint", "minimax-h3-image-int4.safetensors",
                "--quant", "dit=w4a8",
                "--quant", "text=w4a8",
                "--lora", "none",
                "--image-vae", "auto",
                *listen_arg,
            ],
        }

    # 默认 autodl (5090 NVFP4)
    return {
        "ref2va_fast": [
            tela_bin, "serve", *models_arg,
            "--preset", "anyflow2-ref2va",
            "--checkpoint", "minimax-h3-ref2va-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--quant", "vae-video-dec=int8",
            "--spark", "on",
            "--lora", "none",
            "--lora", "anyflow2_h3_ref2va_33b_4step_bf16.safetensors:1.0:branch",
            "--steps", "4",
            *listen_arg,
        ],
        "ref2va_hq": [
            tela_bin, "serve", *models_arg,
            "--preset", "anyflow2-ref2va",
            "--checkpoint", "minimax-h3-ref2va-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--quant", "vae-video-dec=int8",
            "--spark", "on",
            "--lora", "none",
            "--lora", "anyflow2_h3_ref2va_33b_4step_bf16.safetensors:1.0:branch",
            "--steps", "8",
            *listen_arg,
        ],
        "fl2va_fast": [
            tela_bin, "serve", *models_arg,
            "--preset", "anyflow2-t2va",
            "--checkpoint", "minimax-h3-fl2va-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--quant", "vae-video-dec=int8",
            "--spark", "on",
            "--lora", "none",
            "--lora", "anyflow2_h3_t2va_33b_4step_bf16.safetensors:1.0:branch",
            "--steps", "4",
            *listen_arg,
        ],
        "fl2va_hq": [
            tela_bin, "serve", *models_arg,
            "--preset", "anyflow2-t2va",
            "--checkpoint", "minimax-h3-fl2va-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--quant", "vae-video-dec=int8",
            "--spark", "on",
            "--lora", "none",
            "--lora", "anyflow2_h3_t2va_33b_4step_bf16.safetensors:1.0:branch",
            "--steps", "8",
            *listen_arg,
        ],
        "viggle_swap": [
            tela_bin, "serve", *models_arg,
            "--preset", "viggle-remake",
            "--checkpoint", "viggle-remake-swap-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--quant", "vae-video-dec=int8",
            "--spark", "on",
            "--lora", "none",
            "--steps", "6",
            *listen_arg,
        ],
        "viggle_edit": [
            tela_bin, "serve", *models_arg,
            "--preset", "viggle-remake",
            "--checkpoint", "viggle-remake-edit-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--quant", "vae-video-dec=int8",
            "--spark", "on",
            "--lora", "none",
            "--steps", "6",
            "--knots", "1.0,0.983607,0.96,0.923077,0.857143,0.705882,0.0",
            *listen_arg,
        ],
        "image": [
            tela_bin, "serve", *models_arg,
            "--checkpoint", "minimax-h3-image-nvfp4.safetensors",
            "--quant", "dit=nvfp4",
            "--quant", "text=nvfp4a8",
            "--lora", "none",
            "--image-vae", "auto",
            *listen_arg,
        ],
    }


def query_gpu_status() -> dict[str, Any]:
    """调用 nvidia-smi 读取显卡状态。"""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        ).strip()
        if not out:
            return {"available": False, "gpus": []}
        gpus = []
        for idx, line in enumerate(out.splitlines()):
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 5:
                gpus.append({
                    "index": idx,
                    "name": parts[0],
                    "memory_used_mb": int(float(parts[1])),
                    "memory_total_mb": int(float(parts[2])),
                    "utilization_gpu": int(float(parts[3])),
                    "temperature_c": int(float(parts[4])),
                })
        return {"available": True, "gpus": gpus}
    except Exception as exc:
        return {"available": False, "error": str(exc), "gpus": []}


class EngineManager:
    def __init__(self, profile: str, mode_commands: dict[str, list[str]]):
        self.profile = profile
        self.mode_commands = mode_commands
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.mode: str | None = None
        self.state: str = "stopped"  # stopped | starting | running | error
        self.last_error: str | None = None

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self, wait_vram: bool = False) -> None:
        with self.lock:
            self._stop_unlocked(wait_vram=wait_vram)

    def _stop_unlocked(self, wait_vram: bool = False) -> None:
        if self.proc is not None and self.proc.poll() is None:
            print(f"[tela-agent] 停止引擎 (mode={self.mode}, pid={self.proc.pid})...", flush=True)
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
            time.sleep(2.0 if wait_vram else 1.0)
        self.proc = None
        self.mode = None
        self.state = "stopped"
        self.last_error = None

    def start(self, target_mode: str) -> dict[str, Any]:
        if target_mode not in self.mode_commands:
            raise ValueError(f"不支持的工作模式: {target_mode}")
        with self.lock:
            if self.is_alive() and self.mode == target_mode:
                self.state = "running"
                return self.status_unlocked()
            if self.is_alive():
                self._stop_unlocked(wait_vram=True)

            cmd = self.mode_commands[target_mode]
            print(f"[tela-agent] 启动引擎 (mode={target_mode}, profile={self.profile})...", flush=True)
            self.state = "starting"
            self.last_error = None
            self.proc = subprocess.Popen(cmd)
            self.mode = target_mode
            try:
                self._wait_ready(timeout_s=120)
                self.state = "running"
                print(f"[tela-agent] 引擎就绪 (mode={target_mode}, pid={self.proc.pid})", flush=True)
            except Exception as exc:
                self.last_error = str(exc)
                self.state = "error"
                self._stop_unlocked(wait_vram=False)
                self.state = "error"
                self.last_error = str(exc)
                raise
            return self.status_unlocked()

    def _wait_ready(self, timeout_s: int = 120) -> None:
        deadline = time.time() + timeout_s
        url = f"http://{BACKEND_HOST}:{BACKEND_PORT}/readyz"
        while time.time() < deadline:
            if not self.is_alive():
                code = self.proc.returncode if self.proc else -1
                raise RuntimeError(f"tela serve 启动失败并退出 (exit_code={code})")
            try:
                with urllib.request.urlopen(url, timeout=2) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                pass
            time.sleep(0.5)
        raise RuntimeError(f"等待 tela serve ({self.mode}) 就绪超时")

    def status_unlocked(self) -> dict[str, Any]:
        alive = self.is_alive()
        if not alive and self.state == "running":
            self.state = "stopped"
            self.mode = None
        return {
            "online": True,
            "profile": self.profile,
            "state": self.state,
            "active_mode": self.mode if alive else None,
            "pid": self.proc.pid if alive and self.proc else None,
            "last_error": self.last_error,
            "supported_modes": list(self.mode_commands.keys()),
            "gpu": query_gpu_status(),
        }

    def status(self) -> dict[str, Any]:
        return self.status_unlocked()


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_handler(manager: EngineManager):
    class AgentHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            print(f"[tela-agent] {self.address_string()} - {fmt % args}", flush=True)

        def _send_json(self, status: int, data: dict[str, Any]):
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length", "0") or "0")
            return self.rfile.read(length) if length > 0 else b""

        def _proxy_to_tela(self, body: bytes):
            if not manager.is_alive():
                self._send_json(503, {"error": {"message": "Tela 引擎未启动，请先选择模式并点击「启动引擎」"}})
                return
            conn = http.client.HTTPConnection(BACKEND_HOST, BACKEND_PORT, timeout=600)
            try:
                fwd_headers = {
                    k: v for k, v in self.headers.items()
                    if k.lower() not in ("host", "connection", "transfer-encoding")
                }
                fwd_headers["Host"] = f"{BACKEND_HOST}:{BACKEND_PORT}"
                fwd_headers["Content-Length"] = str(len(body))
                conn.request(self.command, self.path, body=body, headers=fwd_headers)
                resp = conn.getresponse()
                resp_body = resp.read()
                self.send_response(resp.status, resp.reason)
                for k, v in resp.getheaders():
                    if k.lower() in ("transfer-encoding", "connection", "content-length"):
                        continue
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(resp_body)))
                self.end_headers()
                self.wfile.write(resp_body)
            except Exception as exc:
                self._send_json(502, {"error": {"message": f"转发至 Tela 失败: {exc}"}})
            finally:
                conn.close()

        def do_GET(self):
            if self.path in ("/engine/status", "/health"):
                self._send_json(200, manager.status())
                return
            self._proxy_to_tela(b"")

        def do_POST(self):
            body = self._read_body()
            if self.path == "/engine/start":
                try:
                    data = json.loads(body.decode("utf-8")) if body else {}
                    mode = str(data.get("mode", "")).strip()
                    result = manager.start(mode)
                    self._send_json(200, result)
                except ValueError as exc:
                    self._send_json(400, {"error": {"message": str(exc)}})
                except Exception as exc:
                    self._send_json(500, {"error": {"message": str(exc)}})
                return

            if self.path == "/engine/stop":
                manager.stop(wait_vram=False)
                self._send_json(200, manager.status())
                return

            if self.path == "/engine/release-vram":
                manager.stop(wait_vram=True)
                self._send_json(200, manager.status())
                return

            self._proxy_to_tela(body)

        def do_DELETE(self):
            self._proxy_to_tela(self._read_body())

    return AgentHandler


def main():
    parser = argparse.ArgumentParser(description="通用 Tela 引擎管理服务")
    parser.add_argument("--profile", choices=["autodl", "local"], default=os.environ.get("TELA_PROFILE", "autodl"))
    parser.add_argument("--host", default=os.environ.get("TELA_AGENT_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("TELA_AGENT_PORT", "8765")))
    parser.add_argument("--tela-bin", default=os.environ.get("TELA_BIN", "tela"))
    parser.add_argument("--models", default=os.environ.get("TELA_MODELS", "/root/autodl-tmp/tela_models"))
    args = parser.parse_args()

    mode_commands = build_mode_commands(args.profile, args.tela_bin, args.models)
    manager = EngineManager(args.profile, mode_commands)
    atexit.register(manager.stop)

    def handle_sig(signum, frame):
        print("\n[tela-agent] 收到退出信号，清理引擎进程...", flush=True)
        manager.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    server = ThreadingHTTPServer((args.host, args.port), make_handler(manager))
    print(f"[tela-agent] 已启动: http://{args.host}:{args.port} (profile={args.profile})", flush=True)
    print(f"[tela-agent] 支持模式: {', '.join(mode_commands.keys())}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
