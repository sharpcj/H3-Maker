"""存储模块（M0 骨架）：受管目录布局与文件寻址。

目录约定见技术方案第 10 节。文件名使用内部 ID，原始名称仅作为元数据。
"""

from __future__ import annotations

from pathlib import Path

from .config import Settings


class Storage:
    def __init__(self, settings: Settings) -> None:
        self.root = settings.data_dir
        settings.ensure_data_dirs()

    @property
    def assets(self) -> Path:
        return self.root / "assets"

    def project_dir(self, project_id: str) -> Path:
        path = self.root / "projects" / project_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def job_dir(self, job_id: str) -> Path:
        path = self.root / "jobs" / job_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def logs_dir(self) -> Path:
        return self.root / "logs"

    def tmp_dir(self) -> Path:
        return self.root / "tmp"
