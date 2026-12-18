"""测试基础设施。

注意：必须在导入 app 模块前把数据目录指到临时位置，
避免 app.main 模块级 create_app() 在仓库根写入 data/。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="h3maker-test-"))
os.environ.setdefault("H3MAKER_DATA_DIR", str(_TMP))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.domain import Base  # noqa: E402
from app.main import create_app  # noqa: E402
from app.scheduler import JobScheduler  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture()
def app(settings: Settings):
    application = create_app(settings)
    Base.metadata.create_all(application.state.db.engine)
    return application


@pytest.fixture()
def client(app) -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def scheduler(app, settings: Settings) -> JobScheduler:
    return JobScheduler(app.state.db, settings)


@pytest.fixture()
def cover_asset_id(client, scheduler) -> str:
    """一张角色参考图的素材 ID（创建项目时作为必填封面）。"""
    from app.png_gen import render_png

    character = client.post("/api/v1/characters", json={"name": "封面素材"}).json()
    with tempfile.TemporaryDirectory() as tmp:
        png_path = Path(tmp) / "cover.png"
        render_png(png_path, width=64, height=64, seed=7)
        upload = client.post(
            f"/api/v1/characters/{character['id']}/images",
            files={"file": ("cover.png", png_path.read_bytes(), "image/png")},
        )
    assert upload.status_code == 201
    return upload.json()["asset_id"]


@pytest.fixture()
def project_id(client, cover_asset_id) -> str:
    response = client.post(
        "/api/v1/projects",
        json={"name": "测试项目", "description": "测试", "cover_asset_id": cover_asset_id},
    )
    assert response.status_code == 201
    return response.json()["id"]
