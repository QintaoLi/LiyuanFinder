"""生成 v1 匹配算法冻结基线：快照源码、黄金用例与参数清单。

运行：python baseline/build_baseline.py

产物：
  baseline/matcher_v1/match_items.py   与 baseline/matcher_v1/common.py  逐字节冻结
  baseline/golden_cases.json           黄金用例及 v1 期望分数
  baseline/baseline_manifest.json      哈希、权重、阈值、口径说明

说明：黄金用例的期望分数由冻结后的快照自身计算，因此该文件既是「v1 当时的结果记录」，
也是 2.0 的对照基准；快照文件哈希记录在清单中，任何改动都会被 --verify 发现。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

BASELINE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASELINE_DIR.parent
SNAPSHOT_DIR = BASELINE_DIR / "matcher_v1"
SOURCE_SCRIPTS = PROJECT_ROOT / "scripts"
FROZEN_FILES = ("match_items.py", "common.py")

sys.path.insert(0, str(SNAPSHOT_DIR))

LOST_BASE = {
    "id": "L900001", "type": "lost", "status": "open",
    "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "Apple",
    "location": {"campus": "粤海校区", "zone": "图书馆区", "place": "图书馆", "floor": "3楼"},
    "event_time": "2026-11-25T14:30:00+08:00",
    "description": "黑色iPhone手机，带透明保护壳，屏幕有一道细划痕。",
}
FOUND_BASE = {
    "id": "F900001", "type": "found", "status": "open",
    "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "Apple",
    "location": {"campus": "粤海校区", "zone": "图书馆区", "place": "图书馆", "floor": "3楼"},
    "event_time": "2026-11-25T15:10:00+08:00",
    "description": "在图书馆三楼拾到黑色苹果手机一部，带透明保护壳。",
}


def _case(case_id, note, lost_patch=None, found_patch=None):
    lost = json.loads(json.dumps(LOST_BASE, ensure_ascii=False))
    found = json.loads(json.dumps(FOUND_BASE, ensure_ascii=False))
    for patch, target in ((lost_patch or {}, lost), (found_patch or {}, found)):
        for key, value in patch.items():
            target[key] = value
    return {"id": case_id, "note": note, "lost": lost, "found": found}


def build_cases() -> list[dict]:
    return [
        _case("G01", "五维完全一致：同类同色同地点同品牌，拾取晚 40 分钟"),
        _case("G02", "同类不同子类：手机 vs 耳机", found_patch={"subcategory": "耳机", "description": "拾到黑色苹果耳机一副。"}),
        _case("G03", "跨校区：粤海 vs 丽湖",
              found_patch={"location": {"campus": "丽湖校区", "zone": "图书馆区", "place": "图书馆", "floor": "3楼"}}),
        _case("G04", "相近色：深灰 vs 银色", lost_patch={"color": "深灰色"}, found_patch={"color": "银色"}),
        _case("G05", "颜色不一致：黑 vs 白", found_patch={"color": "白色"}),
        _case("G06", "时间冲突：拾取早于丢失 3 天",
              found_patch={"event_time": "2026-11-22T10:00:00+08:00"}),
        _case("G07", "仅日期且同日：按整天区间相容",
              lost_patch={"event_time": "2026-11-25"}, found_patch={"event_time": "2026-11-25"}),
        _case("G08", "仅日期且早一日：判为时间冲突",
              lost_patch={"event_time": "2026-11-25"}, found_patch={"event_time": "2026-11-24"}),
        _case("G09", "缺失维度：颜色、品牌、描述均缺失",
              lost_patch={"color": "", "brand": "", "description": ""},
              found_patch={"color": "", "brand": "", "description": ""}),
        _case("G10", "信息不足：仅类别与时间可用",
              lost_patch={"color": "", "brand": "", "description": "", "location": {}},
              found_patch={"color": "", "brand": "", "description": "", "location": {}}),
        _case("G11", "模糊时间区间重叠",
              lost_patch={"event_time": "2026-11-25T14:00:00+08:00~2026-11-25T16:00:00+08:00"},
              found_patch={"event_time": "2026-11-25T15:30:00+08:00"}),
        _case("G12", "描述同义词：遗失 vs 捡到",
              lost_patch={"description": "遗失黑色iPhone手机，带透明保护壳。"},
              found_patch={"description": "捡到黑色iPhone手机，带透明保护壳。"}),
        _case("G13", "楼层不同：3 楼 vs 5 楼", found_patch={"location": {"campus": "粤海校区", "zone": "图书馆区", "place": "图书馆", "floor": "5楼"}}),
        _case("G14", "品牌中英文同义：苹果 vs Apple", lost_patch={"brand": "苹果"}),
        _case("G15", "地点别名：北馆 vs 图书馆",
              lost_patch={"location": {"campus": "粤海校区", "zone": "图书馆区", "place": "北馆", "floor": "3楼"}}),
    ]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    for name in FROZEN_FILES:
        shutil.copy2(SOURCE_SCRIPTS / name, SNAPSHOT_DIR / name)
    (SNAPSHOT_DIR / "__init__.py").write_text(
        '"""v1 匹配算法冻结快照（请勿修改；改动会使基线失去可比性）。"""\n', encoding="utf-8"
    )

    for module_name in ("match_items", "common"):
        module = sys.modules.get(module_name)
        if module is not None and Path(getattr(module, "__file__", "")).resolve().parent != SNAPSHOT_DIR:
            del sys.modules[module_name]

    import common as snapshot_common  # noqa: E402
    import match_items as snapshot_match  # noqa: E402

    # 快照按自身位置推导项目路径，这里统一指向真实项目根目录，以便读取 knowledge/。
    snapshot_common.BASE_DIR = PROJECT_ROOT
    snapshot_common.DATA_DIR = PROJECT_ROOT / "data"
    snapshot_common.TEST_DATA_DIR = PROJECT_ROOT / "tests" / "data"
    snapshot_common.IMAGES_DIR = PROJECT_ROOT / "images"
    snapshot_common.REPORTS_DIR = PROJECT_ROOT / "reports"
    snapshot_common._knowledge_cache.clear()

    cases = build_cases()
    for case in cases:
        result = snapshot_match.calculate_match(case["lost"], case["found"])
        case["expected"] = {
            "score": result["score"],
            "match_level": result["match_level"],
            "effective_weight": result["effective_weight"],
            "excluded": result["excluded"],
            "compared_dimensions": sorted(result["compared_dimensions"]),
            "breakdown": {
                name: value["similarity"] for name, value in result["breakdown"].items()
            },
        }
        case["expected_baseline_keyword_score"] = snapshot_match.baseline_keyword_match(
            case["lost"], case["found"]
        )["score"]

    golden = {
        "version": "v1",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "description": "v1 多维度加权匹配算法的黄金用例；分数由冻结快照计算，作为 2.0 对比与回归基准。",
        "tolerance": 1e-9,
        "case_count": len(cases),
        "cases": cases,
    }
    golden_path = BASELINE_DIR / "golden_cases.json"
    golden_path.write_text(json.dumps(golden, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "baseline": "matcher_v1",
        "created_at": golden["created_at"],
        "project_root": str(PROJECT_ROOT),
        "python": ".".join(str(part) for part in sys.version_info[:3]),
        "frozen_files": [
            {
                "path": f"baseline/matcher_v1/{name}",
                "source": f"scripts/{name}",
                "sha256": sha256_file(SNAPSHOT_DIR / name),
                "source_sha256": sha256_file(SOURCE_SCRIPTS / name),
                "identical_to_source": sha256_file(SNAPSHOT_DIR / name) == sha256_file(SOURCE_SCRIPTS / name),
                "size": (SNAPSHOT_DIR / name).stat().st_size,
            }
            for name in FROZEN_FILES
        ],
        "algorithm": {
            "name": "多维度加权匹配（确定性规则，非 Embedding）",
            "weights": snapshot_match.WEIGHTS,
            "weight_groups": snapshot_match.WEIGHT_GROUPS,
            "location_subweights": snapshot_match.LOCATION_SUBWEIGHTS,
            "minimum_effective_weight": snapshot_match.MIN_EFFECTIVE_WEIGHT,
            "time_decay_hours": snapshot_match.TIME_DECAY_HOURS,
            "time_conflict_hours": snapshot_match.TIME_CONFLICT_HOURS,
            "time_similarity_formula": "exp(-delta_t / 72)，delta_t 为小时",
            "match_level_thresholds": {
                "high": 85, "possible": 65, "low": 40,
                "insufficient_information": "有效权重 < 0.60 时优先标记",
            },
            "category_scores": {"same_subcategory": 1.0, "same_category_only": 0.7, "same_category_diff_sub": 0.5, "different": 0.0},
            "semantic_model_note": snapshot_match.SEMANTIC_MODEL_NOTE,
            "baseline_keyword_algorithm": {
                "fields": list(snapshot_match.BASELINE_FIELDS),
                "score": "失物字段字面命中率（0-100），无同义词/模糊/时间推理",
            },
        },
        "golden_cases": {
            "path": "baseline/golden_cases.json",
            "sha256": sha256_file(golden_path),
            "case_count": len(cases),
            "tolerance": golden["tolerance"],
        },
        "usage": {
            "verify": "python baseline/run_baseline.py --verify",
            "score": "python baseline/run_baseline.py --input-file <pairs.json>",
        },
    }
    (BASELINE_DIR / "baseline_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "success": True,
        "status": "baseline_built",
        "snapshot": str(SNAPSHOT_DIR),
        "golden_cases": len(cases),
        "identical_to_source": [item["identical_to_source"] for item in manifest["frozen_files"]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
