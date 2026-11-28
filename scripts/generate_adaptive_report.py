# -*- coding: utf-8 -*-
"""生成自适应匹配权重测试报告（reports/adaptive_weights_test.md）。

真实调用 scripts/match_items.py 中的权重配置与评分逻辑，输出各物品类别
的权重、固定/自适应两种模式的对比、以及冲突处理验证结果。不编造任何数值。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR / "scripts"))

from match_items import (  # noqa: E402
    WEIGHTS, calculate_match, image_similarity_available, load_weight_knowledge,
    resolve_weight_config,
)


def fmt_weights(weights: dict) -> str:
    parts = []
    labels = {
        "category": "类别", "color": "颜色", "location": "地点", "time": "时间",
        "brand": "品牌", "description": "语义描述", "image": "图片",
    }
    for name in ("category", "color", "location", "time", "brand", "description", "image"):
        if name in weights:
            parts.append(f"{labels[name]}{weights[name]:.2f}")
    return " + ".join(parts)


def main() -> int:
    knowledge = load_weight_knowledge()
    categories = knowledge.get("categories", {})
    overrides = knowledge.get("subcategory_overrides", {})

    lines: list[str] = []
    lines.append("# 自适应匹配权重机制测试报告\n")
    lines.append("> 本报告由 `scripts/match_items.py` 真实调用生成，未编造任何数值。\n")
    lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 权重知识库：`knowledge/matching_weights.json`（{len(categories)} 个权重配置）")
    lines.append(f"- 图片相似度可用：**{image_similarity_available()}**（CLIP 视觉模型尚未实现）")
    lines.append("")

    # 1. 权重配置表
    lines.append("## 1. 各物品类别权重配置\n")
    lines.append("> 每个配置的各因素权重之和均为 1；图片因素在 CLIP 未实现时权重为 0 且不参与计算。\n")
    lines.append("| 物品类别 | 类别 | 颜色 | 地点 | 时间 | 品牌 | 语义描述 | 图片 | 权重和 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name in categories:
        w = categories[name]["weights"]
        total = sum(w.values())
        lines.append(
            f"| {name} | {w['category']:.2f} | {w['color']:.2f} | {w['location']:.2f} "
            f"| {w['time']:.2f} | {w['brand']:.2f} | {w['description']:.2f} "
            f"| {w['image']:.2f} | {total:.2f} |"
        )
    lines.append("")

    # 2. 权重选择原因
    lines.append("## 2. 权重选择逻辑\n")
    lines.append("按目标物品类别自动选择权重，优先级：子类覆盖 > 顶层类别 > 兜底（其他物品）。")
    lines.append("子类覆盖映射：")
    for sub, target in overrides.items():
        lines.append(f"- `{sub}` → `{target}`")
    lines.append("")
    lines.append("各配置选择原因：\n")
    for name in categories:
        lines.append(f"- **{name}**：{categories[name]['reason']}")
    lines.append("")

    # 3. 固定 vs 自适应权重对比
    lines.append("## 3. 固定权重与自适应权重对比\n")
    lines.append("固定权重（原算法，用于对比实验）：")
    lines.append(f"  - 类别 {WEIGHTS['category']:.2f}、颜色 {WEIGHTS['color']:.2f}、地点 {WEIGHTS['location']:.2f}、")
    lines.append(f"    时间 {WEIGHTS['time']:.2f}、品牌 {WEIGHTS['brand']:.2f}、描述 {WEIGHTS['description']:.2f}")
    lines.append("")
    lines.append("自适应权重（示例，电子产品）：")
    elec = resolve_weight_config("电子产品", "手机")["weights"]
    lines.append(f"  - {fmt_weights(elec)}")
    lines.append("")
    lines.append("| 维度 | 固定权重 | 电子产品自适应权重 | 变化 |")
    lines.append("|---|---:|---:|---|")
    for dim, label in (("category", "类别"), ("color", "颜色"), ("location", "地点"),
                       ("time", "时间"), ("brand", "品牌"), ("description", "描述")):
        fixed = WEIGHTS.get(dim, 0.0)
        adapt = elec.get(dim, 0.0)
        delta = adapt - fixed
        arrow = "↑" if delta > 0 else ("↓" if delta < 0 else "—")
        lines.append(f"| {label} | {fixed:.2f} | {adapt:.2f} | {arrow} {delta:+.2f} |")
    lines.append("")

    # 4. 冲突处理验证
    lines.append("## 4. 冲突与缺失处理验证\n")
    base_lost = {
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "location": {"campus": "粤海校区", "place": "图书馆"},
        "event_time": "2026-11-25T14:30:00+08:00", "description": "黑色iPhone手机",
    }
    base_found = {
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "location": {"campus": "粤海校区", "place": "图书馆"},
        "event_time": "2026-11-25T15:10:00+08:00", "description": "黑色iPhone手机",
    }
    elec_cfg = resolve_weight_config("电子产品", "手机")

    cases = [
        ("完全匹配", dict(base_lost), dict(base_found)),
        ("类别冲突（手机 vs 水杯）", dict(base_lost),
         {**base_found, "category": "生活用品", "subcategory": "水杯", "color": "红色", "brand": ""}),
        ("品牌冲突（iPhone vs Huawei）", dict(base_lost),
         {**base_found, "brand": "Huawei"}),
        ("时间冲突（拾取早于丢失）", dict(base_lost),
         {**base_found, "event_time": "2026-11-23T15:10:00+08:00"}),
        ("缺失颜色与品牌", {**base_lost, "color": "", "brand": ""}, dict(base_found)),
    ]
    lines.append("| 场景 | 综合分 | 类别冲突 | 品牌冲突 | 时间冲突(排除) | 有效权重 | 图片可用 |")
    lines.append("|---|---:|---|---|---|---:|---|")
    for label, lost, found in cases:
        r = calculate_match(lost, found, weights=elec_cfg["weights"], weight_meta=elec_cfg)
        conflicts = r["conflicts"]
        lines.append(
            f"| {label} | {r['score']:.2f} | {'是' if conflicts['category'] else '否'} "
            f"| {'是' if conflicts['brand'] else '否'} "
            f"| {'是' if conflicts['time'] else '否'} "
            f"| {r['effective_weight_percent']:.0f}% | {'否' if not image_similarity_available() else '是'} |"
        )
    lines.append("")

    # 5. 图片特征说明
    lines.append("## 5. 图片相似度状态\n")
    lines.append("- CLIP 视觉模型尚未实现，`image` 因素在所有权重配置中权重为 0 且标记为 `available: false`。")
    lines.append("- 匹配结果中图片维度返回 `similarity: null`，明确标注“图片相似度不可用，不参与评分”，")
    lines.append("  不生成任何虚假的图片相似度数值。\n")

    # 6. 结论
    lines.append("## 6. 结论\n")
    lines.append("- 自适应权重机制按目标物品类别差异化分配各因素权重，权重和均为 1。")
    lines.append("- 固定权重（原算法）完整保留，可通过 `weight_mode: fixed` 使用，用于后续对比实验。")
    lines.append("- 缺失特征不参与计算并按有效权重重新归一化；有效权重不足 60% 时标记信息不足，不判高度匹配。")
    lines.append("- 类别冲突按 0.5 惩罚因子整体降权；型号/品牌冲突在品牌维度记 0 并明确标注；时间冲突直接排除。")
    lines.append("- 图片相似度在 CLIP 未实现时标记不可用，不生成虚假值。\n")
    lines.append("> 匹配评分仅用于候选排序，不代表真实归属概率；候选需人工核查。\n")

    report_path = BASE_DIR / "reports" / "adaptive_weights_test.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    # 同时输出结构化结果
    json_path = BASE_DIR / "reports" / "adaptive_weights_test.json"
    payload = {
        "generated_at": datetime.now().isoformat(),
        "image_similarity_available": image_similarity_available(),
        "categories": categories,
        "subcategory_overrides": overrides,
        "fixed_weights": WEIGHTS,
        "electronic_adaptive_weights": elec,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[完成] 报告已生成：{report_path}")
    print(f"[完成] JSON 结果：{json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
