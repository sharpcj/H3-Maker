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
    assert body["revision"] == 1
    assert body["status"] == "active"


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
    assert job["project_id"] == project_id
    assert job["run_id"] == body["run_id"]

    run = client.get(f"/api/v1/runs/{body['run_id']}").json()
    assert run["status"] == "queued"
    assert len(run["steps"]) == 1


def test_submit_run_archived_project_blocked(client, project_id):
    client.patch(f"/api/v1/projects/{project_id}", json={"revision": 1, "status": "archived"})
    response = client.post(f"/api/v1/projects/{project_id}/runs", json={"kind": "mock_generation"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "project_not_active"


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
