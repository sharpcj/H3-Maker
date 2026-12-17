"""备份与恢复命令行工具（技术方案第 10 节：一致性备份 + 文件清单 + 恢复校验）。

用法（在仓库根或 backend/ 下运行均可）：
  uv run python scripts/backup.py                      # 备份到 data/backups/<时间戳>/
  uv run python scripts/backup.py --dest DIR           # 指定备份目录
  uv run python scripts/backup.py --keep 5             # 保留最近 5 份（默认 7）
  uv run python scripts/backup.py --restore DIR        # 恢复：写回当前数据目录并校验
  uv run python scripts/backup.py --restore DIR --target OTHER_DATA_DIR
  uv run python scripts/backup.py --restore DIR --force  # 目标有服务运行时也强行覆盖（慎用）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.backup import create_backup, restore_backup  # noqa: E402
from app.config import get_settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="H3 Maker 数据备份与恢复")
    parser.add_argument("--dest", type=Path, default=None, help="备份目录（默认 data/backups/<时间戳>）")
    parser.add_argument("--keep", type=int, default=7, help="保留最近几份备份（默认 7，0 表示不清理）")
    parser.add_argument("--restore", type=Path, default=None, help="从该备份目录恢复")
    parser.add_argument("--target", type=Path, default=None, help="恢复目标数据目录（默认当前配置的数据目录）")
    parser.add_argument("--force", action="store_true", help="目标数据目录有服务运行时也恢复（可能损坏运行中数据）")
    args = parser.parse_args()

    settings = get_settings()

    if args.restore:
        target = args.target or settings.data_dir
        report = restore_backup(args.restore, target, force=args.force)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    info = create_backup(settings.data_dir, dest=args.dest, keep=args.keep)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())