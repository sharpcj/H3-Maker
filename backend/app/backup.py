"""备份与恢复（技术方案第 10 节：备份使用 SQLite 一致性备份并同步文件清单，恢复后检查资产完整性）。

- ``create_backup``：用 SQLite Online Backup API 生成一致的 app.db（服务运行中也可安全备份），
  复制受管文件并写入 manifest.json（文件清单 + sha256 + 数据库指纹 + 迁移版本）；
  按保留数量清理旧备份。
- ``restore_backup``：将备份写回目标数据目录；恢复前检测目标是否有运行中的服务，
  恢复后逐条用库内 checksum 校验资产文件完整性。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from .domain import Asset

# 备份包含的受管目录；logs/tmp/backups 与数据库文件本身不同步进清单
MANAGED_DIRS = ("assets", "projects", "jobs", "renders")
MANIFEST_NAME = "manifest.json"


def _sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _managed_files(data_dir: Path) -> list[Path]:
    files: list[Path] = []
    for sub in MANAGED_DIRS:
        base = data_dir / sub
        if base.is_dir():
            files.extend(p for p in sorted(base.rglob("*")) if p.is_file())
    return files


def _alembic_version(db_path: Path) -> str | None:
    if not db_path.exists():
        return None
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("select version_num from alembic_version").fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _prune_backups(data_dir: Path, keep: int) -> None:
    backups = data_dir / "backups"
    if not backups.is_dir():
        return
    entries = sorted((p for p in backups.iterdir() if p.is_dir()), key=lambda p: p.name)
    for stale in entries[:-keep] if keep > 0 else entries:
        shutil.rmtree(stale, ignore_errors=True)


def create_backup(data_dir: Path, dest: Path | None = None, keep: int = 7) -> dict:
    """生成一份备份；返回 {backup_dir, files, alembic_version}。"""
    data_dir = Path(data_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_dir = Path(dest) if dest else data_dir / "backups" / stamp
    backup_dir.mkdir(parents=True, exist_ok=True)

    # 1) SQLite 一致性备份（Online Backup API，WAL 与并发读写下安全）
    src = sqlite3.connect(data_dir / "app.db")
    try:
        dst = sqlite3.connect(backup_dir / "app.db")
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()

    # 2) 受管文件 + 清单
    entries = []
    for path in _managed_files(data_dir):
        rel = path.relative_to(data_dir)
        target = backup_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        entries.append(
            {"path": rel.as_posix(), "size": path.stat().st_size, "sha256": _sha256_file(path)}
        )

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "app": "H3 Maker",
        "alembic_version": _alembic_version(backup_dir / "app.db"),
        "db_sha256": _sha256_file(backup_dir / "app.db"),
        "files": entries,
    }
    (backup_dir / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _prune_backups(data_dir, keep)
    return {"backup_dir": str(backup_dir), "files": len(entries), "alembic_version": manifest["alembic_version"]}


def _target_busy(lock_path: Path) -> bool:
    """目标数据目录是否被运行中的服务占用（尝试非阻塞获取调度器锁）。"""
    if not lock_path.exists():
        return False
    fd = os.open(lock_path, os.O_RDWR)
    try:
        if sys.platform == "win32":  # pragma: no cover - 平台分支
            import msvcrt

            try:
                msvcrt.locking(fd, msvcrt.LK_NLCK, 1)
                return False
            except OSError:
                return True
        else:
            import fcntl

            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except OSError:
                return True
    finally:
        os.close(fd)


def restore_backup(backup_dir: Path, target_data_dir: Path, force: bool = False) -> dict:
    """从备份目录恢复数据，返回完整性报告 {ok, assets_checked, mismatches}。"""
    backup_dir = Path(backup_dir)
    target = Path(target_data_dir)
    manifest = json.loads((backup_dir / MANIFEST_NAME).read_text(encoding="utf-8"))

    if not force and _target_busy(target / "scheduler.lock"):
        raise RuntimeError(
            f"目标数据目录有运行中的服务：{target}。请先停止服务，或加 --force 强行覆盖。"
        )

    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_dir / "app.db", target / "app.db")

    for entry in manifest["files"]:
        src = backup_dir / entry["path"]
        dst = target / entry["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # 恢复后完整性检查：数据库指纹 + 逐条资产 checksum
    mismatches: list[str] = []
    if _sha256_file(target / "app.db") != manifest.get("db_sha256"):
        mismatches.append("app.db 指纹与清单不符")

    checked = 0
    engine = create_engine(f"sqlite:///{target / 'app.db'}")
    try:
        with Session(engine) as session:
            for asset in session.execute(select(Asset)).scalars():
                checked += 1
                file_path = target / asset.managed_path
                if not file_path.exists():
                    mismatches.append(f"缺失资产文件：{asset.managed_path}")
                elif asset.checksum and _sha256_file(file_path) != asset.checksum:
                    mismatches.append(f"校验和不符：{asset.managed_path}")
    finally:
        engine.dispose()

    return {"ok": not mismatches, "assets_checked": checked, "mismatches": mismatches}