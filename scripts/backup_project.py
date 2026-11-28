"""项目快照备份：复制源代码、配置与业务数据，生成哈希清单与恢复说明。

设计约束：
1. 永不递归备份 backups/ 目录自身，避免备份套备份；
2. 私密数据（联系人别名、验证特征答案）只进 restricted/ 子目录，并在清单中标记，
   脚本不回显其内容，只记录哈希；
3. 只读取现有文件，不修改、不删除任何业务记录；
4. 拷贝后逐个校验 SHA256，与源文件不一致则整体判定失败。

用法：
    python scripts/backup_project.py --label pre_upgrade
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
BACKUP_DIR = BASE_DIR / "backups"
LOCAL_TZ = None

# 目录级排除：任何层级命中即跳过
EXCLUDED_DIRS = {
    "backups", ".workbuddy", "__pycache__", ".git", ".idea", ".vscode",
    "reports", "baseline", ".pytest_cache", ".mypy_cache",
}
# 文件级排除：缓存、锁文件与临时文件不属于业务数据
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".lock", ".tmp"}
# 待备份的源目录与配置
SOURCE_DIRS = ("scripts", "tests", "knowledge", "images")
SOURCE_FILES = ("requirements.txt", "README.md")
ROOT_GLOBS = ("*.zip",)
# 业务数据：整体视为私密，落到 restricted/data
DATA_DIR = "data"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _skip_file(path: Path) -> bool:
    return path.suffix.casefold() in EXCLUDED_SUFFIXES or path.name.startswith(".~")


def _iter_source_files():
    """遍历待备份的源文件，返回 (相对路径, 分类)。"""
    for name in SOURCE_DIRS:
        root = BASE_DIR / name
        if not root.is_dir():
            continue
        category = {"scripts": "source", "tests": "test", "knowledge": "knowledge", "images": "asset"}[name]
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(BASE_DIR)
            if any(part in EXCLUDED_DIRS for part in relative.parts):
                continue
            if _skip_file(path):
                continue
            yield relative, category
    for name in SOURCE_FILES:
        path = BASE_DIR / name
        if path.is_file() and not _skip_file(path):
            yield Path(name), "config"
    for pattern in ROOT_GLOBS:
        for path in sorted(BASE_DIR.glob(pattern)):
            if path.is_file():
                yield Path(path.name), "package"


def _iter_data_files():
    """业务数据文件，全部标记为私密。"""
    root = BASE_DIR / DATA_DIR
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file() and not _skip_file(path):
            yield path.relative_to(BASE_DIR)


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    if "private" in target.parts or "restricted" in target.parts:
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass


def _restrict(directory: Path) -> None:
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass


def create_backup(label: str) -> dict:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target_root = BACKUP_DIR / f"{stamp}_{label}"
    if target_root.exists():
        raise SystemExit(f"备份目录已存在，拒绝覆盖：{target_root}")
    target_root.mkdir(parents=True)
    entries = []

    for relative, category in _iter_source_files():
        destination = target_root / "source" / relative
        _copy(BASE_DIR / relative, destination)
        entries.append({
            "path": relative.as_posix(),
            "backup_path": destination.relative_to(target_root).as_posix(),
            "category": category,
            "size": destination.stat().st_size,
            "sha256": _sha256(destination),
            "source_sha256": _sha256(BASE_DIR / relative),
        })

    data_root = target_root / "restricted" / "data"
    for relative in _iter_data_files():
        destination = target_root / "restricted" / relative
        _copy(BASE_DIR / relative, destination)
        entries.append({
            "path": relative.as_posix(),
            "backup_path": destination.relative_to(target_root).as_posix(),
            "category": "data_private",
            "size": destination.stat().st_size,
            "sha256": _sha256(destination),
            "source_sha256": _sha256(BASE_DIR / relative),
            "sensitive": True,
            "note": "含联系人别名或验证特征答案，仅限本机使用，禁止公开或提交到仓库",
        })
    if data_root.exists():
        _restrict(data_root)
        _restrict(target_root / "restricted")

    mismatched = [entry["path"] for entry in entries if entry["sha256"] != entry["source_sha256"]]
    total_bytes = sum(entry["size"] for entry in entries)
    manifest = {
        "label": label,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "project_root": str(BASE_DIR),
        "backup_root": str(target_root),
        "python": ".".join(str(part) for part in __import__("sys").version_info[:3]),
        "file_count": len(entries),
        "total_bytes": total_bytes,
        "source_count": sum(1 for entry in entries if not entry.get("sensitive")),
        "private_count": sum(1 for entry in entries if entry.get("sensitive")),
        "excluded": {
            "directories": sorted(EXCLUDED_DIRS),
            "files": sorted(EXCLUDED_SUFFIXES),
        },
        "verified": not mismatched,
        "mismatched": mismatched,
        "entries": entries,
    }
    (target_root / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (target_root / "README.md").write_text(_readme(manifest), encoding="utf-8")
    return manifest


def _readme(manifest: dict) -> str:
    lines = [
        "# 荔园寻物通升级前备份",
        "",
        f"- **备份时间**：{manifest['created_at']}",
        f"- **备份目录**：`{manifest['backup_root']}`",
        f"- **文件总数**：{manifest['file_count']}（源码/配置/测试 {manifest['source_count']} 个，业务数据 {manifest['private_count']} 个）",
        f"- **总大小**：{manifest['total_bytes']} 字节",
        f"- **哈希校验**：{'全部一致' if manifest['verified'] else '存在不一致，需重新备份'}",
        "",
        "## 目录说明",
        "",
        "| 路径 | 内容 | 是否私密 |",
        "|---|---|---|",
        "| `source/scripts/` | 业务脚本 | 否 |",
        "| `source/tests/` | 单元测试、集成测试与实验脚本 | 否 |",
        "| `source/knowledge/` | 类别与校区知识库 | 否 |",
        "| `source/images/` | 非敏感图片资源 | 否 |",
        "| `source/requirements.txt`、`source/README.md` | 环境配置与项目说明 | 否 |",
        "| `source/*.zip` | 六个技能的分发包 | 否 |",
        "| `restricted/data/` | 正式业务数据（失物/拾物/认领/通知/验证特征） | **是** |",
        "",
        "## 排除项",
        "",
        f"- 目录：{'、'.join(manifest['excluded']['directories'])}",
        f"- 文件后缀：{'、'.join(manifest['excluded']['files'])}",
        "",
        "`backups/` 自身被排除，因此本备份不会递归包含历史备份；`reports/` 与 `baseline/` 属于可再生成的派生产物，未纳入本次备份。",
        "",
        "## 恢复方式",
        "",
        "```bash",
        "# 1) 恢复源代码、配置与知识库（覆盖同名文件）",
        "cp -r source/. ../../   # 在备份目录内执行，目标为项目根目录",
        "",
        "# 2) 恢复正式业务数据（私密，仅限本机）",
        "cp -r restricted/data/. ../../data/",
        "```",
        "",
        "## 隐私提示",
        "",
        "`restricted/` 含联系人别名与私有验证特征答案，仅用于本机故障恢复。禁止将 `restricted/` 内容公开、上传或提交到代码仓库；`MANIFEST.json` 只记录文件哈希与大小，不含任何业务内容。",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="备份荔园寻物通项目")
    parser.add_argument("--label", default="manual", help="备份标签，会拼接到时间戳后")
    args = parser.parse_args()
    manifest = create_backup(args.label)
    print(json.dumps({
        "success": manifest["verified"],
        "status": "backup_created" if manifest["verified"] else "backup_hash_mismatch",
        "backup_root": manifest["backup_root"],
        "file_count": manifest["file_count"],
        "source_count": manifest["source_count"],
        "private_count": manifest["private_count"],
        "total_bytes": manifest["total_bytes"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
