"""M2–M4 端到端工作流测试：任务（参考图/参考音频）→ 分析 → 歌词 → 分镜 → 镜头 → 合成 → 检查 → 发布。"""

from __future__ import annotations

from test_assets import make_png, make_wav


def _run(scheduler) -> None:
    scheduler.run_once()
    scheduler._wait_in_flight()


def _task_status(client, tid: str) -> str:
    return client.get(f"/api/v1/tasks/{tid}").json()["status"]


def test_full_workflow(client, scheduler, cover_asset_id):
    # ---- 项目与任务 ----
    project = client.post(
        "/api/v1/projects",
        json={"name": "完整链路", "description": "E2E", "cover_asset_id": cover_asset_id},
    ).json()
    pid = project["id"]
    assert "status" not in project  # 项目没有状态

    audio = client.post("/api/v1/assets", files={"file": ("main.wav", make_wav(4.0), "audio/wav")}).json()
    character = client.post("/api/v1/characters", json={"name": "主角"}).json()
    image = client.post(
        f"/api/v1/characters/{character['id']}/images",
        files={"file": ("ref.png", make_png(), "image/png")},
    ).json()

    task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        json={
            "name": "夏日 MV",
            "reference_image_ids": [image["id"]],
            "reference_audio_asset_id": audio["id"],
            "prompt": "夜晚城市霓虹风格",
            "aspect_ratio": "16:9",
            "resolution": "768P",
            "duration_seconds": 10,
            "iteration_steps": 1,
        },
    )
    assert task.status_code == 201
    tid = task.json()["id"]
    assert task.json()["status"] == "audio_analysis"

    # 输入被引用后素材不可删除
    assert client.delete(f"/api/v1/assets/{audio['id']}").status_code == 409
    assert client.delete(f"/api/v1/characters/{character['id']}").status_code == 409

    # ---- 歌曲分析 ----
    assert client.post(f"/api/v1/tasks/{tid}/analysis").status_code == 202
    _run(scheduler)
    analyses = client.get(f"/api/v1/tasks/{tid}/analysis-revisions").json()
    assert len(analyses) == 1
    assert analyses[0]["result"]["duration_ms"] == 4000
    assert _task_status(client, tid) == "shot_breakdown"

    # ---- 歌词（人工文本对齐） ----
    assert client.post(f"/api/v1/tasks/{tid}/lyrics", json={"text": "第一句歌词\n第二句歌词"}).status_code == 202
    _run(scheduler)
    lyrics = client.get(f"/api/v1/tasks/{tid}/lyrics-revisions").json()
    assert len(lyrics) == 1
    assert lyrics[0]["kind"] == "manual"
    assert len(lyrics[0]["lines"]) == 2

    # ---- 分镜草案 + 确认 ----
    assert client.post(f"/api/v1/tasks/{tid}/storyboard").status_code == 202
    _run(scheduler)
    storyboards = client.get(f"/api/v1/tasks/{tid}/storyboard-revisions").json()
    assert len(storyboards) == 1
    storyboard = storyboards[0]
    assert storyboard["status"] == "draft"
    assert len(storyboard["shots"]) >= 3
    assert all(shot["prompt"] for shot in storyboard["shots"])  # 提示词已生成
    assert _task_status(client, tid) == "video_generation"

    confirmed = client.patch(
        f"/api/v1/storyboard-revisions/{storyboard['id']}",
        json={"revision": storyboard["revision"], "status": "confirmed"},
    )
    assert confirmed.status_code == 200

    # ---- 镜头生成：两个候选 + 选择 ----
    shot = storyboard["shots"][0]
    assert client.post(f"/api/v1/shots/{shot['id']}/generation-runs").status_code == 202
    _run(scheduler)
    assert client.post(f"/api/v1/shots/{shot['id']}/generation-runs").status_code == 202
    _run(scheduler)

    storyboards = client.get(f"/api/v1/tasks/{tid}/storyboard-revisions").json()
    shot = storyboards[0]["shots"][0]
    outputs = shot["outputs"]
    assert len(outputs) == 2
    assert sum(1 for o in outputs if o["status"] == "succeeded") == 2

    # ---- 合成（需先选齐所有镜头版本） ----
    # 其余镜头也各生成一个候选（逐个执行，避免并发上限影响）
    for sb_shot in storyboards[0]["shots"]:
        client.post(f"/api/v1/shots/{sb_shot['id']}/generation-runs")
        _run(scheduler)
    storyboards = client.get(f"/api/v1/tasks/{tid}/storyboard-revisions").json()
    timeline = []
    for sb_shot in storyboards[0]["shots"]:
        succeeded = [o for o in sb_shot["outputs"] if o["status"] == "succeeded"]
        assert succeeded
        client.post(f"/api/v1/shots/{sb_shot['id']}/outputs/{succeeded[0]['id']}/select")
        timeline.append(
            {"shot_output_id": succeeded[0]["id"], "start_ms": sb_shot["start_ms"], "end_ms": sb_shot["end_ms"]}
        )

    composition = client.post(
        f"/api/v1/tasks/{tid}/composition-revisions",
        json={
            "timeline": timeline,
            "subtitle_style": {"enabled": True, "font_size": 20, "color": "#FFFFFF"},
            "output_spec": {"width": 640, "height": 360, "fps": 24},
        },
    )
    assert composition.status_code == 201
    comp_id = composition.json()["id"]
    assert _task_status(client, tid) == "video_composition"

    render_resp = client.post(f"/api/v1/tasks/{tid}/renders", json={"composition_revision_id": comp_id})
    assert render_resp.status_code == 202
    _run(scheduler)
    renders = client.get(f"/api/v1/tasks/{tid}/renders").json()
    render = renders[0]
    assert render["status"] == "succeeded", render.get("error")
    assert render["video_asset_id"]
    assert _task_status(client, tid) == "publish"  # 合成+字幕完成，待发布

    # ---- 检查 ----
    assert client.post(f"/api/v1/renders/{render['id']}/checks").status_code == 202
    _run(scheduler)
    reports = client.get(f"/api/v1/renders/{render['id']}/check-reports").json()
    auto = next(r for r in reports if r["kind"] == "auto")
    assert auto["passed"] is True

    # 发布门禁：未人工确认时拒绝
    account = client.post("/api/v1/accounts", json={"name": "测试账号"}).json()
    blocked = client.post(
        f"/api/v1/renders/{render['id']}/publish-runs",
        json={"account_id": account["id"], "title": "首发"},
    )
    assert blocked.status_code == 409

    manual = client.post(
        f"/api/v1/renders/{render['id']}/checks/manual",
        json={"items": [], "human_confirmed": True},
    )
    assert manual.status_code == 201

    # ---- 发布 ----
    publish = client.post(
        f"/api/v1/renders/{render['id']}/publish-runs",
        json={"account_id": account["id"], "title": "首发"},
    )
    assert publish.status_code == 202
    _run(scheduler)
    runs = client.get("/api/v1/publish-runs", params={"render_id": render["id"]}).json()
    assert runs[0]["status"] == "succeeded"
    assert runs[0]["platform_work_id"]
    assert _task_status(client, tid) == "completed"

    # 重复发布防护
    duplicate = client.post(
        f"/api/v1/renders/{render['id']}/publish-runs",
        json={"account_id": account["id"], "title": "重发"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "duplicate_publish"


def test_storyboard_requires_confirmation(client, scheduler, cover_asset_id):
    project = client.post("/api/v1/projects", json={"name": "未确认", "cover_asset_id": cover_asset_id}).json()
    audio = client.post("/api/v1/assets", files={"file": ("m.wav", make_wav(2.0), "audio/wav")}).json()
    task = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"name": "任务", "reference_audio_asset_id": audio["id"]},
    ).json()
    tid = task["id"]
    client.post(f"/api/v1/tasks/{tid}/storyboard")
    _run(scheduler)
    storyboards = client.get(f"/api/v1/tasks/{tid}/storyboard-revisions").json()
    shot = storyboards[0]["shots"][0]
    # 分镜未确认时 API 直接拒绝（409），不会创建任务
    submit = client.post(f"/api/v1/shots/{shot['id']}/generation-runs")
    assert submit.status_code == 409
    assert submit.json()["detail"]["code"] == "storyboard_not_confirmed"
    assert "分镜尚未人工确认" in submit.json()["detail"]["message"]
    # 确认后正常受理
    revision = storyboards[0]
    confirmed = client.patch(
        f"/api/v1/storyboard-revisions/{revision['id']}",
        json={"revision": revision["revision"], "status": "confirmed"},
    )
    assert confirmed.status_code == 200
    submit = client.post(f"/api/v1/shots/{shot['id']}/generation-runs")
    assert submit.status_code == 202