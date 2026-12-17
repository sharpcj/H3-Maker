"""备份与恢复测试：一致性备份、文件清单、恢复完整性校验与损坏检测。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.backup import create_backup, restore_backup
from app.config import Settings
from app.domain import Asset, Base

_CONTENT = b"fake media bytes" * 64
_DIGEST = hashlib.sha256(_CONTENT).hexdigest()
_ASSET_ID = "a1" * 16
_MANAGED = Path("assets") / _ASSET_ID / f"{_ASSET_ID}.png"


def _make_data(settings: Settings) -> Path:
    data = settings.data_dir
    data.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{data / 'app.db'}")
    Base.metadata.create_all(engine)
    file_path = data / _MANAGED
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(_CONTENT)
    with Session(engine) as session:
        session.add(
            Asset(
                id=_ASSET_ID,
                kind="image",
                managed_path=_MANAGED.as_posix(),
                original_name="x.png",
                size_bytes=len(_CONTENT),
                checksum=_DIGEST,
                source="upload",
            )
        )
        session.commit()
    engine.dispose()
    return data


def _restored_asset(settings: Settings, target: Path) -> Asset | None:
    engine = create_engine(f"sqlite:///{target / 'app.db'}")
    try:
        with Session(engine) as session:
            return session.execute(select(Asset).where(Asset.id == _ASSET_ID)).scalar_one_or_none()
    finally:
        engine.dispose()


def test_backup_writes_manifest_with_checksums(settings: Settings):
    data = _make_data(settings)
    info = create_backup(data)
    backup_dir = Path(info["backup_dir"])
    assert info["files"] == 1
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["files"][0]
    assert entry["path"] == _MANAGED.as_posix()
    assert entry["sha256"] == _DIGEST
    assert (backup_dir / "app.db").exists()
    assert manifest["db_sha256"]


def test_restore_roundtrip_passes_integrity(settings: Settings, tmp_path: Path):
    data = _make_data(settings)
    info = create_backup(data)

    # 源数据损坏（文件被篡改、数据库被删），不影响恢复
    (data / _MANAGED).write_bytes(b"corrupted")
    (data / "app.db").unlink()

    target = tmp_path / "restored"
    report = restore_backup(Path(info["backup_dir"]), target)
    assert report["ok"] is True
    assert report["assets_checked"] == 1
    assert report["mismatches"] == []
    assert (target / _MANAGED).read_bytes() == _CONTENT

    asset = _restored_asset(settings, target)
    assert asset is not None
    assert asset.checksum == _DIGEST


def test_restore_detects_corrupted_file(settings: Settings, tmp_path: Path):
    data = _make_data(settings)
    info = create_backup(data)
    # 篡改备份内的文件，模拟备份目录损坏
    (Path(info["backup_dir"]) / _MANAGED).write_bytes(b"tampered")

    report = restore_backup(Path(info["backup_dir"]), tmp_path / "restored")
    assert report["ok"] is False
    assert any("校验和不符" in message for message in report["mismatches"])


def test_prune_keeps_latest_only(settings: Settings):
    data = _make_data(settings)
    for name in ("b1", "b2", "b3"):
        create_backup(data, dest=data / "backups" / name, keep=2)
    remaining = sorted(p.name for p in (data / "backups").iterdir() if p.is_dir())
    assert remaining == ["b2", "b3"]