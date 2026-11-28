"""数据库初始化与备份工具。

用法：
    python scripts/init_db.py                    # 初始化 formal 库（幂等建表）
    python scripts/init_db.py --mode test        # 初始化测试库
    python scripts/init_db.py --backup           # 备份 formal 库到 backups/
    python scripts/init_db.py --backup --mode test

说明：
- 建表幂等，可重复执行。
- 备份使用 SQLite 在线备份 API，生成一致性快照，文件名带时间戳。
- 不读取、不触碰 .env 与任何密钥。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR / "scripts"))

import db  # noqa: E402

_LOCAL_TZ = timezone(__import__("datetime").timedelta(hours=8))


def _db_file(mode: str) -> Path:
    root = BASE_DIR / "tests" / "data" if mode == "test" else BASE_DIR / "data"
    return root / ("liyuan.db" if mode == "formal" else "liyuan_test.db")


def main() -> int:
    parser = argparse.ArgumentParser(description="数据库初始化与备份")
    parser.add_argument("--mode", choices=["formal", "test"], default="formal")
    parser.add_argument("--backup", action="store_true", help="备份数据库到 backups/")
    args = parser.parse_args()

    db_file = _db_file(args.mode)
    db.init_db(db_file)
    print(json.dumps({"status": "initialized", "db_file": str(db_file)}, ensure_ascii=False, indent=2))

    if args.backup:
        backup_dir = BASE_DIR / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(_LOCAL_TZ).strftime("%Y%m%d_%H%M%S")
        dest = backup_dir / f"liyuan_{args.mode}_{timestamp}.db"
        db.backup(dest, db_file)
        print(json.dumps({"status": "backed_up", "backup_file": str(dest)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
