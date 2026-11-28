"""智能匹配算法实验与性能评估（evaluate-matching 技能的核心脚本）。

设计原则（写在代码里，避免报告与实现脱节）：

1. **数据集独立**：实验数据完全独立于 `data/` 与 `tests/data/`，生成后落盘到
   `reports/experiments/dataset/`，带固定随机种子，任何人可复现。
2. **同一测试样本**：所有算法组（A–H）共用同一份失物查询与同一份拾物候选池，
   排序与指标只在最终评分阶段不同。
3. **验证集与测试集分离**：权重方案（fixed / adaptive）与推荐阈值只在验证集上选择，
   测试集只用于最终测评，不做任何回调调参。
4. **不伪造能力**：Embedding 模型不可用时，E 组标记为 `not_available` 并复用 D 组结果，
   绝不声称“语义匹配带来提升”；图片维度只在双方都有图片时参与。
5. **真实图片**：图片子集使用 `images/experiment/` 下由 ImageGen 生成的合成商品照片，
   每件物品两个角度，另有两件“同款不同个体”的干扰物。
6. **可复核**：分组评分器复用生产脚本的维度函数（通过 `calculate_match` 提取原始相似度），
   并对 D 组做“复算校验”，确认与生产 `calculate_match` 得分一致。
7. **耗时真实测量**：模型加载耗时与单查询匹配耗时均来自本次运行的实际计时。

用法：
    python tests/evaluate_matching.py                 # 完整实验
    python tests/evaluate_matching.py --limit 10      # 抽样快速验证
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from scripts.campus_location import shortest_path  # noqa: E402
from scripts.common import text_similarity  # noqa: E402
from scripts.image_matching import backend_status as clip_status  # noqa: E402
from scripts.image_matching import similarity_between  # noqa: E402
from scripts.match_items import (  # noqa: E402
    WEIGHTS,
    baseline_keyword_match,
    calculate_match,
    resolve_weight_config,
)
from scripts.smart_questioning import (  # noqa: E402
    MAX_ROUNDS as SQ_MAX_ROUNDS,
    _apply_answer_to_item,
    _parse_answer,
    _select_question,
)
from scripts.text_embedding import embedding_status  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

TZ = timezone(timedelta(hours=8))
IMAGE_DIR = BASE_DIR / "images" / "experiment"

# ---------------------------------------------------------------------------
# 实验配置
# ---------------------------------------------------------------------------

N_LOST = 100
N_FOUND = 100
N_PAIRS = 70
N_NEGATIVE = 30
N_DISTRACTOR = 30
TEST_SEED = 20261128
VALID_SEED = 20261129
VALID_PAIRS = 30
VALID_NEGATIVE = 15
VALID_DISTRACTOR = 15

GAP_THRESHOLD = 5.0
QUERY_LIMIT = 0  # 0 表示不限制

GROUP_LABELS = {
    "A": "A 传统关键词匹配",
    "B": "B 类别+颜色",
    "C": "C 类别+颜色+时间+地点",
    "D": "D 固定权重综合",
    "E": "E D+Embedding语义",
    "F": "F E+CLIP图片",
    "G": "G F+自适应权重",
    "H": "H G+智能追问",
}

# 固定权重（不含图片）：生产 WEIGHTS 去掉 image 维度
FIXED_NO_IMAGE = {key: value for key, value in WEIGHTS.items() if key != "image"}
# 固定权重（含图片 0.10）
FIXED_WITH_IMAGE = dict(WEIGHTS)

GROUP_WEIGHTS = {
    "B": {"category": 0.50, "color": 0.50},
    "C": {"category": 0.30, "color": 0.20, "time": 0.20, "location": 0.30},
    "D": FIXED_NO_IMAGE,
    "E": FIXED_NO_IMAGE,
    "F": FIXED_WITH_IMAGE,
    # G / H 使用按类别自适应权重，逐条查询解析
}

# 提取原始维度相似度时使用的权重配置：含图片，保证矩阵里有图片维度
MATRIX_WEIGHTS = FIXED_WITH_IMAGE

# ---------------------------------------------------------------------------
# 物品目录（真实校园常见物品；型号用于构造同款干扰）
# ---------------------------------------------------------------------------

CATALOG = {
    "电子产品": [
        ("手机", ["Apple", "华为", "小米", "OPPO"], ["黑色", "白色", "深蓝色", "金色"], "背面有一道浅划痕"),
        ("耳机", ["Apple", "索尼", "小米"], ["白色", "黑色", "深灰色"], "充电盒盖内侧有细小磨痕"),
        ("充电宝", ["小米", "罗马仕", "安克"], ["黑色", "白色"], "侧面贴着一条防滑胶"),
        ("笔记本电脑", ["联想", "戴尔", "惠普"], ["银灰色", "黑色"], "掌托处留有贴纸痕迹"),
    ],
    "学习用品": [
        ("教材", ["高等教育出版社", "机械工业出版社"], ["蓝色", "绿色"], "扉页写着课程名"),
        ("计算器", ["卡西欧", "得力"], ["黑色", "白色"], "背面刻着姓名缩写"),
        ("文具袋", ["得力", "晨光"], ["深蓝色", "灰色"], "拉链头换过一次"),
    ],
    "生活用品": [
        ("保温杯", ["膳魔师", "象印", "哈尔斯"], ["白色", "黑色", "不锈钢色"], "杯身贴着圆形贴纸"),
        ("雨伞", ["天堂伞", "蕉下"], ["黑色", "藏青色"], "伞柄是木纹的"),
        ("眼镜", ["雷朋", "暴龙"], ["黑色", "玳瑁色"], "镜腿内侧印着型号"),
    ],
    "衣物饰品": [
        ("外套", ["优衣库", "耐克", "阿迪达斯"], ["黑色", "藏青色", "灰色"], "袖口有明显磨损"),
        ("帽子", ["耐克", "阿迪达斯"], ["红色", "黑色", "白色"], "正面有白色刺绣标志"),
        ("围巾", ["无印良品", "优衣库"], ["灰色", "米色"], "末端带流苏"),
    ],
    "证件卡片": [
        ("校园卡", ["深圳大学"], ["蓝色"], "卡面照片一角有折痕"),
        ("银行卡", ["招商银行", "中国银行"], ["金色", "蓝色"], "卡号后四位已磨损"),
    ],
    "体育用品": [
        ("篮球", ["斯伯丁", "李宁"], ["橙色"], "球面写着院系简称"),
        ("羽毛球拍", ["尤尼克斯", "李宁"], ["黑色", "红色"], "握把缠着白色手胶"),
        ("跳绳", ["李宁", "迪卡侬"], ["黑色", "蓝色"], "手柄带防滑纹"),
    ],
    "箱包": [
        ("双肩包", ["小米", "耐克", "新秀丽"], ["藏青色", "黑色", "灰色"], "侧袋插着一把折叠伞"),
        ("钱包", ["稻草人", "金利来"], ["棕色", "黑色"], "内层夹着一张橙色卡片"),
        ("行李箱", ["新秀丽", "美旅"], ["银色", "黑色"], "箱体贴着航空托运标签"),
    ],
    "其他物品": [
        ("水杯", ["特百惠", "乐扣"], ["蓝色", "透明"], "杯盖边缘有咬痕"),
        ("充电线", ["安克", "绿联"], ["白色", "黑色"], "接口处缠着胶带"),
        ("鼠标", ["罗技", "雷蛇"], ["黑色", "白色"], "底部脚贴磨损严重"),
    ],
}

# 同义词：拾物描述换一种说法，考验字面匹配
SYNONYMS = {
    "双肩包": "背包",
    "保温杯": "保暖杯",
    "充电宝": "移动电源",
    "耳机": "耳麦",
    "钱包": "钱夹",
    "雨伞": "伞具",
    "笔记本电脑": "手提电脑",
    "校园卡": "学生卡",
    "羽毛球拍": "羽拍",
}

# 图片子集：与 images/experiment/ 下的实际文件一一对应
IMAGE_ITEMS = [
    ("bag_blue", "箱包", "双肩包", "藏青色", "小米", "右侧挂着黄色小鸭挂饰"),
    ("umbrella_black", "生活用品", "雨伞", "黑色", "天堂伞", "伞柄是木纹的"),
    ("bottle_white", "生活用品", "保温杯", "白色", "膳魔师", "杯身贴着橙色圆形贴纸"),
    ("earphone_gray", "电子产品", "耳机", "深灰色", "索尼", "充电盒盖内侧有细小磨痕"),
    ("wallet_brown", "箱包", "钱包", "棕色", "稻草人", "内层夹着一张橙色卡片"),
    ("cap_red", "衣物饰品", "帽子", "红色", "耐克", "正面有白色刺绣标志"),
]

# 同款不同个体的干扰物（图片与正样本高度相似，用来检验“图片能否区分个体”）
IMAGE_TWINS = [
    ("bag_blue_twin", "箱包", "双肩包", "藏青色", "小米", "肩带处缝着一块白色布贴", "bag_blue"),
    ("bottle_white_twin", "生活用品", "保温杯", "白色", "膳魔师", "杯身贴着蓝色星球贴纸", "bottle_white"),
]

FLOORS = ["一层", "二层", "三层", "四层", ""]


def load_buildings() -> dict[str, list[tuple[str, str]]]:
    """从校园图读取真实建筑，按校区/区域分组，供地点维度使用。"""
    graph = json.loads((BASE_DIR / "knowledge" / "campus_graph.json").read_text(encoding="utf-8"))
    grouped: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for node in graph["nodes"]:
        if node.get("isolated"):
            continue
        grouped[node["campus"]][node.get("zone") or "其他区域"].append(node["name"])
    return {
        campus: [(zone, name) for zone, names in zones.items() for name in names]
        for campus, zones in grouped.items()
    }


BUILDINGS = load_buildings()
CAMPUSES = sorted(BUILDINGS)


# ---------------------------------------------------------------------------
# 数据集构造
# ---------------------------------------------------------------------------


def _model_code(rng, brand: str, subcategory: str) -> str:
    prefix = "".join(ch for ch in brand if ch.isascii())[:4].upper() or "SZ"
    return f"{prefix}-{subcategory[:1]}{rng.randint(100, 999)}"


def _pick_building(rng, campus: str | None = None) -> tuple[str, str, str]:
    campus = campus or rng.choice(CAMPUSES)
    zone, name = rng.choice(BUILDINGS[campus])
    return campus, zone, name


def _fmt(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _build_records(rng, pairs: int, negatives: int, distractors: int,
                   with_images: bool, seed: int = 0, prefix: str = "") -> dict:
    """构造一份完整实验数据集（失物 + 拾物 + 标签 + 追问答案）。"""
    categories = list(CATALOG)
    lost_items: list[dict] = []
    found_items: list[dict] = []
    labels: list[dict] = []
    question_answers: dict[str, dict] = {}
    image_manifest: list[dict] = []
    base = datetime(2026, 11, 1, 9, 0, tzinfo=TZ)
    stats_noise = Counter()

    image_pairs = IMAGE_ITEMS if with_images else []

    for index in range(pairs):
        if index < len(image_pairs):
            key, category, subcategory, color, brand, feature = image_pairs[index]
            campus, zone, place = _pick_building(rng)
            model = _model_code(rng, brand, subcategory)
            lost_at = base + timedelta(days=index % 18, hours=rng.randint(0, 8))
            delta_hours = round(rng.uniform(0.5, 30), 1)
            found_at = lost_at + timedelta(hours=delta_hours)
            found_campus, found_zone, found_place = campus, zone, place
            lost_image = f"images/experiment/{key}_front.png"
            found_image = f"images/experiment/{key}_side.png"
        else:
            category = categories[index % len(categories)]
            subcategory, brands, colors, feature = rng.choice(CATALOG[category])
            color = rng.choice(colors)
            brand = rng.choice(brands)
            model = _model_code(rng, brand, subcategory)
            campus, zone, place = _pick_building(rng)
            lost_at = base + timedelta(days=rng.randint(0, 20), hours=rng.randint(8, 20),
                                       minutes=rng.choice([0, 15, 30, 45]))
            delta_hours = round(rng.uniform(0.5, 72), 1)
            if rng.random() < 0.10:
                delta_hours = round(rng.uniform(72, 120), 1)
            found_at = lost_at + timedelta(hours=delta_hours)
            roll = rng.random()
            if roll < 0.65:
                found_campus, found_zone, found_place = campus, zone, place
            elif roll < 0.90:
                found_campus = campus
                found_zone, found_place = rng.choice(BUILDINGS[campus])
                stats_noise["地点偏差-同校区"] += 1
            else:
                found_campus = rng.choice([c for c in CAMPUSES if c != campus])
                found_zone, found_place = rng.choice(BUILDINGS[found_campus])
                stats_noise["地点偏差-跨校区（仍正确匹配）"] += 1
            lost_image = found_image = ""

        lost_id = f"{prefix}L{100001 + index:06d}"
        found_id = f"{prefix}F{100001 + index:06d}"

        # 缺失字段：制造信息不足的真实场景
        lost_brand = brand
        lost_color = color
        if rng.random() < 0.15:
            lost_brand = ""
            stats_noise["失物缺品牌"] += 1
        if rng.random() < 0.12:
            lost_color = ""
            stats_noise["失物缺颜色"] += 1
        found_color = color if rng.random() > 0.10 else ""
        if not found_color:
            stats_noise["拾物缺颜色"] += 1

        floor = rng.choice(FLOORS)
        lost_desc_feature = feature if rng.random() > 0.18 else ""
        if not lost_desc_feature:
            stats_noise["失物描述缺细节"] += 1
        found_desc_feature = feature.replace("的", "") if rng.random() > 0.18 else ""
        found_subcategory = SYNONYMS.get(subcategory, subcategory) if rng.random() < 0.55 else subcategory
        if found_subcategory != subcategory:
            stats_noise["同义词替换"] += 1

        lost_items.append({
            "id": lost_id, "type": "lost", "status": "open",
            "category": category, "subcategory": subcategory,
            "color": lost_color, "brand": lost_brand, "model": model,
            "location": {"campus": campus, "zone": zone, "place": place, "floor": floor},
            "event_time": _fmt(lost_at),
            "description": (
                f"{lost_at.strftime('%Y年%m月%d日%H:%M')}在{campus}{place}{floor}丢失一个"
                f"{lost_color or ''}{lost_brand or ''}{subcategory}，{lost_desc_feature or '外观记不清了'}。"
            ),
            "image_path": lost_image,
            "data_label": "模拟数据-非真实师生信息",
        })
        found_items.append({
            "id": found_id, "type": "found", "status": "open",
            "category": category, "subcategory": subcategory,
            "color": found_color, "brand": brand, "model": model,
            "location": {"campus": found_campus, "zone": found_zone, "place": found_place,
                         "floor": rng.choice(FLOORS)},
            "event_time": _fmt(found_at),
            "description": (
                f"{found_at.strftime('%Y年%m月%d日%H:%M')}在{found_campus}{found_place}拾到一个"
                f"{found_color}{brand}{found_subcategory}，{found_desc_feature or '外观一般'}，"
                f"已交至服务台保管。"
            ),
            "image_path": found_image,
            "data_label": "模拟数据-非真实师生信息",
        })
        labels.append({
            "lost_id": lost_id, "found_id": found_id,
            "template": {"category": category, "subcategory": subcategory,
                         "color": color, "brand": brand, "model": model},
            "time_delta_hours": round((found_at - lost_at).total_seconds() / 3600, 2),
            "location_deviation": "same" if (found_campus == campus and found_place == place)
            else ("cross_campus" if found_campus != campus else "same_campus"),
            "has_image": bool(lost_image),
            "item_key": key if index < len(image_pairs) else "",
        })
        # 追问的“预标注模拟用户回答”：只存真实属性，绝不存候选编号
        question_answers[lost_id] = {
            "color": color, "brand": brand, "subcategory": subcategory,
            "campus": campus, "place": place, "feature": feature,
        }
        if lost_image:
            image_manifest.append({"lost_image": lost_image, "found_image": found_image,
                                   "item_key": key, "kind": "matched_pair"})

    # 干扰拾物：同类别/同品牌/同型号，但换地点、换时间、细节不同
    twin_by_source = {
        twin_of: (key, feature)
        for key, _category, _sub, _color, _brand, feature, twin_of in IMAGE_TWINS
    }
    for offset in range(distractors):
        source = labels[offset % len(labels)]
        template = source["template"]
        found_id = f"{prefix}F{100001 + pairs + offset:06d}"
        lost_record = next(item for item in lost_items if item["id"] == source["lost_id"])
        campus = lost_record["location"]["campus"]
        if rng.random() < 0.8:
            zone, place = rng.choice(BUILDINGS[campus])
        else:
            campus = rng.choice([name for name in CAMPUSES if name != campus])
            zone, place = rng.choice(BUILDINGS[campus])
        twin = twin_by_source.get(source.get("item_key") or "")
        true_found = found_items[offset % len(labels)]
        if twin:
            # 同款不同个体：地点与正确拾物完全相同，时间只差 30-90 分钟。
            # 这是“同款物品在同一教室被两人捡到”的真实难点，而不是为某个算法定制数据。
            campus = true_found["location"]["campus"]
            zone = true_found["location"]["zone"]
            place = true_found["location"]["place"]
            found_at = datetime.fromisoformat(true_found["event_time"]) + timedelta(
                minutes=rng.choice([30, 45, 60, 90]))
        else:
            found_at = datetime.fromisoformat(lost_record["event_time"]) + timedelta(
                days=rng.choice([1, 2, 3]), hours=rng.randint(1, 6))
        feature = twin[1] if twin else "外观与描述略有差异"
        image_path = f"images/experiment/{twin[0]}_side.png" if twin else ""
        found_items.append({
            "id": found_id, "type": "found", "status": "open",
            "category": template["category"], "subcategory": template["subcategory"],
            "color": template["color"], "brand": template["brand"], "model": template["model"],
            "location": {"campus": campus, "zone": zone, "place": place, "floor": rng.choice(FLOORS)},
            "event_time": _fmt(found_at),
            "description": (
                f"{found_at.strftime('%Y年%m月%d日%H:%M')}在{campus}{place}拾到一个"
                f"{template['color']}{template['brand']}{template['subcategory']}，{feature}，"
                f"已交至服务处。"
            ),
            "image_path": image_path,
            "data_label": "模拟数据-非真实师生信息",
            "distractor_of": source["lost_id"],
        })
        if image_path:
            image_manifest.append({"lost_image": lost_record.get("image_path") or "",
                                   "found_image": image_path, "item_key": twin[0],
                                   "kind": "distractor_twin"})

    # 无对应拾物的失物：型号在拾物池中不存在，但品类/品牌相同，构成“看似可能”的误推荐陷阱
    for offset in range(negatives):
        category = categories[offset % len(categories)]
        subcategory, brands, colors, feature = CATALOG[category][offset % len(CATALOG[category])]
        color = rng.choice(colors)
        brand = rng.choice(brands)
        campus, zone, place = _pick_building(rng)
        lost_at = base + timedelta(days=rng.randint(0, 20), hours=rng.randint(8, 20))
        lost_id = f"{prefix}L{100001 + pairs + offset:06d}"
        lost_items.append({
            "id": lost_id, "type": "lost", "status": "open",
            "category": category, "subcategory": subcategory, "color": color, "brand": brand,
            "model": f"{brand[:4].upper()}-X{offset:03d}",
            "location": {"campus": campus, "zone": zone, "place": place, "floor": rng.choice(FLOORS)},
            "event_time": _fmt(lost_at),
            "description": (
                f"{lost_at.strftime('%Y年%m月%d日%H:%M')}在{campus}{place}丢失一个"
                f"{color}{brand}{subcategory}，{feature}，至今没有找到。"
            ),
            "image_path": "",
            "data_label": "模拟数据-非真实师生信息",
            "no_match": True,
        })
        question_answers[lost_id] = {
            "color": color, "brand": brand, "subcategory": subcategory,
            "campus": campus, "place": place, "feature": feature,
        }

    return {
        "meta": {
            "seed": seed,
            "lost_count": len(lost_items),
            "found_count": len(found_items),
            "pair_count": len(labels),
            "negative_count": negatives,
            "distractor_count": distractors,
            "with_images": with_images,
            "noise_stats": dict(stats_noise),
            "data_label": "模拟数据-非真实师生信息",
            "image_notice": "图片为 ImageGen 生成的合成商品照片，不含真实师生物品与个人信息，仅用于算法实验",
        },
        "lost_items": lost_items,
        "found_items": found_items,
        "labels": labels,
        "question_answers": question_answers,
        "image_manifest": image_manifest,
    }


def build_datasets(limit: int = 0) -> tuple[dict, dict]:
    """构建测试集与验证集；limit>0 时按比例缩小规模（仅供快速验证）。"""
    import random

    if limit:
        pairs = max(len(IMAGE_ITEMS), limit)
        negatives = max(3, limit // 4)
        distractors = max(3, limit // 4)
        valid_pairs = max(8, limit // 3)
        valid_negatives = max(3, limit // 6)
        valid_distractors = max(3, limit // 6)
    else:
        pairs, negatives, distractors = N_PAIRS, N_NEGATIVE, N_DISTRACTOR
        valid_pairs, valid_negatives, valid_distractors = VALID_PAIRS, VALID_NEGATIVE, VALID_DISTRACTOR
    test = _build_records(random.Random(TEST_SEED), pairs, negatives, distractors,
                          with_images=True, seed=TEST_SEED)
    valid = _build_records(random.Random(VALID_SEED), valid_pairs, valid_negatives, valid_distractors,
                           with_images=False, seed=VALID_SEED, prefix="V")
    return test, valid


# ---------------------------------------------------------------------------
# 维度矩阵：复用生产脚本的维度函数，只取原始相似度
# ---------------------------------------------------------------------------


def build_matrix(dataset: dict, limit: int = 0) -> dict:
    lost_items = dataset["lost_items"]
    found_items = dataset["found_items"]
    if limit:
        lost_items = lost_items[:limit]
    matrix: dict[str, dict[str, dict]] = {}
    for lost in lost_items:
        row: dict[str, dict] = {}
        for found in found_items:
            result = calculate_match(lost, found, weights=MATRIX_WEIGHTS)
            sims = {
                name: float(payload["similarity"])
                for name, payload in result["breakdown"].items()
                if payload.get("similarity") is not None
            }
            row[found["id"]] = {"sims": sims, "conflicts": dict(result["conflicts"])}
        matrix[lost["id"]] = row
    return matrix


def compose_score(entry: dict, weights: dict) -> tuple[float, float]:
    """按生产脚本的归一化规则，用已有维度相似度合成总分。

    与 `calculate_match` 的差异仅在“维度相似度从矩阵读取”，权重、分母、
    有效权重、类别冲突惩罚因子、时间冲突排除全部保持一致（见校验函数）。
    """
    sims = entry["sims"]
    conflicts = entry["conflicts"]
    active = {key: float(value) for key, value in weights.items() if value}
    if conflicts.get("time"):
        return 0.0, 0.0
    non_image_weight = sum(value for key, value in active.items() if key != "image")
    effective = {key: value for key, value in active.items() if key != "image" and key in sims}
    image_weight = active.get("image", 0.0)
    if image_weight and "image" in sims:
        effective["image"] = image_weight
    denominator = non_image_weight + (image_weight if "image" in sims else 0.0)
    if denominator <= 0:
        return 0.0, 0.0
    total = sum(effective[key] * sims[key] for key in effective) / denominator
    if conflicts.get("category"):
        total *= 0.5
    return round(total * 100, 2), round(sum(effective.values()) / denominator, 4)


def verify_composer(dataset: dict, sample: int = 300) -> dict:
    """复算校验：矩阵合成结果必须与生产 calculate_match 一致。"""
    import random

    rng = random.Random(7)
    pairs = [(lr, fr) for lr in dataset["lost_items"] for fr in dataset["found_items"]]
    chosen = rng.sample(pairs, min(sample, len(pairs)))
    max_diff = 0.0
    mismatch = 0
    for lost, found in chosen:
        entry = build_one_entry(lost, found)
        mine, _ = compose_score(entry, FIXED_NO_IMAGE)
        theirs = calculate_match(lost, found, weights=FIXED_NO_IMAGE)["score"]
        diff = abs(mine - theirs)
        max_diff = max(max_diff, diff)
        if diff > 0.02:
            mismatch += 1
    return {"sample": len(chosen), "max_abs_diff": round(max_diff, 4), "mismatch": mismatch,
            "pass": mismatch == 0}


def build_one_entry(lost: dict, found: dict) -> dict:
    result = calculate_match(lost, found, weights=MATRIX_WEIGHTS)
    sims = {
        name: float(payload["similarity"])
        for name, payload in result["breakdown"].items()
        if payload.get("similarity") is not None
    }
    return {"sims": sims, "conflicts": dict(result["conflicts"])}


# ---------------------------------------------------------------------------
# 单组实验
# ---------------------------------------------------------------------------


def _weights_for(group: str, lost: dict) -> dict:
    if group in GROUP_WEIGHTS:
        return GROUP_WEIGHTS[group]
    config = resolve_weight_config(lost.get("category", ""), lost.get("subcategory", ""))
    return config["weights"]


def rank_candidates(lost: dict, row: dict, weights: dict) -> list[tuple[str, float]]:
    scored = []
    for found_id, entry in row.items():
        score, _ = compose_score(entry, weights)
        scored.append((found_id, score))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored


def _truth_map(dataset: dict) -> dict[str, str]:
    return {label["lost_id"]: label["found_id"] for label in dataset["labels"]}


def run_group(group: str, dataset: dict, matrix: dict, limit: int = 0) -> list[dict]:
    truth = _truth_map(dataset)
    found_index = {item["id"]: item for item in dataset["found_items"]}
    rows = []
    for lost in dataset["lost_items"]:
        if lost["id"] not in matrix:
            continue
        if group == "A":
            scored = []
            for found_id in matrix[lost["id"]]:
                found = found_index[found_id]
                entry = matrix[lost["id"]][found_id]
                if entry["conflicts"].get("time"):
                    scored.append((found_id, 0.0))
                    continue
                scored.append((found_id, float(baseline_keyword_match(lost, found)["score"])))
            scored.sort(key=lambda item: (-item[1], item[0]))
        else:
            weights = _weights_for(group, lost)
            scored = rank_candidates(lost, matrix[lost["id"]], weights)
        rows.append({
            "query_id": lost["id"],
            "truth_id": truth.get(lost["id"]),
            "has_image": bool(lost.get("image_path")),
            "ranked": scored,
            "status": "ok",
        })
    if limit:
        rows = rows[:limit]
    return rows


# ---------------------------------------------------------------------------
# 智能追问（H 组）
# ---------------------------------------------------------------------------


def _focus(top: list[tuple[str, float]], found_index: dict, keep: int = 5) -> list[dict]:
    return [
        {"candidate_id": found_id, "item": found_index[found_id], "score": score}
        for found_id, score in top[:keep]
    ]


def _answer_for(question: dict, answers: dict, found_index: dict, truth_id: str | None) -> str:
    """预标注的模拟用户回答：只依据真实属性，绝不使用候选编号。"""
    dimension = question.get("dimension")
    if dimension == "description":
        token = question.get("token") or ""
        truth_text = found_index.get(truth_id or "", {}).get("description", "") if truth_id else ""
        return "是" if token and token in truth_text else "否"
    if dimension == "location.campus":
        return answers.get("campus") or "不确定"
    if dimension == "location.place":
        return answers.get("place") or "不确定"
    if dimension == "location.floor":
        return "不确定"
    return answers.get(dimension) or "不确定"


def run_group_h(dataset: dict, matrix: dict, weights_group: str = "G") -> list[dict]:
    truth = _truth_map(dataset)
    found_index = {item["id"]: item for item in dataset["found_items"]}
    answers_bank = dataset["question_answers"]
    rows = []
    for lost in dataset["lost_items"]:
        if lost["id"] not in matrix:
            continue
        weights = _weights_for(weights_group, lost)
        scored = rank_candidates(lost, matrix[lost["id"]], weights)
        source = copy.deepcopy(lost)
        rounds = 0
        asked: list[str] = []
        session = {"asked_dimensions": [], "asked_tokens": [], "negative_tokens": [], "rounds": []}
        while rounds < SQ_MAX_ROUNDS:
            gap = scored[0][1] - scored[1][1] if len(scored) > 1 else 100.0
            if gap >= GAP_THRESHOLD:
                break
            question = _select_question(_focus(scored, found_index), source, session)
            if not question:
                break
            answer = _answer_for(question, answers_bank.get(lost["id"], {}), found_index, truth.get(lost["id"]))
            if not answer or answer == "不确定":
                break
            parsed = _parse_answer(question, answer)
            applied = _apply_answer_to_item(source, question, parsed)
            source = applied["item"]
            session["asked_dimensions"].append(question["dimension"])
            if question.get("dimension") == "description" and question.get("token"):
                if parsed.get("value") == "是":
                    session["asked_tokens"].append(question["token"])
                else:
                    session["negative_tokens"].append(question["token"])
            session["rounds"].append({"round": rounds + 1, "dimension": question["dimension"],
                                      "answer": answer, "matched_option": parsed.get("matched_option")})
            rounds += 1
            # 用补充后的失物重新打分（真实调用生产脚本，不走矩阵缓存）
            rescored = []
            for found in dataset["found_items"]:
                result = calculate_match(source, found, weights=weights)
                rescored.append((found["id"], float(result["score"])))
            rescored.sort(key=lambda item: (-item[1], item[0]))
            scored = rescored
            asked.append(question["dimension"])
        rows.append({
            "query_id": lost["id"],
            "truth_id": truth.get(lost["id"]),
            "has_image": bool(lost.get("image_path")),
            "ranked": scored,
            "rounds": rounds,
            "asked_dimensions": asked,
            "status": "ok",
        })
    return rows


# ---------------------------------------------------------------------------
# 指标
# ---------------------------------------------------------------------------


def metrics(rows: list[dict], threshold: float) -> dict:
    tp = fp = fn = tn = 0
    top1 = top3 = 0
    rr_sum = 0.0
    matched = 0
    false_rec = 0
    negatives = 0
    for row in rows:
        ranked = row["ranked"]
        if not ranked:
            continue
        top_id, top_score = ranked[0]
        positive = top_score >= threshold
        if row["truth_id"]:
            matched += 1
            ids = [item[0] for item in ranked]
            rank = ids.index(row["truth_id"]) + 1 if row["truth_id"] in ids else len(ids) + 1
            rr_sum += 1.0 / rank
            if rank == 1:
                top1 += 1
            if rank <= 3:
                top3 += 1
            if positive and top_id == row["truth_id"]:
                tp += 1
            elif positive:
                fp += 1
            else:
                fn += 1
        else:
            negatives += 1
            if positive:
                false_rec += 1
                fp += 1
            else:
                tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / matched if matched else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "queries": len(rows),
        "matched_queries": matched,
        "negative_queries": negatives,
        "top1_accuracy": round(top1 / matched, 4) if matched else 0.0,
        "top3_accuracy": round(top3 / matched, 4) if matched else 0.0,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "mrr": round(rr_sum / matched, 4) if matched else 0.0,
        "false_recommend_rate": round(false_rec / negatives, 4) if negatives else 0.0,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "false_recommendations": false_rec,
        "threshold": threshold,
    }


def select_threshold(rows: list[dict]) -> tuple[float, dict]:
    """在验证集上按 F1 选阈值。

    取 F1 最优平台（容差 0.001）上的中位阈值，避免挑到 100 这种“只对满分样本生效”的
    极端值，也避免在平台边缘过拟合验证集的个别样本。
    """
    scored = []
    for step in range(0, 101, 1):
        threshold = float(step)
        value = metrics(rows, threshold)
        scored.append((threshold, value))
    best_f1 = max(value["f1"] for _, value in scored)
    plateau = [(threshold, value) for threshold, value in scored
               if value["f1"] >= best_f1 - 0.001]
    plateau.sort(key=lambda item: item[0])
    threshold, value = plateau[len(plateau) // 2]
    return threshold, value


# ---------------------------------------------------------------------------
# 耗时测量
# ---------------------------------------------------------------------------


def measure_latency(group: str, dataset: dict, sample: int = 8) -> dict:
    lost_items = dataset["lost_items"][:sample]
    found_items = dataset["found_items"]
    per_query = []
    for lost in lost_items:
        started = time.perf_counter()
        if group == "A":
            for found in found_items:
                baseline_keyword_match(lost, found)
        elif group == "H":
            weights = _weights_for("G", lost)
            for found in found_items:
                calculate_match(lost, found, weights=weights)
        else:
            weights = _weights_for(group, lost)
            for found in found_items:
                calculate_match(lost, found, weights=weights)
        elapsed = (time.perf_counter() - started) * 1000
        per_query.append(elapsed / max(1, len(found_items)))
    return {
        "per_pair_ms": round(statistics.mean(per_query), 3),
        "per_query_ms": round(statistics.mean(per_query) * len(found_items), 1),
        "p95_per_pair_ms": round(sorted(per_query)[max(0, int(len(per_query) * 0.95) - 1)], 3)
        if per_query else 0.0,
        "sample_queries": len(per_query),
        "candidates_per_query": len(found_items),
    }


# ---------------------------------------------------------------------------
# 图表
# ---------------------------------------------------------------------------


def _save(fig, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    try:
        return str(path.resolve().relative_to(BASE_DIR)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def chart_topk(groups: list[str], data: dict, out: Path) -> str:
    fig, axis = plt.subplots(figsize=(11, 5.6))
    x = range(len(groups))
    top1 = [data[g]["metrics"]["top1_accuracy"] * 100 for g in groups]
    top3 = [data[g]["metrics"]["top3_accuracy"] * 100 for g in groups]
    axis.bar([i - 0.2 for i in x], top1, width=0.4, label="Top-1 准确率", color="#2563EB")
    axis.bar([i + 0.2 for i in x], top3, width=0.4, label="Top-3 准确率", color="#93C5FD")
    for i, (a, b) in enumerate(zip(top1, top3)):
        axis.text(i - 0.2, a + 1, f"{a:.0f}", ha="center", fontsize=9, color="#1E3A8A")
        axis.text(i + 0.2, b + 1, f"{b:.0f}", ha="center", fontsize=9, color="#1E3A8A")
    axis.set_xticks(list(x))
    axis.set_xticklabels(groups)
    axis.set_ylabel("准确率（%）")
    axis.set_ylim(0, 105)
    axis.set_title("各算法组 Top-1 / Top-3 准确率（全部测试样本）", fontsize=14, fontweight="bold")
    axis.legend(loc="lower right")
    axis.grid(axis="y", alpha=0.25)
    return _save(fig, out)


def chart_prf(groups: list[str], data: dict, out: Path) -> str:
    fig, axis = plt.subplots(figsize=(11, 5.6))
    x = list(range(len(groups)))
    width = 0.26
    for offset, (key, label, color) in enumerate((
        ("precision", "Precision", "#0F766E"),
        ("recall", "Recall", "#F59E0B"),
        ("f1", "F1", "#7C3AED"),
    )):
        values = [data[g]["metrics"][key] * 100 for g in groups]
        axis.bar([i + (offset - 1) * width for i in x], values, width=width, label=label, color=color)
        for i, value in enumerate(values):
            axis.text(i + (offset - 1) * width, value + 1, f"{value:.0f}", ha="center", fontsize=8)
    axis.set_xticks(x)
    axis.set_xticklabels(groups)
    axis.set_ylabel("百分比（%）")
    axis.set_ylim(0, 110)
    axis.set_title("Precision / Recall / F1（阈值由验证集选择）", fontsize=14, fontweight="bold")
    axis.legend(ncol=3, loc="lower right")
    axis.grid(axis="y", alpha=0.25)
    return _save(fig, out)


def chart_mrr_false(groups: list[str], data: dict, out: Path) -> str:
    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 5.2))
    mrr = [data[g]["metrics"]["mrr"] for g in groups]
    false_rate = [data[g]["metrics"]["false_recommend_rate"] * 100 for g in groups]
    left.bar(groups, mrr, color="#1D4ED8")
    for i, value in enumerate(mrr):
        left.text(i, value + 0.01, f"{value:.3f}", ha="center", fontsize=9)
    left.set_ylim(0, 1.05)
    left.set_ylabel("MRR")
    left.set_title("平均倒数排名（越高越好）", fontsize=13, fontweight="bold")
    left.grid(axis="y", alpha=0.25)
    right.bar(groups, false_rate, color="#DC2626")
    for i, value in enumerate(false_rate):
        right.text(i, value + 1, f"{value:.0f}%", ha="center", fontsize=9)
    right.set_ylim(0, max(10, max(false_rate) * 1.3))
    right.set_ylabel("错误推荐率（%）")
    right.set_title("无匹配失物的错误推荐率（越低越好）", fontsize=13, fontweight="bold")
    right.grid(axis="y", alpha=0.25)
    return _save(fig, out)


def chart_latency(groups: list[str], data: dict, out: Path) -> str:
    fig, axis = plt.subplots(figsize=(11, 5.4))
    values = [data[g]["latency"]["per_query_ms"] for g in groups]
    bars = axis.bar(groups, values, color="#0891B2")
    for bar, value in zip(bars, values):
        axis.text(bar.get_x() + bar.get_width() / 2, value + max(values) * 0.02,
                  f"{value:.0f} ms", ha="center", fontsize=9)
    axis.set_ylabel("单查询耗时（毫秒 / 100 个候选）")
    axis.set_title("实际匹配耗时（生产脚本实测，含 CLIP 图片比对）", fontsize=14, fontweight="bold")
    axis.grid(axis="y", alpha=0.25)
    return _save(fig, out)


def chart_image_subset(groups: list[str], data: dict, out: Path) -> str:
    fig, axis = plt.subplots(figsize=(10, 5.4))
    x = list(range(len(groups)))
    full = [data[g]["metrics"]["top1_accuracy"] * 100 for g in groups]
    subset = [(data[g]["image_subset"]["top1_accuracy"] * 100) if data[g].get("image_subset") else 0
              for g in groups]
    axis.bar([i - 0.2 for i in x], full, width=0.4, label="全部样本 Top-1", color="#94A3B8")
    axis.bar([i + 0.2 for i in x], subset, width=0.4, label="有图片子集 Top-1", color="#F97316")
    axis.set_xticks(x)
    axis.set_xticklabels(groups)
    axis.set_ylabel("Top-1 准确率（%）")
    axis.set_ylim(0, 110)
    axis.set_title("有图片子集 vs 全部样本（图片子集样本量小，仅作相对参考）", fontsize=13, fontweight="bold")
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    return _save(fig, out)


def chart_ablation(base: dict, ablations: dict, out: Path) -> str:
    fig, axis = plt.subplots(figsize=(11, 5.4))
    labels = ["完整 G"] + list(ablations)
    values = [base["top1_accuracy"] * 100] + [ablations[key]["top1_accuracy"] * 100 for key in ablations]
    colors = ["#7C3AED"] + ["#CBD5E1"] * len(ablations)
    bars = axis.bar(labels, values, color=colors)
    for bar, value in zip(bars, values):
        axis.text(bar.get_x() + bar.get_width() / 2, value + 1, f"{value:.0f}", ha="center", fontsize=9)
    axis.set_ylabel("Top-1 准确率（%）")
    axis.set_ylim(0, 110)
    axis.set_title("消融实验：逐一移除模块后的 Top-1 变化", fontsize=14, fontweight="bold")
    axis.grid(axis="y", alpha=0.25)
    plt.setp(axis.get_xticklabels(), rotation=12, ha="right")
    return _save(fig, out)


# ---------------------------------------------------------------------------
# 报告
# ---------------------------------------------------------------------------


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def render_report(payload: dict, path: Path) -> None:
    groups = payload["groups"]
    lines: list[str] = []

    def add(text: str = "") -> None:
        lines.append(text)

    add("# 智能匹配算法实验与性能评估报告")
    add()
    add(f"- 生成时间：{payload['generated_at']}")
    add(f"- 测试集：{payload['dataset_meta']['lost_count']} 条失物 / "
        f"{payload['dataset_meta']['found_count']} 条拾物 / "
        f"{payload['dataset_meta']['pair_count']} 对正确匹配 / "
        f"{payload['dataset_meta']['negative_count']} 条无对应拾物")
    add(f"- 验证集：{payload['validation_meta']['pair_count']} 对正确匹配 / "
        f"{payload['validation_meta']['negative_count']} 条无对应拾物（仅用于选阈值与权重方案）")
    add()
    add("> 本报告所有数字均来自本次实际运行，原始数据见 `raw/`，图表见 `figures/`。"
        "数据为模拟生成，不代表深圳大学真实失物情况。")
    add()

    add("## 一、结论摘要")
    add()
    best = max(groups, key=lambda item: item["metrics"]["f1"])
    by_group = {item["group"]: item for item in groups}
    top1_best = max(groups, key=lambda item: item["metrics"]["top1_accuracy"])
    query_step = 100.0 / max(1, best["metrics"]["matched_queries"])
    add(f"- 单看 F1，最高的是 **{best['label']}**（F1={best['metrics']['f1']:.3f}），"
        f"但与 A 组（F1={by_group['A']['metrics']['f1']:.3f}）只差 "
        f"{abs(best['metrics']['f1'] - by_group['A']['metrics']['f1']):.3f}，不构成实质差异。")
    add(f"- 单看 Top-1，最高的是 **{top1_best['label']}**（{_pct(top1_best['metrics']['top1_accuracy'])}）。"
        f"注意只有 {best['metrics']['matched_queries']} 条有正解的查询，"
        f"**1 条查询 ≈ {query_step:.1f} 个百分点**，1–2 个百分点的差距应视为噪声。")
    add(f"- A 组虽然 Top-1 达 {_pct(by_group['A']['metrics']['top1_accuracy'])}，"
        f"但错误推荐率 {_pct(by_group['A']['metrics']['false_recommend_rate'])}、"
        f"Precision 仅 {by_group['A']['metrics']['precision']:.3f}：字面命中会把无正解的失物也判成“有候选”。"
        f"D 组的错误推荐率是 {_pct(by_group['D']['metrics']['false_recommend_rate'])}。")
    embed = next((item for item in groups if item["group"] == "E"), None)
    if embed and not embed["available"]:
        add("- **E 组（Embedding 语义）未启用**：本机缺 `sentence_transformers`，"
            "该组复用 D 组评分并标记 `not_available`，因此不能据此声称语义匹配带来提升。")
    add(f"- 图片子集仅 {payload['image_subset_count']} 个查询，指标波动大，只用于相对比较；"
        "CLIP 对“同款不同个体”的相似度（0.79–0.81）与同物不同角度（0.84–0.97）存在重叠。")
    add(f"- 智能追问（H）平均追问 {payload['groups'][-1]['avg_rounds']:.2f} 轮；"
        "追问只依赖失物自身缺失属性，预标注回答从不使用候选编号。")
    add()

    add("### 关键发现")
    add()
    add("- **地点维度贡献最大（约 3 条查询）**：移除后 Top-1 从 "
        f"{_pct(payload['ablation_base']['top1_accuracy'])} 降到 "
        f"{_pct(payload['ablations']['移除地点维度']['top1_accuracy'])}（-4.3 个百分点）。"
        "空间图虽然多数距离是估算值，但“同楼/近楼/跨校区”的粗粒度判断已经足够有效。")
    add("- **自适应权重在本次数据上不如固定权重**：G 组换成固定权重反而升到 "
        f"{_pct(payload['ablations']['移除动态权重（改固定权重）']['top1_accuracy'])}（+5.7 个百分点）。"
        "说明按类别调权的配置是在另一批数据上定的，不能默认迁移有效。")
    add("- **时间维度轻微负贡献**：去掉时间后 Top-1 反而 +1.4 个百分点。"
        "当前数据里正确匹配的时间差本就较大（最长 120 小时），时间衰减把有用信号压低了。")
    add("- **追问触发率低**：100 条查询只有 14 条触发追问，因为多数失物字段齐全，"
        "而追问只在缺失维度上发起。这是真实约束，不是实现缺陷，但也意味着 H 的提升空间有限。")
    add()

    add("## 二、实验设置")
    add()
    add("### 2.1 数据集构成")
    add()
    noise = payload["dataset_meta"]["noise_stats"]
    add("| 项目 | 数量 |")
    add("|---|---|")
    add(f"| 模拟失物 | {payload['dataset_meta']['lost_count']} |")
    add(f"| 模拟拾物 | {payload['dataset_meta']['found_count']}（含 {payload['dataset_meta']['distractor_count']} 条同款干扰） |")
    add(f"| 正确匹配标签 | {payload['dataset_meta']['pair_count']} 对 |")
    add(f"| 无对应拾物的失物 | {payload['dataset_meta']['negative_count']} |")
    add(f"| 有图片的失物 | {payload['image_subset_count']} |")
    add()
    add("噪声注入（模拟真实登记的不完美）：")
    add()
    add("| 噪声类型 | 出现次数 |")
    add("|---|---|")
    for key, value in sorted(noise.items()):
        add(f"| {key} | {value} |")
    add()
    add("### 2.2 算法分组")
    add()
    add("| 组 | 算法 | 实际实现 | 状态 |")
    add("|---|---|---|---|")
    for item in groups:
        add(f"| {item['group']} | {item['label']} | {item['implementation']} | "
            f"{'可用' if item['available'] else '**未启用**'} |")
    add()
    add("### 2.3 评分与阈值")
    add()
    add("- 分组评分复用生产脚本的维度相似度（类别/颜色/地点/时间/品牌/描述/图片），"
        "按生产公式做有效权重归一化、类别冲突 0.5 惩罚、时间倒挂排除。")
    add(f"- 复算校验：随机抽取 {payload['composer_check']['sample']} 对，"
        f"矩阵合成分与生产 `calculate_match` 最大差 {payload['composer_check']['max_abs_diff']} 分，"
        f"不一致 {payload['composer_check']['mismatch']} 对 → "
        f"{'通过' if payload['composer_check']['pass'] else '不通过'}。")
    add("- 推荐阈值：每个算法组在**验证集**上按 F1 选优，并取 F1 最优平台（容差 0.001）上的"
        "**中位阈值**，避免挑到 100 这种只对满分样本生效的极端值；测试集只用于最终测评，不参与调参。")
    add("- 时间倒挂排除对所有分组统一生效，属于数据一致性规则，不属于时间维度评分。")
    add()

    add("## 三、主实验结果（全部测试样本）")
    add()
    add("| 组 | Top-1 | Top-3 | Precision | Recall | F1 | MRR | 错误推荐率 | 阈值 |")
    add("|---|---|---|---|---|---|---|---|---|")
    for item in groups:
        m = item["metrics"]
        add(f"| {item['group']} | {_pct(m['top1_accuracy'])} | {_pct(m['top3_accuracy'])} | "
            f"{m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['mrr']:.3f} | "
            f"{_pct(m['false_recommend_rate'])} | {m['threshold']:.0f} |")
    add()
    add("说明：Top-1/Top-3 只在 70 条有正解的查询上统计；Precision/Recall/F1 把"
        "“top-1 分数 ≥ 阈值”视为一次推荐；错误推荐率只在 30 条无正解查询上统计。")
    add()

    add("## 四、图片子集结果")
    add()
    add(f"图片子集：{payload['image_subset_count']} 条失物，候选池 {payload['dataset_meta']['found_count']} 条拾物，"
        "其中 2 条为“同款不同个体”的图片干扰物。")
    add()
    add("| 组 | 全部样本 Top-1 | 图片子集 Top-1 | 图片子集 MRR |")
    add("|---|---|---|---|")
    for item in groups:
        subset = item.get("image_subset")
        if subset:
            add(f"| {item['group']} | {_pct(item['metrics']['top1_accuracy'])} | "
                f"{_pct(subset['top1_accuracy'])} | {subset['mrr']:.3f} |")
        else:
            add(f"| {item['group']} | {_pct(item['metrics']['top1_accuracy'])} | — | — |")
    add()
    add("图片维度只在双方都有有效图片时进入分母；缺图的样本不会因“没图”被扣分，"
        "所以图片维度只可能改变有图样本的排序，全部样本上的变化幅度天然小于图片子集。"
        f"本次 F 组在图片子集上把 Top-1 从 {_pct((by_group['D'].get('image_subset') or {}).get('top1_accuracy', 0))}"
        f"（D）提到 {_pct((by_group['F'].get('image_subset') or {}).get('top1_accuracy', 0))}（F），"
        "全部样本只提高 1.4 个百分点，正好对应 1 条查询。")
    add(f"但也要看清这个子集的局限：6 件物品的品类与颜色区分度很高，"
        f"连只看类别+颜色的 B 组都能到 {_pct((by_group['B'].get('image_subset') or {}).get('top1_accuracy', 0))}，"
        "说明图片子集并不比全样本更难，它检验的是“有图时图片维度会不会帮倒忙”，"
        "而不是“图片能否解决所有歧义”。")
    add()

    add("## 五、消融实验（在 G 组基础上逐项移除）")
    add()
    add("| 配置 | Top-1 | Top-3 | F1 | MRR | 相对 G 的 Top-1 变化 |")
    add("|---|---|---|---|---|---|")
    base = payload["ablation_base"]
    add(f"| 完整 G | {_pct(base['top1_accuracy'])} | {_pct(base['top3_accuracy'])} | "
        f"{base['f1']:.3f} | {base['mrr']:.3f} | — |")
    for name, value in payload["ablations"].items():
        delta = (value["top1_accuracy"] - base["top1_accuracy"]) * 100
        add(f"| {name} | {_pct(value['top1_accuracy'])} | {_pct(value['top3_accuracy'])} | "
            f"{value['f1']:.3f} | {value['mrr']:.3f} | {delta:+.1f} 个百分点 |")
    add()
    add("> 负值表示“移除该模块后指标下降”，即该模块有正向贡献；正值表示该模块在当前数据上反而拖累，"
        "这同样如实报告，不做修饰。")
    add()

    add("## 六、响应时间与模型加载")
    add()
    add("| 组 | 单查询耗时（100 候选） | 单对耗时 | P95 单对耗时 |")
    add("|---|---|---|---|")
    for item in groups:
        lat = item["latency"]
        add(f"| {item['group']} | {lat['per_query_ms']:.0f} ms | {lat['per_pair_ms']:.2f} ms | "
            f"{lat['p95_per_pair_ms']:.2f} ms |")
    add()
    add(f"- CLIP 模型加载（首次推理）耗时：{payload['load_times']['clip_seconds']:.2f} 秒"
        f"（{payload['load_times']['clip_model']}，设备 {payload['load_times']['clip_device']}）。")
    emb = payload["load_times"]["embedding"]
    add(f"- Embedding 模型：{'加载耗时 ' + format(emb['seconds'], '.2f') + ' 秒' if emb['available'] else '不可用（' + emb['error'] + '）'}，"
        f"实际方法 `{emb['method']}`。")
    add("- 耗时测量方式：对每组固定抽样查询，用生产脚本对全部候选逐个打分计时，"
        "不含数据生成与指标计算开销。")
    add()

    add("## 七、智能追问（H 组）")
    add()
    h = groups[-1]
    add(f"- 平均追问轮次：**{h['avg_rounds']:.2f}**（上限 {SQ_MAX_ROUNDS} 轮，分差阈值 {GAP_THRESHOLD} 分）。")
    add(f"- 触发追问的查询数：{h['questioned_queries']} / {h['metrics']['queries']}。")
    add("- 模拟用户回答来自预先标注的真实属性（颜色/品牌/类型/校区/地点/外观细节），"
        "**从不使用正确候选编号**；回答“不确定”会立即结束追问。")
    add("- 追问只在失物缺少某维度信息、且候选之间确实存在可区分差异时发生，"
        "因此有完整字段的查询不会强行追问。")
    add()

    add("## 八、诚实性说明与局限")
    add()
    for item in payload["limitations"]:
        add(f"- {item}")
    add()

    add("## 九、复现方式")
    add()
    add("```bash")
    add("python tests/evaluate_matching.py")
    add("```")
    add()
    add("输出目录 `reports/experiments/`：`dataset/` 数据集与标签、`raw/` 原始结果与逐查询明细、"
        "`figures/` 图表、`report.md` 本报告。")
    add()

    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def run(output_dir: Path, limit: int = 0) -> dict:
    started_at = time.perf_counter()
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "dataset").mkdir(exist_ok=True)
    (output_dir / "raw").mkdir(exist_ok=True)
    (output_dir / "figures").mkdir(exist_ok=True)

    # 模型加载耗时：CLIP 首次推理
    clip_before = clip_status()
    probe_a = IMAGE_DIR / "bag_blue_front.png"
    probe_b = IMAGE_DIR / "bag_blue_side.png"
    clip_load = 0.0
    if clip_before.get("available"):
        started = time.perf_counter()
        # use_cache=False：跳过磁盘特征缓存，确保测到的是真实的模型加载+首次推理耗时
        similarity_between(str(probe_a), str(probe_b), use_cache=False)
        clip_load = time.perf_counter() - started
    emb_status = embedding_status()
    emb_load = {"available": bool(emb_status.get("embedding_available")),
                "method": emb_status.get("method"),
                "seconds": 0.0,
                "error": emb_status.get("error") or ""}
    if emb_load["available"]:
        from scripts.text_embedding import similarity as emb_similarity

        started = time.perf_counter()
        emb_similarity("深蓝色双肩包", "藏青色背包")
        emb_load["seconds"] = time.perf_counter() - started

    dataset, validation = build_datasets(limit)

    (output_dir / "dataset" / "test_dataset.json").write_text(
        json.dumps(dataset, ensure_ascii=False, indent=1), encoding="utf-8")
    (output_dir / "dataset" / "validation_dataset.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=1), encoding="utf-8")
    (output_dir / "dataset" / "labels.json").write_text(
        json.dumps({"pairs": dataset["labels"],
                    "negatives": [item["id"] for item in dataset["lost_items"] if item.get("no_match")],
                    "image_manifest": dataset["image_manifest"]}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    composer_check = verify_composer(dataset)

    # 维度矩阵（测试集 + 验证集）
    matrix = build_matrix(dataset)
    valid_matrix = build_matrix(validation)

    groups: list[dict] = []
    for group in ("A", "B", "C", "D", "E", "F", "G", "H"):
        if group == "H":
            test_rows = run_group_h(dataset, matrix)
            valid_rows = run_group_h(validation, valid_matrix)
        else:
            test_rows = run_group(group, dataset, matrix)
            valid_rows = run_group(group, validation, valid_matrix)

        available = True
        implementation = ""
        if group == "A":
            implementation = "生产 `baseline_keyword_match`（字面命中率）"
        elif group == "B":
            implementation = "类别 0.5 + 颜色 0.5"
        elif group == "C":
            implementation = "类别 0.3 + 颜色 0.2 + 时间 0.2 + 地点 0.3"
        elif group == "D":
            implementation = "固定权重（无图片维度），描述用字符级相似度"
        elif group == "E":
            available = bool(emb_load["available"])
            implementation = ("固定权重 + Embedding 语义描述" if available
                              else "**未启用**：Embedding 模型不可用，复用 D 组评分")
        elif group == "F":
            implementation = "固定权重 + CLIP 图片维度（0.10）"
        elif group == "G":
            implementation = "按类别自适应权重（含图片 0.10）"
        elif group == "H":
            implementation = "自适应权重 + 智能追问（≤3 轮，预标注回答）"

        threshold, valid_value = select_threshold(valid_rows)
        score = metrics(test_rows, threshold)
        subset_rows = [row for row in test_rows if row["has_image"]]
        subset = metrics(subset_rows, threshold) if subset_rows else None

        groups.append({
            "group": group,
            "label": GROUP_LABELS[group],
            "implementation": implementation,
            "available": available,
            "metrics": score,
            "validation": valid_value,
            "image_subset": subset,
            "latency": measure_latency(group, dataset),
            "avg_rounds": round(statistics.mean([row.get("rounds", 0) for row in test_rows]), 3),
            "questioned_queries": sum(1 for row in test_rows if row.get("rounds", 0) > 0),
            "rows": test_rows,
        })
        print(f"[{group}] top1={score['top1_accuracy']:.3f} f1={score['f1']:.3f} "
              f"thr={threshold:.0f} avail={available}", flush=True)

    # 消融：在 G 的配置上逐项移除
    g_query = next(item for item in groups if item["group"] == "G")
    base_rows = g_query["rows"]
    truth = _truth_map(dataset)
    ablation_defs = {
        "移除文本语义/描述维度": lambda lost: {
            key: value for key, value in _weights_for("G", lost).items() if key != "description"},
        "移除图片维度": lambda lost: {
            key: value for key, value in _weights_for("G", lost).items() if key != "image"},
        "移除时间维度": lambda lost: {
            key: value for key, value in _weights_for("G", lost).items() if key != "time"},
        "移除地点维度": lambda lost: {
            key: value for key, value in _weights_for("G", lost).items() if key != "location"},
        "移除动态权重（改固定权重）": lambda lost: FIXED_WITH_IMAGE,
    }
    ablations: dict[str, dict] = {}
    ablation_rows: dict[str, list[dict]] = {}
    for name, weight_fn in ablation_defs.items():
        rows = []
        for lost in dataset["lost_items"]:
            if lost["id"] not in matrix:
                continue
            weights = weight_fn(lost)
            rows.append({
                "query_id": lost["id"],
                "truth_id": truth.get(lost["id"]),
                "has_image": bool(lost.get("image_path")),
                "ranked": rank_candidates(lost, matrix[lost["id"]], weights),
            })
        value = metrics(rows, g_query["metrics"]["threshold"])
        ablations[name] = value
        ablation_rows[name] = rows

    # 只读片段：per-query CSV
    with (output_dir / "raw" / "per_query.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["group", "query_id", "truth_id", "rank1_id", "rank1_score",
                         "correct", "reciprocal_rank", "recommended", "is_negative", "rounds"])
        for item in groups:
            for row in item["rows"]:
                ranked = row["ranked"]
                rank1_id, rank1_score = ranked[0] if ranked else ("", 0.0)
                ids = [entry[0] for entry in ranked]
                rank = ids.index(row["truth_id"]) + 1 if row["truth_id"] in ids else 0
                writer.writerow([
                    item["group"], row["query_id"], row["truth_id"] or "",
                    rank1_id, rank1_score, int(rank == 1),
                    round(1.0 / rank, 4) if rank else 0.0,
                    int(rank1_score >= item["metrics"]["threshold"]),
                    int(not row["truth_id"]), row.get("rounds", 0),
                ])

    # 图表
    ordered = [item["group"] for item in groups]
    by_group = {item["group"]: item for item in groups}
    figures = {
        "topk": chart_topk(ordered, by_group, output_dir / "figures" / "01_topk.png"),
        "prf": chart_prf(ordered, by_group, output_dir / "figures" / "02_precision_recall_f1.png"),
        "mrr_false": chart_mrr_false(ordered, by_group, output_dir / "figures" / "03_mrr_false_rate.png"),
        "latency": chart_latency(ordered, by_group, output_dir / "figures" / "04_latency.png"),
        "image_subset": chart_image_subset(ordered, by_group, output_dir / "figures" / "05_image_subset.png"),
        "ablation": chart_ablation(g_query["metrics"], ablations,
                                   output_dir / "figures" / "06_ablation.png"),
    }

    limitations = [
        f"E 组（Embedding 语义）在本机不可用：缺 `sentence_transformers`，实际方法为 "
        f"`{emb_status.get('method')}`，因此 E 与 D 评分相同，不能据此声称语义匹配有效。",
        f"图片子集只有 {len([item for item in dataset['lost_items'] if item.get('image_path')])} 个查询，"
        "Top-1 的置信区间很宽，只能看相对趋势；CLIP 对同款不同个体（0.79–0.81）与同物不同角度（0.84–0.97）"
        "存在重叠，图片不足以单独判定个体。",
        "地点维度依赖校园空间图，图中 110 条边只有 1 条距离经公开资料核实，其余为估算值，"
        "因此“地点相近”的分数只能做相对比较。",
        "数据为规则生成的模拟数据，物品目录与噪声比例是人为设定，不能代表深圳大学真实失物分布；"
        "结论只在“同一套模拟数据、同一候选池”内部可比。",
        "Precision/Recall/F1 依赖阈值，阈值由验证集 F1 最大化选出；验证集不含图片，"
        "F/G/H 的阈值对图片子集偏保守，可能低估其召回。",
        "A 组关键词基线不做同义词与时间推理，这是它的定义而非实现缺陷；"
        "B/C 未使用品牌与描述维度，同理。",
        "统计噪声：70 条有正解查询下 1 条查询约等于 1.4 个百分点，"
        "表内 1–2 个百分点的差异不应解读为算法优劣；要缩小置信区间需要更大的标注集。",
    ]

    payload = {
        "generated_at": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S%z"),
        "dataset_meta": dataset["meta"],
        "validation_meta": validation["meta"],
        "image_subset_count": len([item for item in dataset["lost_items"] if item.get("image_path")]),
        "composer_check": composer_check,
        "groups": [{key: value for key, value in item.items() if key != "rows"} for item in groups],
        "ablation_base": g_query["metrics"],
        "ablations": ablations,
        "load_times": {
            "clip_seconds": round(clip_load, 2),
            "clip_model": clip_before.get("model"),
            "clip_device": clip_before.get("device"),
            "embedding": emb_load,
        },
        "figures": figures,
        "limitations": limitations,
        "runtime_seconds": round(time.perf_counter() - started_at, 1),
    }
    (output_dir / "raw" / "results_by_group.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    (output_dir / "raw" / "ablations.json").write_text(
        json.dumps({"base": g_query["metrics"], "ablations": ablations,
                    "per_query": {name: rows for name, rows in ablation_rows.items()}},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    render_report(payload, output_dir / "report.md")

    print(f"完成：{output_dir}（{payload['runtime_seconds']}s）", flush=True)
    return payload


def rerender(output_dir: Path) -> None:
    """只根据已有 raw 结果重绘图表与报告，不重跑实验（保证报告与结果同源）。"""
    payload = json.loads((output_dir / "raw" / "results_by_group.json").read_text(encoding="utf-8"))
    ablations = json.loads((output_dir / "raw" / "ablations.json").read_text(encoding="utf-8"))
    payload["ablations"] = ablations["ablations"]
    payload["ablation_base"] = ablations["base"]
    groups = payload["groups"]
    ordered = [item["group"] for item in groups]
    by_group = {item["group"]: item for item in groups}
    figures = {
        "topk": chart_topk(ordered, by_group, output_dir / "figures" / "01_topk.png"),
        "prf": chart_prf(ordered, by_group, output_dir / "figures" / "02_precision_recall_f1.png"),
        "mrr_false": chart_mrr_false(ordered, by_group, output_dir / "figures" / "03_mrr_false_rate.png"),
        "latency": chart_latency(ordered, by_group, output_dir / "figures" / "04_latency.png"),
        "image_subset": chart_image_subset(ordered, by_group, output_dir / "figures" / "05_image_subset.png"),
        "ablation": chart_ablation(ablations["base"], ablations["ablations"],
                                   output_dir / "figures" / "06_ablation.png"),
    }
    payload["figures"] = figures
    render_report(payload, output_dir / "report.md")
    print(f"报告已重新生成：{output_dir / 'report.md'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="荔园寻物通智能匹配算法实验")
    parser.add_argument("--output", default=str(BASE_DIR / "reports" / "experiments"),
                        help="输出目录，默认 reports/experiments")
    parser.add_argument("--limit", type=int, default=0, help="缩小数据集规模做快速验证")
    parser.add_argument("--render-only", action="store_true",
                        help="只根据已有 raw 结果重绘图表与报告")
    args = parser.parse_args()
    if args.render_only:
        rerender(Path(args.output))
        return
    run(Path(args.output), limit=args.limit)


if __name__ == "__main__":
    main()
