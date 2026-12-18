"""对运行中的服务做 M1–M4 全链路冒烟：角色 → 素材 → 输入 → 歌词 → 分镜 → 镜头 → 合成 → 检查 → 发布。

用法：uv run python ../scripts/e2e_live.py [--base http://127.0.0.1:8737]
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import wave


def make_wav(seconds: float = 2.0, freq: int = 440) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        frames = []
        for i in range(int(22050 * seconds)):
            import math

            frames.append(int(12000 * math.sin(2 * math.pi * freq * i / 22050)))
        wav.writeframes(b"".join(int(v).to_bytes(2, "little", signed=True) for v in frames))
    return buf.getvalue()


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def request(self, method: str, path: str, body: dict | None = None, expect: int = 200):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            f"{self.base}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"} if data else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")

    def upload(self, path: str, filename: str, content: bytes, content_type: str):
        boundary = uuid.uuid4().hex
        parts = []
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
        )
        parts.append(f"Content-Type: {content_type}\r\n\r\n".encode())
        parts.append(content)
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        req = urllib.request.Request(
            f"{self.base}{path}", data=b"".join(parts), method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")


def wait_job(client: Client, job_id: str, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, job = client.request("GET", f"/api/v1/jobs/{job_id}")
        if job["status"] in ("succeeded", "failed", "cancelled", "needs_attention"):
            return job
        time.sleep(0.5)
    raise TimeoutError(f"任务 {job_id} 超时")


def wait_render(client: Client, task_id: str, render_id: str, timeout: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, renders = client.request("GET", f"/api/v1/tasks/{task_id}/renders")
        for render in renders:
            if render["id"] == render_id:
                if render["status"] in ("succeeded", "failed"):
                    return render
                break
        time.sleep(0.5)
    raise TimeoutError(f"渲染 {render_id} 超时")


def check(status: int, expected: int, label: str, body=None) -> None:
    if status != expected:
        print(f"✗ {label}: HTTP {status} != {expected}  body={json.dumps(body, ensure_ascii=False)[:300]}")
        sys.exit(1)
    print(f"✓ {label}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8737")
    args = parser.parse_args()
    client = Client(args.base)

    # M1 角色
    status, character = client.request("POST", "/api/v1/characters", {"name": "E2E角色", "description": "测试"})
    check(status, 201, "创建角色", character)

    status, image = client.upload(f"/api/v1/characters/{character['id']}/images", "ref.png",
                                  subprocess.run(
                                      ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                                       "-i", "color=c=blue:s=64x64:d=0.1", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
                                      capture_output=True, check=True).stdout, "image/png")
    check(status, 201, "上传角色参考图", image)

    # M0 基础（封面必填，且须来自图片素材）
    status, project = client.request("POST", "/api/v1/projects", {
        "name": f"E2E-{uuid.uuid4().hex[:6]}",
        "cover_asset_id": image["asset_id"],
    })
    check(status, 201, "创建项目", project)
    project_id = project["id"]

    status, _ = client.request("PATCH", f"/api/v1/characters/{character['id']}/images/{image['id']}/primary")
    check(status, 200, "设为主图")

    status, gen = client.request("POST", f"/api/v1/characters/{character['id']}/images/generate", {"prompt": "舞台剪影"})
    check(status, 202, "生成角色图（任务）", gen)
    job = wait_job(client, gen["job_id"])
    check(0 if job["status"] == "succeeded" else 1, 0, f"生成角色图完成（{job['status']}）")

    # M1 素材
    status, asset = client.upload("/api/v1/assets", "song.wav", make_wav(), "audio/wav")
    check(status, 201, "上传音频素材", asset)

    # M2 项目输入（重新获取角色详情，拿到生成后的参考图）
    status, character = client.request("GET", f"/api/v1/characters/{character['id']}")
    check(status, 200, "获取角色详情")
    image_id = next((img["id"] for img in character["images"] if img["is_primary"]), None) or (
        character["images"][0]["id"] if character["images"] else None
    )
    status, task = client.request("POST", f"/api/v1/projects/{project_id}/tasks", {
        "name": "E2E 视频任务",
        "reference_image_ids": [image_id] if image_id else [],
        "reference_audio_asset_id": asset["id"],
        "prompt": "夜晚舞台，暖色灯光",
    })
    check(status, 201, "新建视频制作任务", task)
    task_id = task["id"]

    # M2 歌词（人工文本对齐，快）
    status, lyrics_job = client.request("POST", f"/api/v1/tasks/{task_id}/lyrics",
                                        {"text": "第一句歌词\n第二句歌词\n"})
    check(status, 202, "提交歌词对齐（任务）", lyrics_job)
    job = wait_job(client, lyrics_job["job_id"])
    check(0 if job["status"] == "succeeded" else 1, 0, f"歌词对齐完成（{job['status']}）")

    # M2 分镜
    status, sb_job = client.request("POST", f"/api/v1/tasks/{task_id}/storyboard")
    check(status, 202, "提交分镜生成（任务）", sb_job)
    job = wait_job(client, sb_job["job_id"])
    check(0 if job["status"] == "succeeded" else 1, 0, f"分镜生成完成（{job['status']}）")

    # 未确认不能生成镜头
    status, storyboards = client.request("GET", f"/api/v1/tasks/{task_id}/storyboard-revisions")
    check(status, 200, "获取分镜列表")
    storyboard = storyboards[0]
    shot = storyboard["shots"][0]

    status, err = client.request("POST", f"/api/v1/shots/{shot['id']}/generation-runs")
    check(status, 409, "未确认分镜拒绝生成镜头", err)

    status, _ = client.request("PATCH", f"/api/v1/storyboard-revisions/{storyboard['id']}",
                               {"revision": storyboard["revision"], "status": "confirmed"})
    check(status, 200, "确认分镜")

    # M3 镜头生成（两次，验证候选选择）
    for _ in range(2):
        status, sg_job = client.request("POST", f"/api/v1/shots/{shot['id']}/generation-runs")
        check(status, 202, "提交镜头生成（任务）", sg_job)
        job = wait_job(client, sg_job["job_id"])
        check(0 if job["status"] == "succeeded" else 1, 0, f"镜头生成完成（{job['status']}）")

    status, storyboards = client.request("GET", f"/api/v1/tasks/{task_id}/storyboard-revisions")
    shot = storyboards[0]["shots"][0]
    outputs = shot["outputs"]
    if len(outputs) < 2:
        print(f"✗ 候选数量异常: {len(outputs)}")
        sys.exit(1)
    print(f"✓ 镜头候选 {len(outputs)} 个")

    # 改选第二个候选
    other = next(o for o in outputs if not o["is_selected"])
    status, _ = client.request("POST", f"/api/v1/shots/{shot['id']}/outputs/{other['id']}/select")
    check(status, 200, "改选镜头版本")

    # M3 合成 + 渲染
    # 完整 MV 必须选齐所有镜头，不能只渲染第一个镜头并截短原曲。
    for remaining in storyboards[0]["shots"][1:]:
        status, generated = client.request("POST", f"/api/v1/shots/{remaining['id']}/generation-runs")
        check(status, 202, "生成其余镜头", generated)
        job = wait_job(client, generated['job_id'])
        check(0 if job['status'] == 'succeeded' else 1, 0, "其余镜头生成完成")
    _, complete = client.request('GET', f'/api/v1/tasks/{task_id}/storyboard-revisions')
    timeline = []
    for item in complete[0]['shots']:
        selected = next(candidate for candidate in item['outputs'] if candidate['is_selected'])
        timeline.append({'shot_output_id': selected['id'], 'start_ms': item['start_ms'], 'end_ms': item['end_ms'],
                         'start_frame': item['start_frame'], 'end_frame': item['end_frame']})
    status, composition = client.request("POST", f"/api/v1/tasks/{task_id}/composition-revisions", {
        "timeline": timeline,
        "subtitle_style": {"enabled": True, "font": "Sans", "font_size": 20, "color": "#FFFFFF"},
        "output_spec": {"width": 640, "height": 360, "fps": 24},
    })
    check(status, 201, "保存合成配置", composition)

    status, render_resp = client.request("POST", f"/api/v1/tasks/{task_id}/renders",
                                         {"composition_revision_id": composition["id"]})
    check(status, 202, "提交渲染（任务）", render_resp)
    render = wait_render(client, task_id, render_resp["render_id"])
    check(0 if render["status"] == "succeeded" else 1, 0, f"渲染完成（{render['status']}）{render.get('error') or ''}")

    # M3 自动检查
    status, ac_job = client.request("POST", f"/api/v1/renders/{render['id']}/checks")
    check(status, 202, "提交自动检查（任务）", ac_job)
    job = wait_job(client, ac_job["job_id"])
    check(0 if job["status"] == "succeeded" else 1, 0, f"自动检查完成（{job['status']}）")

    status, reports = client.request("GET", f"/api/v1/renders/{render['id']}/check-reports")
    check(status, 200, "获取检查报告")
    auto = next(r for r in reports if r["kind"] == "auto")
    print(f"  自动检查结果: passed={auto['passed']} items={len(auto['items'])}")

    # 未人工确认不能发布
    status, err = client.request("POST", f"/api/v1/renders/{render['id']}/publish-runs", {"account_id": "x"})
    if status == 409:
        print(f"✓ 未确认发布被拒绝（{err.get('detail', {}).get('code', '?')}）")
    else:
        print(f"✗ 发布门禁失效: {status}")
        sys.exit(1)

    # 人工检查确认
    status, _ = client.request("POST", f"/api/v1/renders/{render['id']}/checks/manual", {
        "items": [{"code": "manual_ok", "level": "info", "message": "人工确认"}],
        "human_confirmed": True,
    })
    check(status, 201, "人工检查确认")

    # M4 账号 + 发布
    status, account = client.request("POST", "/api/v1/accounts", {"name": "E2E账号", "identity": "e2e-uid"})
    check(status, 201, "创建平台账号", account)

    status, publish_resp = client.request("POST", f"/api/v1/renders/{render['id']}/publish-runs",
                                          {"account_id": account["id"], "title": "E2E测试发布"})
    check(status, 202, "提交发布（任务）", publish_resp)
    job = wait_job(client, publish_resp["job_id"])
    check(0 if job["status"] == "succeeded" else 1, 0, f"发布完成（{job['status']}）")

    # 重复发布拦截
    status, err = client.request("POST", f"/api/v1/renders/{render['id']}/publish-runs",
                                 {"account_id": account["id"], "title": "重复"})
    if status == 409:
        print(f"✓ 重复发布被拦截（{err.get('detail', {}).get('code', '?')}）")
    else:
        print(f"✗ 重复发布拦截失效: {status}")
        sys.exit(1)

    print("\n活服务 M1–M4 全链路 E2E 通过 ✓")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
