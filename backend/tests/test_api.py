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


def test_list_projects_pagination(client, project_id):
    client.post("/api/v1/projects", json={"name": "第二个项目"})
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
    assert body["status"] == "audio_analysis"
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
