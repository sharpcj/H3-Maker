"""全局配置框架（M0）。

环境变量前缀 H3MAKER_，例如 H3MAKER_DATA_DIR=/path/to/data。
后续能力（服务地址、并发上限等）在对应模块实施时在此扩展。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 仓库根目录（backend/ 的上一级）
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="H3MAKER_",
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "H3 Maker"
    api_host: str = "127.0.0.1"
    api_port: int = 8737

    # 数据目录：数据库、受管文件、日志均在其下；默认仓库根 data/
    data_dir: Path = REPO_ROOT / "data"

    # 前端构建产物目录；存在时由 FastAPI 同源提供静态资源
    static_dir: Path | None = None

    # Worker 调度参数
    worker_poll_interval: float = 0.5
    worker_lease_seconds: float = 30.0
    worker_heartbeat_interval: float = 5.0
    worker_max_concurrent_jobs: int = 2
    worker_id: str | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    def ensure_data_dirs(self) -> None:
        """创建受管目录骨架（storage 模块后续细化清理策略）。"""
        for sub in ("assets", "projects", "jobs", "renders", "logs", "tmp"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
