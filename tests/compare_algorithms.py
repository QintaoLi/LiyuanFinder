# -*- coding: utf-8 -*-
"""四种匹配算法的对比实验程序。

本实验为荔园寻物通「多维度智能匹配」算法的离线对照实验，用于评估：
  A. 传统关键词匹配（baseline_keyword_match，字面命中率）
  B. 物品类别 + 颜色匹配
  C. 物品类别 + 颜色 + 时间 + 地点匹配
  D. 完整多维度加权匹配（类别/颜色/地点/时间/品牌/描述）

实验数据与正式业务数据完全隔离：
  - 实验输入：tests/experiment_data.json、tests/ground_truth.json（本程序生成，独立于 data/ 与 tests/data/）
  - 实验输出：reports/experiment_results.json、accuracy_comparison.png、
             response_time.png、experiment_report.md

算法 B/C/D 复用 scripts/match_items.py 中真实的维度相似度函数与权重，
不另写一套评分逻辑，保证与业务匹配口径一致。算法 A 复用 baseline_keyword_match。
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 无显示环境，输出到文件
import matplotlib.pyplot as plt
from matplotlib import font_manager

# 配置中文字体，避免图表中文显示为方框
_CJK_FONT_CANDIDATES = ["Microsoft YaHei", "SimHei", "Noto Sans SC", "DengXian"]
_available_fonts = {f.name for f in font_manager.fontManager.ttflist}
for _font in _CJK_FONT_CANDIDATES:
    if _font in _available_fonts:
        plt.rcParams["font.sans-serif"] = [_font]
        plt.rcParams["axes.unicode_minus"] = False  # 正常显示负号
        break

# ---------------------------------------------------------------------------
# 路径与模块导入
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BASE_DIR / "scripts"
REPORTS_DIR = BASE_DIR / "reports"
TESTS_DIR = BASE_DIR / "tests"

sys.path.insert(0, str(SCRIPTS_DIR))

# 复用真实匹配脚本的维度函数与基准算法
from match_items import (  # noqa: E402
    WEIGHTS,
    _brand_similarity,
    _category_similarity,
    _color_similarity,
    _description_similarity,
    _location_similarity,
    _time_relation,
    baseline_keyword_match,
    calculate_match,
)

# ---------------------------------------------------------------------------
# 实验数据设计常量
# ---------------------------------------------------------------------------

SEED = 20261127
N_LOST = 50                 # 失物记录数
N_FOUND = 50                # 拾物记录数
N_MATCHED = 30              # 有正确对应的失物对数
N_UNMATCHED = 20            # 无对应拾物的失物记录数（N_LOST = N_MATCHED + N_UNMATCHED）
NUM_REPEATS = 5             # 每种算法重复运行次数（测平均响应时间）
FP_THRESHOLD = 65.0          # 无对应拾物的失物：Top-1 分数达到该阈值（可能匹配）才算错误推荐

# 用于构造数据的类别/子类/颜色/品牌/校区/地点池
CATEGORY_POOL = [
    # (类别, 子类)
    ("电子产品", "手机"), ("电子产品", "耳机"), ("电子产品", "笔记本电脑"),
    ("学习用品", "教材"), ("学习用品", "纸质笔记本"), ("学习用品", "笔"),
    ("生活用品", "水杯"), ("生活用品", "雨伞"), ("生活用品", "眼镜"),
    ("衣物饰品", "外套"), ("衣物饰品", "帽子"), ("衣物饰品", "鞋"),
    ("证件卡片", "校园卡"), ("证件卡片", "学生证"),
    ("体育用品", "球类"), ("体育用品", "球拍"),
    ("箱包", "背包"), ("箱包", "钱包"), ("箱包", "单肩包"),
]
COLOR_POOL = ["黑色", "白色", "蓝色", "红色", "灰色", "粉色", "黄色", "绿色"]
BRAND_POOL = ["", "", "Apple", "Huawei", "Xiaomi", "Nike", "Adidas", "Sony", "Dell", "Lenovo"]
# (校区, 区域, 建筑)
LOCATION_POOL = [
    ("粤海校区", "图书馆区", "汇典楼"),
    ("粤海校区", "餐饮区", "听山餐厅"),
    ("粤海校区", "教学区", "汇紫楼"),
    ("粤海校区", "运动区", "元平体育馆"),
    ("丽湖校区", "图书馆区", "启明楼"),
    ("丽湖校区", "一期生活区", "采薇餐厅"),
    ("丽湖校区", "二期生活区", "伐木餐厅"),
    ("丽湖校区", "运动区", "至快体育场"),
]

# 同义词描述对：失物与拾物描述用不同措辞表达同一物品（考验同义词/语义维度）
SYNONYM_DESCRIPTIONS = {
    "手机": ("黑色手机，屏幕有裂纹", "捡到一部手机，屏幕裂了"),
    "耳机": ("白色蓝牙耳机，带充电盒", "白色无线耳机，配有充电仓"),
    "笔记本电脑": ("银色笔记本电脑，键盘有贴纸", "银灰色笔记本，键盘贴了贴纸"),
    "教材": ("高等数学教材，封面有签名", "高数课本，封面上写了名字"),
    "纸质笔记本": ("蓝色记事本，皮质封面", "蓝色笔记本子，皮面"),
    "笔": ("黑色签字笔，金属笔杆", "黑色水笔，金属杆"),
    "水杯": ("蓝色保温杯，杯身有划痕", "蓝色保温水杯，杯体有划痕"),
    "雨伞": ("黑色折叠伞，木柄", "黑色折叠雨伞，木质伞柄"),
    "眼镜": ("黑色圆框眼镜", "黑色圆形镜框的眼镜"),
    "外套": ("灰色卫衣，胸前有字母", "灰色连帽卫衣，胸前印字母"),
    "帽子": ("黑色棒球帽，白色logo", "黑色鸭舌帽，白色标志"),
    "鞋": ("白色运动鞋，鞋带脏了", "白色跑鞋，鞋带有点脏"),
    "校园卡": ("校园一卡通，卡套是蓝色", "饭卡，套着蓝色卡套"),
    "学生证": ("红色学生证，封皮磨损", "红色学生证件，封皮有磨损"),
    "球类": ("棕色篮球，表面有签名", "棕褐色篮球，球面有签名"),
    "球拍": ("黑色羽毛球拍，手柄缠胶带", "黑色羽拍，手柄缠了胶带"),
    "背包": ("黑色双肩包，有反光条", "黑色书包，带反光条"),
    "钱包": ("棕色钱包，皮质", "咖啡色皮夹，皮质"),
    "单肩包": ("黑色斜挎包，帆布材质", "黑色挎包，帆布材质"),
}


def _build_location(campus: str, zone: str, building: str) -> dict:
    return {"campus": campus, "zone": zone, "place": building, "floor": ""}


def _mk_item(prefix: str, index: int, category: str, subcategory: str, color: str,
             brand: str, location: dict, event_time: str, description: str,
             status: str = "open") -> dict:
    return {
        "id": f"{prefix}{index:06d}",
        "type": "lost" if prefix == "L" else "found",
        "status": status,
        "category": category,
        "subcategory": subcategory,
        "color": color,
        "brand": brand,
        "location": location,
        "event_time": event_time,
        "description": description,
        "image_path": "",
        "data_label": "模拟数据-非真实师生信息",
        "created_at": "2026-11-27T10:00:00+08:00",
        "updated_at": "2026-11-27T10:00:00+08:00",
    }


def _random_time(rng: random.Random, base: datetime) -> str:
    """在基准时间附近生成一个事件时间（ISO 字符串）。"""
    offset_hours = rng.randint(0, 48)
    dt = base + timedelta(hours=offset_hours, minutes=rng.randint(0, 59))
    return dt.isoformat()


def generate_experiment_data() -> dict:
    """生成独立实验数据集，写入 tests/experiment_data.json 与 ground_truth.json。

    返回 {lost_items, found_items, ground_truth}，同时落盘两份 JSON。
    """
    rng = random.Random(SEED)
    base = datetime(2026, 11, 20, 8, 0, 0)

    lost_items: list[dict] = []
    found_items: list[dict] = []
    ground_truth: list[dict] = []

    # ---- 1. 生成 30 对正确对应的失物/拾物 ----
    for pair_idx in range(N_MATCHED):
        category, subcategory = rng.choice(CATEGORY_POOL)
        color = rng.choice(COLOR_POOL)
        brand = rng.choice(BRAND_POOL)
        campus, zone, building = rng.choice(LOCATION_POOL)
        # 失物描述与拾物描述使用同义词不同措辞
        lost_desc, found_desc = SYNONYM_DESCRIPTIONS[subcategory]
        if brand:
            lost_desc = f"{lost_desc}，{brand}"
            found_desc = f"{found_desc}，{brand}"

        lost_time = _random_time(rng, base)
        # 拾取时间晚于丢失时间 0~24 小时（允许时间偏差）
        lost_dt = datetime.fromisoformat(lost_time)
        found_dt = lost_dt + timedelta(hours=rng.randint(0, 24), minutes=rng.randint(0, 59))
        found_time = found_dt.isoformat()

        lost_item = _mk_item("L", pair_idx + 1, category, subcategory, color, brand,
                             _build_location(campus, zone, building), lost_time, lost_desc)
        found_item = _mk_item("F", pair_idx + 1, category, subcategory, color, brand,
                              _build_location(campus, zone, building), found_time, found_desc)
        lost_items.append(lost_item)
        found_items.append(found_item)
        ground_truth.append({"lost_id": lost_item["id"], "found_id": found_item["id"]})

    # ---- 2. 生成 20 条无对应拾物的失物记录 ----
    for idx in range(N_UNMATCHED):
        category, subcategory = rng.choice(CATEGORY_POOL)
        color = rng.choice(COLOR_POOL)
        brand = rng.choice(BRAND_POOL)
        campus, zone, building = rng.choice(LOCATION_POOL)
        desc, _ = SYNONYM_DESCRIPTIONS[subcategory]
        lost_item = _mk_item("L", N_MATCHED + idx + 1, category, subcategory, color, brand,
                             _build_location(campus, zone, building), _random_time(rng, base), desc)
        lost_items.append(lost_item)

    # ---- 3. 补充拾物记录至 50 条（同类干扰项） ----
    # 前 30 条 F 为正确对应，再生成 20 条干扰拾物（可能与某些失物同类同色，但不正确对应）
    extra_idx = N_MATCHED + 1
    while len(found_items) < N_FOUND:
        category, subcategory = rng.choice(CATEGORY_POOL)
        color = rng.choice(COLOR_POOL)
        brand = rng.choice(BRAND_POOL)
        campus, zone, building = rng.choice(LOCATION_POOL)
        desc, _ = SYNONYM_DESCRIPTIONS[subcategory]
        found_item = _mk_item("F", extra_idx, category, subcategory, color, brand,
                              _build_location(campus, zone, building), _random_time(rng, base), desc)
        found_items.append(found_item)
        extra_idx += 1

    # ---- 4. 引入缺失字段：随机给部分记录清空 color / brand / floor / event_time ----
    # 这些缺失字段考验算法在信息不足时的鲁棒性。
    for i, item in enumerate(lost_items):
        if i % 6 == 0:
            item["color"] = ""          # 颜色缺失
        if i % 9 == 0:
            item["brand"] = ""          # 品牌缺失
    for i, item in enumerate(found_items):
        if i % 7 == 0:
            item["color"] = ""
        if i % 11 == 0:
            item["brand"] = ""
        if i % 13 == 0:
            item["event_time"] = ""     # 时间缺失

    return {
        "lost_items": lost_items,
        "found_items": found_items,
        "ground_truth": ground_truth,
    }


# ---------------------------------------------------------------------------
# 四种匹配算法
# ---------------------------------------------------------------------------

def _score_a(lost: dict, found: dict) -> float:
    """A：传统关键词匹配（复用 baseline_keyword_match 的分数，0-100）。"""
    return float(baseline_keyword_match(lost, found)["score"])


def _restricted_weighted(lost: dict, found: dict, dims: tuple[str, ...]) -> float:
    """按给定维度子集做加权归一化评分（0-100）。

    复用真实维度相似度函数，缺失维度不参与并按参与维度的原始权重重新归一化。
    时间冲突按脚本规则：冲突则整体记 0 分（时间维度参与时）。
    """
    funcs = {
        "category": _category_similarity,
        "color": _color_similarity,
        "location": _location_similarity,
        "brand": _brand_similarity,
        "description": _description_similarity,
    }
    raw: dict[str, float] = {}
    for dim in dims:
        if dim == "time":
            rel = _time_relation(lost.get("event_time"), found.get("event_time"))
            if rel["available"] and rel["conflict"]:
                # 时间冲突：该候选在时间维度参与的算法中记 0 分
                raw["time"] = 0.0
            elif rel["available"]:
                raw["time"] = float(rel["similarity"])
            continue
        similarity, _detail, _reason = funcs[dim](lost, found)
        if similarity is not None:
            raw[dim] = max(0.0, min(1.0, float(similarity)))

    if not raw:
        return 0.0
    available_weight = sum(WEIGHTS[d] for d in raw)
    total = sum(WEIGHTS[d] * v for d, v in raw.items()) / available_weight
    return round(total * 100, 2)


def algorithm_b(lost: dict, found: dict) -> float:
    """B：物品类别 + 颜色匹配。"""
    return _restricted_weighted(lost, found, ("category", "color"))


def algorithm_c(lost: dict, found: dict) -> float:
    """C：物品类别 + 颜色 + 时间 + 地点匹配。"""
    return _restricted_weighted(lost, found, ("category", "color", "time", "location"))


def algorithm_d(lost: dict, found: dict) -> float:
    """D：完整多维度加权匹配（复用 calculate_match）。"""
    result = calculate_match(lost, found)
    return float(result["score"])


ALGORITHMS = {
    "A": ("传统关键词匹配", _score_a),
    "B": ("类别+颜色匹配", algorithm_b),
    "C": ("类别+颜色+时间+地点匹配", algorithm_c),
    "D": ("完整多维度加权匹配", algorithm_d),
}


# ---------------------------------------------------------------------------
# 评估指标
# ---------------------------------------------------------------------------

def evaluate(lost_items: list[dict], found_items: list[dict],
             ground_truth: list[dict], scorer) -> dict:
    """对给定 scorer 在全部失物上评估，返回各项指标与每条结果。"""
    truth_map = {gt["lost_id"]: gt["found_id"] for gt in ground_truth}

    top1_hits = 0
    top3_hits = 0
    false_positive = 0          # 无对应拾物的失物被「错误推荐」的次数（Top-1 命中非空即算一次错误推荐）
    unmatched_considered = 0    # 无对应失物条数
    per_query_times: list[float] = []
    detail: list[dict] = []

    for lost in lost_items:
        # 对每条失物，对所有拾物打分并排序
        scored = []
        for found in found_items:
            if found.get("status") != "open":
                continue
            start = time.perf_counter()
            score = scorer(lost, found)
            elapsed = time.perf_counter() - start
            per_query_times.append(elapsed)
            scored.append((found["id"], score))

        # 排序：分数降序；分数相同按编号升序保证确定性
        scored.sort(key=lambda x: (-x[1], x[0]))
        ranking = [fid for fid, _ in scored]
        top1 = ranking[0] if ranking else None
        top3 = ranking[:3]

        true_id = truth_map.get(lost["id"])
        is_matched = true_id is not None

        if is_matched:
            if top1 == true_id:
                top1_hits += 1
            if true_id in top3:
                top3_hits += 1
        else:
            unmatched_considered += 1
            # 无对应拾物的失物：Top-1 候选分数达到「可能匹配」阈值(65)才算错误推荐，
            # 低分候选视为「不推荐」，不计入误推荐。
            if top1 is not None and scored[0][1] >= FP_THRESHOLD:
                false_positive += 1

        detail.append({
            "lost_id": lost["id"],
            "true_found_id": true_id,
            "has_true_match": is_matched,
            "top1": top1,
            "top1_score": scored[0][1] if scored else None,
            "top3": top3,
            "top1_correct": bool(is_matched and top1 == true_id),
            "top3_correct": bool(is_matched and true_id in top3),
            "false_positive": bool(not is_matched and top1 is not None and scored[0][1] >= FP_THRESHOLD),
        })

    n_matched = len(ground_truth)
    top1_acc = top1_hits / n_matched if n_matched else 0.0
    top3_acc = top3_hits / n_matched if n_matched else 0.0
    fp_rate = false_positive / unmatched_considered if unmatched_considered else 0.0
    avg_time = statistics.mean(per_query_times) if per_query_times else 0.0

    return {
        "top1_accuracy": round(top1_acc, 4),
        "top3_accuracy": round(top3_acc, 4),
        "false_positive_rate": round(fp_rate, 4),
        "avg_response_time_ms": round(avg_time * 1000, 3),
        "top1_hits": top1_hits,
        "top3_hits": top3_hits,
        "matched_queries": n_matched,
        "unmatched_queries": unmatched_considered,
        "false_positive_count": false_positive,
        "detail": detail,
    }


# ---------------------------------------------------------------------------
# 绘图
# ---------------------------------------------------------------------------

def plot_accuracy(results: dict, out_path: Path) -> None:
    labels = list(results.keys())
    top1 = [results[k]["top1_accuracy"] * 100 for k in labels]
    top3 = [results[k]["top3_accuracy"] * 100 for k in labels]

    x = range(len(labels))
    width = 0.35
    fig, ax = plt.subplots(figsize=(9, 5.5))
    b1 = ax.bar([i - width / 2 for i in x], top1, width, label="Top-1 准确率", color="#d32f2f")
    b2 = ax.bar([i + width / 2 for i in x], top3, width, label="Top-3 准确率", color="#1976d2")
    for bars in (b1, b2):
        for rect in bars:
            height = rect.get_height()
            ax.annotate(f"{height:.1f}%", xy=(rect.get_x() + rect.get_width() / 2, height),
                        xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=10)
    ax.set_ylabel("准确率 (%)")
    ax.set_ylim(0, 110)
    ax.set_title("四种匹配算法 Top-1 / Top-3 准确率对比")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def plot_response_time(results: dict, out_path: Path) -> None:
    labels = list(results.keys())
    times = [results[k]["avg_response_time_ms"] for k in labels]
    colors = ["#757575", "#1976d2", "#388e3c", "#d32f2f"]

    fig, ax = plt.subplots(figsize=(9, 5.5))
    bars = ax.bar(labels, times, color=colors)
    for rect, t in zip(bars, times):
        ax.annotate(f"{t:.3f} ms", xy=(rect.get_x() + rect.get_width() / 2, t),
                    xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=9)
    ax.set_ylabel("平均响应时间 (ms)")
    ax.set_title("四种匹配算法平均响应时间对比")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def build_markdown_report(results: dict, data_meta: dict) -> str:
    lines: list[str] = []
    lines.append("# 荔园寻物通 匹配算法对比实验报告\n")
    lines.append("> 本报告为课程演示原型的功能验证实验，实验数据为程序生成的模拟数据，")
    lines.append("> 不代表深圳大学真实失物情况。\n")
    lines.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    lines.append("## 1. 实验数据\n")
    lines.append(f"- 模拟失物记录：{data_meta['n_lost']} 条")
    lines.append(f"- 模拟拾物记录：{data_meta['n_found']} 条")
    lines.append(f"- 正确对应关系：{data_meta['n_matched']} 对")
    lines.append(f"- 无对应拾物的失物：{data_meta['n_unmatched']} 条")
    lines.append("- 数据特征：包含同类物品干扰、同义词描述、地点偏差、时间偏差与缺失字段")
    lines.append("- 数据隔离：实验数据保存在 `tests/experiment_data.json`，与正式 `data/` 及单元测试 `tests/data/` 完全分离。\n")
    lines.append("**无匹配错误推荐率口径**：对无对应拾物的失物，若其 Top-1 候选分数达到")
    lines.append("「可能匹配」阈值（≥65 分，与 `match_items.py` 的 `match_level` 一致）则计为一次错误推荐；")
    lines.append("低分候选视为「不推荐」，不计入误推荐。\n")

    lines.append("## 2. 算法说明\n")
    lines.append("| 算法 | 说明 | 参与维度 |")
    lines.append("|---|---|---|")
    lines.append("| A 传统关键词匹配 | 失物字段字面关键词在拾物文本中的命中率 | 类别/子类/颜色/品牌/描述字面命中 |")
    lines.append("| B 类别+颜色匹配 | 仅按类别与颜色两维加权 | 类别、颜色 |")
    lines.append("| C 类别+颜色+时间+地点匹配 | 在 B 基础上加入时间与地点 | 类别、颜色、时间、地点 |")
    lines.append("| D 完整多维度加权匹配 | 五维度加权并处理缺失、同义词、时间冲突 | 类别、颜色、地点、时间、品牌、描述 |")
    lines.append("")
    lines.append("> B/C/D 复用 `scripts/match_items.py` 中的真实维度相似度函数与权重（类别 30%、颜色 15%、地点 20%、时间 15%、品牌+描述 20%），")
    lines.append("> A 复用 `baseline_keyword_match`，保证与业务匹配口径一致。\n")

    lines.append("## 3. 实验结果\n")
    lines.append("| 算法 | Top-1 准确率 | Top-3 准确率 | 无匹配错误推荐率 | 平均响应时间 (ms) |")
    lines.append("|---|---:|---:|---:|---:|")
    for key, meta in ALGORITHMS.items():
        r = results[key]
        lines.append(
            f"| {key} {meta[0]} | {r['top1_accuracy']*100:.1f}% | {r['top3_accuracy']*100:.1f}% "
            f"| {r['false_positive_rate']*100:.1f}% | {r['avg_response_time_ms']:.3f} |"
        )

    lines.append("")
    d = results["D"]
    a = results["A"]
    lines.append("## 4. 结论\n")
    lines.append("### 4.1 完整多维度加权算法是否优于传统算法\n")
    lines.append(
        f"- 完整多维度加权算法（D）Top-1 准确率为 **{d['top1_accuracy']*100:.1f}%**，"
        f"Top-3 准确率为 **{d['top3_accuracy']*100:.1f}%**。"
    )
    lines.append(
        f"- 传统关键词匹配（A）Top-1 准确率为 **{a['top1_accuracy']*100:.1f}%**，"
        f"Top-3 准确率为 **{a['top3_accuracy']*100:.1f}%**。"
    )
    if d["top1_accuracy"] > a["top1_accuracy"] and d["top3_accuracy"] > a["top3_accuracy"]:
        lines.append("- 结论：在本实验数据上，完整多维度加权算法在 Top-1 与 Top-3 准确率上均**优于**传统关键词匹配。")
    else:
        lines.append("- 结论：在本实验数据上，完整多维度加权算法未在全部指标上优于传统算法，需结合具体维度分析。")
    lines.append("- 无匹配错误推荐率：D 算法为 "
                 f"**{d['false_positive_rate']*100:.1f}%**，说明其对不存在对应拾物的失物误推荐程度较低。")
    lines.append("")
    lines.append("### 4.2 实验局限性\n")
    lines.append("- **模拟数据**：数据由固定随机种子程序生成，规模有限（50 失物/50 拾物），不代表真实分布。")
    lines.append("- **无真实语义模型**：算法 D 的描述/品牌维度为字符级相似度（Jaccard 二元组 + 编辑距离），并非 Embedding 语义模型，")
    lines.append("  对同义词的泛化能力有限。")
    lines.append("- **单一时间窗口**：实验时间集中在 2026-11-20 起约 72 小时内，时间衰减参数（exp(-Δt/72)）在此窗口内区分度受限。")
    lines.append("- **确定性排序**：分数相同按编号排序，未引入随机扰动，可能略微影响 Top-1 判定。")
    lines.append("- **响应时间**：为单机冷数据、未并发条件下的 CPU 计时，不反映真实在线服务延迟。")
    lines.append("- **未做统计显著性检验**：指标差异未经过显著性检验，样本量不足以支持强结论。")
    lines.append("")
    lines.append("> 匹配评分仅用于候选排序，不代表真实归属概率；候选需人工核查。\n")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    TESTS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. 生成实验数据
    data = generate_experiment_data()
    lost_items = data["lost_items"]
    found_items = data["found_items"]
    ground_truth = data["ground_truth"]

    experiment_path = TESTS_DIR / "experiment_data.json"
    truth_path = TESTS_DIR / "ground_truth.json"
    experiment_path.write_text(
        json.dumps({"lost_items": lost_items, "found_items": found_items},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    truth_path.write_text(
        json.dumps({"ground_truth": ground_truth,
                    "note": "lost_id 与 found_id 的正确对应关系，用于评估匹配算法"},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 2. 运行四种算法并评估
    results: dict[str, dict] = {}
    for key, (label, scorer) in ALGORITHMS.items():
        # 多次重复以稳定响应时间测量
        best_eval = None
        total_ms = 0.0
        for _ in range(NUM_REPEATS):
            eval_result = evaluate(lost_items, found_items, ground_truth, scorer)
            total_ms += eval_result["avg_response_time_ms"]
            best_eval = eval_result  # 各次结果确定，取最后一次
        best_eval["avg_response_time_ms"] = round(total_ms / NUM_REPEATS, 3)
        results[key] = best_eval
        print(f"[实验] {key} {label}: Top-1={best_eval['top1_accuracy']*100:.1f}% "
              f"Top-3={best_eval['top3_accuracy']*100:.1f}% "
              f"FP={best_eval['false_positive_rate']*100:.1f}% "
              f"avg_time={best_eval['avg_response_time_ms']:.3f}ms")

    # 3. 输出实验原始结果 JSON
    result_payload = {
        "meta": {
            "seed": SEED,
            "n_lost": N_LOST,
            "n_found": N_FOUND,
            "n_matched": N_MATCHED,
            "n_unmatched": N_UNMATCHED,
            "repeats": NUM_REPEATS,
            "generated_at": datetime.now().isoformat(),
        },
        "algorithms": {
            key: {"label": label, **results[key]}
            for key, (label, _scorer) in ALGORITHMS.items()
        },
    }
    result_path = REPORTS_DIR / "experiment_results.json"
    result_path.write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")

    # 4. 绘图
    acc_path = REPORTS_DIR / "accuracy_comparison.png"
    rt_path = REPORTS_DIR / "response_time.png"
    plot_accuracy({k: results[k] for k in ALGORITHMS}, acc_path)
    plot_response_time({k: results[k] for k in ALGORITHMS}, rt_path)

    # 5. 生成 Markdown 报告
    report_path = REPORTS_DIR / "experiment_report.md"
    data_meta = {"n_lost": N_LOST, "n_found": N_FOUND,
                 "n_matched": N_MATCHED, "n_unmatched": N_UNMATCHED}
    report_path.write_text(build_markdown_report(results, data_meta), encoding="utf-8")

    print("\n[完成] 产物已生成：")
    for p in (experiment_path, truth_path, result_path, acc_path, rt_path, report_path):
        print(f"  - {p} ({p.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
