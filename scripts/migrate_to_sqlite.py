"""幂等迁移脚本：把现有 JSON 业务数据迁移到 SQLite。

迁移后 SQLite 是唯一生产业务数据源；JSON 文件保留为只读参考（不会被删除），
但业务读写全部经 SQLite。

用法：
    python scripts/migrate_to_sqlite.py                 # 迁移 formal 数据（data/*.json -> data/liyuan.db）
    python scripts/migrate_to_sqlite.py --mode test    # 迁移测试数据（tests/data/*.json -> tests/data/liyuan_test.db）
    python scripts/migrate_to_sqlite.py --check        # 仅校验，不写入

特性：
- 幂等：可重复执行，已存在的 key 不重复写入、不覆盖。
- 只迁移白名单内的 7 个业务文件；knowledge/ 等非业务文件不受影响。
- 不读取、不触碰 .env 与任何密钥。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR / "scripts"))

import db  # noqa: E402

# 与 common.py 的白名单保持一致
BUSINESS_FILES = [
    "lost_items.json",
    "found_items.json",
    "claims.json",
    "notifications.json",
    "private/verification.json",
    "private/security_audit.json",
    "private/staff_tokens.json",
]


def _json_root(mode: str) -> Path:
    return BASE_DIR / "tests" / "data" if mode == "test" else BASE_DIR / "data"


def _db_file(mode: str) -> Path:
    return _json_root(mode) / ("liyuan.db" if mode == "formal" else "liyuan_test.db")


def run(mode: str, check_only: bool = False) -> dict:
    json_root = _json_root(mode)
    db_file = _db_file(mode)
    db.init_db(db_file)

    # 预检查：确认每个业务文件是否可解析
    precheck = {}
    for filename in BUSINESS_FILES:
        path = json_root / filename
        if not path.is_file():
            precheck[filename] = "missing"
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
            precheck[filename] = "ok"
        except (OSError, json.JSONDecodeError) as exc:
            precheck[filename] = f"error: {exc}"

    if check_only:
        return {"mode": mode, "db_file": str(db_file), "check": precheck, "migrated": False}

    report = db.migrate_from_json(json_root, db_file)
    return {
        "mode": mode,
        "db_file": str(db_file),
        "check": precheck,
        "migrated": True,
        "report": report,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移 JSON 业务数据到 SQLite（幂等）")
    parser.add_argument("--mode", choices=["formal", "test"], default="formal")
    parser.add_argument("--check", action="store_true", help="仅校验 JSON 可读性，不写入")
    args = parser.parse_args()

    result = run(args.mode, check_only=args.check)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
