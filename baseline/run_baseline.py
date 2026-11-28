"""v1 基线匹配算法的加载、打分与回归校验入口。

用途：
  1. 2.0 开发期间随时调用 v1 算法对同一批样本打分，与新版结果做同口径对比；
  2. `--verify` 用黄金用例校验冻结快照未被改动，保证对比实验的基准稳定。

用法：
  python baseline/run_baseline.py --verify
  python baseline/run_baseline.py --input '{"pairs":[{ "lost": {...}, "found": {...} }]}'
  python baseline/run_baseline.py --input-file baseline/pairs.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

BASELINE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASELINE_DIR.parent
SNAPSHOT_DIR = BASELINE_DIR / "matcher_v1"
GOLDEN_PATH = BASELINE_DIR / "golden_cases.json"
MANIFEST_PATH = BASELINE_DIR / "baseline_manifest.json"

if not SNAPSHOT_DIR.is_dir():
    raise SystemExit(f"缺少冻结快照：{SNAPSHOT_DIR}，请先运行 python baseline/build_baseline.py")


def load_baseline():
    """以独立模块方式加载冻结快照，并把项目路径指回真实项目根目录。"""
    if str(SNAPSHOT_DIR) not in sys.path:
        sys.path.insert(0, str(SNAPSHOT_DIR))
    for module_name in ("match_items", "common"):
        module = sys.modules.get(module_name)
        if module is not None and Path(getattr(module, "__file__", "")).resolve().parent != SNAPSHOT_DIR:
            del sys.modules[module_name]
    import common as snapshot_common
    import match_items as snapshot_match

    snapshot_common.BASE_DIR = PROJECT_ROOT
    snapshot_common.DATA_DIR = PROJECT_ROOT / "data"
    snapshot_common.TEST_DATA_DIR = PROJECT_ROOT / "tests" / "data"
    snapshot_common.IMAGES_DIR = PROJECT_ROOT / "images"
    snapshot_common.REPORTS_DIR = PROJECT_ROOT / "reports"
    snapshot_common._knowledge_cache.clear()
    return snapshot_match


def score_pairs(pairs: list[dict]) -> list[dict]:
    """对 (lost, found) 对打分；字段口径与 scripts/match_items.py 完全一致。"""
    snapshot = load_baseline()
    results = []
    for index, pair in enumerate(pairs, start=1):
        lost = pair.get("lost") or {}
        found = pair.get("found") or {}
        weighted = snapshot.calculate_match(lost, found)
        keyword = snapshot.baseline_keyword_match(lost, found)
        results.append({
            "index": index,
            "pair_id": pair.get("id") or f"P{index:03d}",
            "weighted": {
                "score": weighted["score"],
                "match_level": weighted["match_level"],
                "effective_weight": weighted["effective_weight"],
                "excluded": weighted["excluded"],
                "breakdown": {
                    name: value["similarity"] for name, value in weighted["breakdown"].items()
                },
            },
            "baseline_keyword": {
                "score": keyword["score"],
                "matched_count": keyword["matched_count"],
                "keyword_total": keyword["keyword_total"],
            },
        })
    return results


def verify() -> dict:
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    snapshot = load_baseline()
    mismatches = []
    tolerance = float(golden.get("tolerance", 1e-9))
    for case in golden["cases"]:
        result = snapshot.calculate_match(case["lost"], case["found"])
        expected = case["expected"]
        differences = []
        if abs(result["score"] - expected["score"]) > tolerance:
            differences.append(f"score {result['score']} != {expected['score']}")
        for field in ("match_level", "excluded"):
            if result[field] != expected[field]:
                differences.append(f"{field} {result[field]} != {expected[field]}")
        if abs(result["effective_weight"] - expected["effective_weight"]) > tolerance:
            differences.append(f"effective_weight {result['effective_weight']} != {expected['effective_weight']}")
        if differences:
            mismatches.append({"case": case["id"], "differences": differences})
    hash_issues = []
    for item in manifest["frozen_files"]:
        path = PROJECT_ROOT / item["path"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != item["sha256"]:
            hash_issues.append({"path": item["path"], "expected": item["sha256"], "actual": digest})
    golden_digest = hashlib.sha256(GOLDEN_PATH.read_bytes()).hexdigest()
    return {
        "success": not mismatches and not hash_issues,
        "status": "verified" if not mismatches and not hash_issues else "baseline_changed",
        "baseline": manifest["baseline"],
        "case_count": len(golden["cases"]),
        "mismatched_cases": mismatches,
        "hash_issues": hash_issues,
        "golden_cases_sha256_unchanged": golden_digest == manifest["golden_cases"]["sha256"],
        "message": "冻结快照与黄金用例一致，可作为 2.0 对比基准。" if not mismatches and not hash_issues
        else "基线已被改动，请从 backups/ 恢复或重新构建基线后再做对比实验。",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="v1 基线匹配算法")
    parser.add_argument("--verify", action="store_true", help="用黄金用例校验冻结快照")
    parser.add_argument("--input", help="JSON 字符串，包含 pairs 数组")
    parser.add_argument("--input-file", help="项目内 UTF-8 JSON 文件")
    args = parser.parse_args()
    if args.verify:
        result = verify()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result["success"] else 1)
    raw = ""
    if args.input_file:
        raw = (PROJECT_ROOT / args.input_file).read_text(encoding="utf-8") if not Path(args.input_file).is_absolute() \
            else Path(args.input_file).read_text(encoding="utf-8")
    elif args.input:
        raw = args.input
    payload = json.loads(raw or "{}")
    pairs = payload.get("pairs") if isinstance(payload, dict) else None
    if not isinstance(pairs, list) or not pairs:
        raise SystemExit("输入需包含非空的 pairs 数组")
    print(json.dumps({
        "success": True,
        "algorithm": "matcher_v1",
        "results": score_pairs(pairs),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
