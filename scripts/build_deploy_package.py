"""生成部署压缩包 liyuan-finder.zip（不含真实密钥与隐私数据）。

打包内容：源码、脚本、知识库、配置示例、部署文档、模拟测试数据。
排除：.env、.venv/、data/*.db、backups/、.cache/、reports/（大体积图表）、
      .git/、__pycache__/、真实业务数据（data/*.json 的正式记录）。

用法：python scripts/build_deploy_package.py [--output liyuan-finder.zip]
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]

# 需要包含的顶层目录/文件
INCLUDE_TOP = {
    "app.py",
    "test_api.py",
    "test_deploy.py",
    "requirements.txt",
    ".env.example",
    ".gitignore",
    "DEPLOY.md",
    "liyuan-finder.service",
    "README.md",
    "scripts",
    "knowledge",
    "tests",
    "assets",
    "images",
}

# 递归排除的目录
EXCLUDE_DIRS = {
    "__pycache__",
    ".git",
    ".venv",
    ".venv310",
    ".cache",
    ".workbuddy",
    "backups",
    "restricted",
    "reports",
    ".pytest_cache",
    ".mypy_cache",
}

# 排除的敏感文件
EXCLUDE_FILES = {
    ".env",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "*.lock",
}


def _excluded(name: str) -> bool:
    for pattern in EXCLUDE_FILES:
        if pattern.startswith("*"):
            if name.endswith(pattern[1:]):
                return True
        elif name == pattern:
            return True
    return False


def build(output: Path) -> list[str]:
    included: list[str] = []
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for top in sorted(INCLUDE_TOP):
            path = BASE_DIR / top
            if not path.exists():
                continue
            if path.is_file():
                if _excluded(path.name):
                    continue
                zf.write(path, path.relative_to(BASE_DIR).as_posix())
                included.append(path.relative_to(BASE_DIR).as_posix())
            else:
                for file in path.rglob("*"):
                    if not file.is_file():
                        continue
                    rel = file.relative_to(BASE_DIR)
                    parts = rel.parts
                    if any(part in EXCLUDE_DIRS for part in parts):
                        continue
                    if _excluded(file.name):
                        continue
                    # 排除正式业务数据（data/*.json 真实记录），只保留 tests/data 模拟数据
                    if parts and parts[0] == "data":
                        continue
                    zf.write(file, rel.as_posix())
                    included.append(rel.as_posix())
    return included


def main() -> int:
    parser = argparse.ArgumentParser(description="生成部署压缩包")
    parser.add_argument("--output", default="liyuan-finder.zip")
    args = parser.parse_args()
    output = BASE_DIR / args.output
    included = build(output)
    print(f"已生成部署包：{output}")
    print(f"共打包 {len(included)} 个文件；已排除 .env、数据库、缓存、真实业务数据。")
    # 校验：压缩包内不应出现 .env 或 .db
    with zipfile.ZipFile(output) as zf:
        names = zf.namelist()
        sensitive = [n for n in names if n.endswith(".env") or n.endswith(".db") or n.endswith(".db-wal") or n.endswith(".db-shm")]
        if sensitive:
            print("警告：压缩包内仍包含敏感文件：", sensitive)
            return 1
    print("校验通过：压缩包不含 .env 或数据库文件。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
