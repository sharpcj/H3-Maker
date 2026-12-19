"""API 层测试：项目 CRUD、乐观锁、运行提交、任务取消。"""

from __future__ import annotations


def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert "mock_generation" in body["worker_kinds"]


def test_create_and_get_project(client, project_id):
    response = client.get(f"/api/v1/projects/{project_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "测试项目"
    assert body["description"] == "测试"
    assert body["revision"] == 1
    assert "status" not in body  # 项目没有状态，状态属于任务


def test_create_project_requires_image_cover(client, cover_asset_id):
    # 缺少封面被拒绝（Pydantic 必填校验）
    missing = client.post("/api/v1/projects", json={"name": "无封面"})
    assert missing.status_code == 422
    # 封面必须是图片素材：音频素材被拒绝
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 4000)
    audio = client.post(
        "/api/v1/assets",
        files={"file": ("song.wav", buf.getvalue(), "audio/wav")},
    ).json()
    wrong = client.post("/api/v1/projects", json={"name": "错封面", "cover_asset_id": audio["id"]})
    assert wrong.status_code == 422
    assert wrong.json()["detail"]["code"] == "invalid_cover"
    # 图片素材正常创建
    ok = client.post("/api/v1/projects", json={"name": "有封面", "cover_asset_id": cover_asset_id})
    assert ok.status_code == 201
    assert ok.json()["cover_asset_id"] == cover_asset_id


def test_task_brief_and_prompt_generate(client, project_id):
    # 创建任务：创作要求与提示词分开存储
    task = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"name": "带创作要求", "brief": "生成一支圈圈唱歌的温馨 MV"},
    ).json()
    assert task["brief"] == "生成一支圈圈唱歌的温馨 MV"
    assert task["prompt"] == ""

    # AI 生成提示词（mock 大模型，默认 provider）
    gen = client.post("/api/v1/tasks/prompt-generate", json={
        "brief": "生成一支圈圈唱歌的温馨 MV",
        "model": "MiniMax-H3",
    })
    assert gen.status_code == 200
    prompt = gen.json()["prompt"]
    # mock 提示词包含创作要求与模型信息
    assert "生成一支圈圈唱歌的温馨 MV" in prompt
    assert "MiniMax-H3" in prompt

    # 创作要求为空被拒绝
    assert client.post("/api/v1/tasks/prompt-generate", json={"brief": "   "}).status_code == 422


def test_delete_project_cascades_tasks(client, project_id, cover_asset_id):
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 4000)
    audio = client.post(
        "/api/v1/assets",
        files={"file": ("m.wav", buf.getvalue(), "audio/wav")},
    ).json()
    task = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"name": "任务一", "reference_audio_asset_id": audio["id"]},
    )
    assert task.status_code == 201

    assert client.delete(f"/api/v1/projects/{project_id}").status_code == 204
    # 项目与任务一并删除
    assert client.get(f"/api/v1/projects/{project_id}").status_code == 404
    assert client.get(f"/api/v1/tasks/{task.json()['id']}").status_code == 404
    # 任务引用的媒体库素材属于用户资产，保留
    assert client.get(f"/api/v1/assets/{audio['id']}").status_code == 200
    # 封面素材也不受项目删除影响
    assert client.get(f"/api/v1/assets/{cover_asset_id}").status_code == 200
    # 不存在的项目返回 404
    assert client.delete("/api/v1/projects/nope").status_code == 404


def test_list_projects_pagination(client, project_id, cover_asset_id):
    client.post("/api/v1/projects", json={"name": "第二个项目", "cover_asset_id": cover_asset_id})
    response = client.get("/api/v1/projects", params={"page": 1, "page_size": 1})
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["total"] == 2
    assert len(body["items"]) == 1


def test_project_revision_conflict(client, project_id):
    # 第一次更新成功
    response = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"revision": 1, "name": "新名称"},
    )
    assert response.status_code == 200
    assert response.json()["revision"] == 2

    # 使用过期 revision 再次更新 → 409
    response = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"revision": 1, "name": "冲突名称"},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "revision_conflict"


def test_submit_run_returns_202(client, project_id):
    response = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={"kind": "mock_generation", "input": {"stages": 1}},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"

    job = client.get(f"/api/v1/jobs/{body['job_id']}").json()
    assert job["task_id"] is None  # M0 骨架运行不挂任务
    assert job["run_id"] == body["run_id"]

    run = client.get(f"/api/v1/runs/{body['run_id']}").json()
    assert run["status"] == "queued"
    assert len(run["steps"]) == 1


def test_create_task_under_project(client, project_id):
    response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={
            "name": "夏日单曲 MV",
            "reference_image_ids": [],
            "prompt": "夜晚城市霓虹",
            "model": "MiniMax-H3",
            "resolution": "768P",
            "aspect_ratio": "16:9",
            "duration_seconds": 10,
            "iteration_steps": 2,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["project_id"] == project_id
    assert body["status"] == "video_generation"
    assert body["pipeline_kind"] == "direct_video"
    assert body["iteration_steps"] == 2
    assert body["project_name"] == "测试项目"

    listed = client.get(f"/api/v1/projects/{project_id}/tasks").json()
    assert len(listed) == 1
    center = client.get("/api/v1/tasks").json()
    assert center["items"][0]["id"] == body["id"]
    assert center["stages"][0] == "audio_analysis"


def test_cancel_queued_job(client, project_id):
    response = client.post(f"/api/v1/projects/{project_id}/runs", json={"kind": "mock_generation"})
    job_id = response.json()["job_id"]

    response = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert response.status_code == 202
    assert response.json()["status"] == "cancelled"


def test_get_missing_resources_404(client):
    assert client.get("/api/v1/projects/nonexistent").status_code == 404
    assert client.get("/api/v1/jobs/nonexistent").status_code == 404
    assert client.get("/api/v1/runs/nonexistent").status_code == 404
    response = client.get("/api/v1/projects/nonexistent")
    assert response.json()["detail"]["code"] == "not_found"
