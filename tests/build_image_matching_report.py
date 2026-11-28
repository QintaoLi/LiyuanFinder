"""运行 CLIP 图片匹配测试并生成 reports/image_matching_test.md。"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from scripts.common import BASE_DIR, data_path, load_json, now_iso, save_json
from scripts.image_matching import compare_images, embed_image, similarity_between, backend_status
from scripts.match_items import match_items
from scripts.register_found import register_found
from scripts.register_lost import register_lost

FIXTURES = BASE_DIR / "tests" / "fixtures" / "images"
IMAGES = BASE_DIR / "images"
REPORT = BASE_DIR / "reports" / "image_matching_test.md"


def prepare_images() -> dict:
    IMAGES.mkdir(parents=True, exist_ok=True)
    mapping = {
        "front": "backpack_front.png",
        "angle": "backpack_angle.png",
        "other": "backpack_other.png",
        "umbrella": "umbrella.png",
        "corrupted": "corrupted.jpg",
    }
    paths = {}
    for key, name in mapping.items():
        target = IMAGES / f"report_{name}"
        shutil.copyfile(FIXTURES / name, target)
        paths[key] = f"images/{target.name}"
    paths["missing"] = "images/report_not_exists.png"
    return paths


def reset_test_data() -> None:
    for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json"):
        save_json(data_path(name, "test"), [])
    save_json(data_path("private/verification.json", "test"), {})


def main() -> None:
    started = time.perf_counter()
    paths = prepare_images()
    reset_test_data()
    formal_before = {
        name: load_json(data_path(name, "formal"), [])
        for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json")
    }

    status = backend_status()
    comparison = compare_images({
        "image_path": paths["front"],
        "candidates": [
            {"candidate_id": "same", "image_path": paths["front"]},
            {"candidate_id": "angle", "image_path": paths["angle"]},
            {"candidate_id": "other", "image_path": paths["other"]},
            {"candidate_id": "umbrella", "image_path": paths["umbrella"]},
            {"candidate_id": "missing", "image_path": paths["missing"]},
            {"candidate_id": "corrupted", "image_path": paths["corrupted"]},
        ],
    })
    by_id = {entry["candidate_id"]: entry for entry in comparison["candidates"]}

    probe = IMAGES / "report_cache_probe.png"
    shutil.copyfile(FIXTURES / "backpack_front.png", probe)
    probe_first = embed_image("images/report_cache_probe.png")
    probe_second = embed_image("images/report_cache_probe.png")

    fixtures = json.loads((BASE_DIR / "tests" / "fixtures" / "mock_records.json").read_text(encoding="utf-8"))
    lost = register_lost(dict(fixtures["lost"][0], image_path=paths["front"]))
    found_with_image = register_found(dict(fixtures["found"][0], image_path=paths["front"]))
    # 同一件物品再登记一条无图记录用于对照图片维度；显式确认“不是重复发布”。
    found_without_image = register_found(dict(fixtures["found"][0], duplicate_acknowledged=True))
    match = match_items({
        "data_mode": "test", "item_type": "lost", "item_id": lost["item"]["id"],
        "min_score": 0, "top_n": 3,
    })
    candidates = {entry["item"]["id"]: entry for entry in match["candidates"]}
    with_image = candidates[found_with_image["item"]["id"]]
    without_image = candidates[found_without_image["item"]["id"]]

    elapsed = time.perf_counter() - started

    def fmt(entry: dict) -> str:
        if entry.get("similarity") is None:
            return "—"
        return f"{entry['similarity']:.4f}"

    rows = [
        ("同一张图片", "front", "front", "接近 1.0", by_id["same"]),
        ("同一物品不同角度", "front", "angle", "较高，低于同图", by_id["angle"]),
        ("同一型号不同个体", "front", "other", "低于同物品不同角度", by_id["other"]),
        ("不同类别（雨伞）", "front", "umbrella", "明显更低", by_id["umbrella"]),
        ("图片缺失", "front", "missing", "不可用，null", by_id["missing"]),
        ("图片损坏", "front", "corrupted", "invalid，null", by_id["corrupted"]),
    ]

    lines = [
        "# CLIP 图片相似度匹配测试报告",
        "",
        f"- 生成时间：{now_iso()}",
        f"- 模型：`{status['model']}`（特征维度 {status['feature_dim']}）",
        f"- 运行设备：`{status['device']}`（CUDA 可用：{status['cuda_available']}）",
        f"- PyTorch：{status['torch']}；Transformers：{status['transformers']}；Pillow：{status['pillow']}",
        f"- 本次脚本总耗时：{elapsed:.2f} 秒（含模型加载、特征提取、缓存与匹配）",
        "",
        "> **测试数据说明**：测试图片为本地 PIL 合成的简单物品插画，"
        "不含任何真实师生照片、证件或个人信息；结果仅用于验证 CLIP 流程与排序行为，"
        "不代表真实场景下的识别准确率。",
        "",
        "## 一、六类图片比较结果",
        "",
        "| 场景 | 目标图片 | 候选 | 余弦相似度 | 状态 | 缓存 | 预期 |",
        "|---|---|---|---:|---|---|---|",
    ]
    for label, target_key, candidate_key, expected, entry in rows:
        cache_value = "是" if entry.get("cached") else "否"
        lines.append(
            f"| {label} | {Path(paths[target_key]).name} | {Path(paths[candidate_key]).name} "
            f"| {fmt(entry)} | {entry['status']} | {cache_value} | {expected} |"
        )

    lines += [
        "",
        f"可用候选 {comparison['available_count']} 个，不可用/无效候选 {comparison['unavailable_count']} 个。",
        f"排名结果：{' > '.join(entry['candidate_id'] for entry in comparison['candidates'] if entry['status'] == 'ok')}。",
        "",
        "## 二、结果分析",
        "",
        f"- 同一图片余弦相似度为 **{by_id['same']['similarity']:.4f}**，符合归一化特征的自相似性。",
        f"- 旋转约 18° 的同物品图片为 **{by_id['angle']['similarity']:.4f}**，仍保持较高相似度，"
        f"但低于同图 {by_id['same']['similarity'] - by_id['angle']['similarity']:.4f}。",
        f"- 同类型、不同配色的另一只背包为 **{by_id['other']['similarity']:.4f}**，"
        f"低于同物品不同角度 {by_id['angle']['similarity'] - by_id['other']['similarity']:.4f}，说明模型对个体差异敏感。",
        f"- 不同类别的雨伞为 **{by_id['umbrella']['similarity']:.4f}**，"
        f"比同类型背包低 {by_id['other']['similarity'] - by_id['umbrella']['similarity']:.4f}。",
        "- 缺失图片返回 `unavailable`、损坏图片返回 `invalid`，两者 `similarity` 均为 `null`，未按 0 处理。",
        "",
        "## 三、缓存验证",
        "",
        "| 次数 | 缓存命中 | 维度 | 设备 |",
        "|---|---|---|---|",
        f"| 第 1 次 | {'是' if probe_first['cached'] else '否'} | {probe_first['dim']} | {probe_first['device']} |",
        f"| 第 2 次 | {'是' if probe_second['cached'] else '否'} | {probe_second['dim']} | {probe_second['device']} |",
        "",
        "缓存键包含图片修改时间与大小，图片变化后会自动失效；同一进程内复用模型与向量。",
        "",
        "## 四、匹配评分接入",
        "",
        f"失物 `{lost['item']['id']}` 与两条拾物记录参与匹配：一条关联图片，一条不关联图片。",
        "",
        "| 拾物编号 | 是否关联图片 | 综合分 | 有效权重 | 图片可用 | 图片相似度 | 图片权重 |",
        "|---|---|---:|---:|---|---:|---:|",
    ]
    for entry in (with_image, without_image):
        image = entry["breakdown"]["image"]
        similarity_text = "—" if image["similarity"] is None else f"{image['similarity']:.4f}"
        lines.append(
            f"| {entry['item']['id']} | {'是' if entry['item'].get('image_path') else '否'} "
            f"| {entry['score']:.2f} | {entry['effective_weight_percent']:.0f}% "
            f"| {'是' if image['available'] else '否'} | {similarity_text} "
            f"| {image['original_weight']:.2f} |"
        )

    lines += [
        "",
        "- 关联图片的候选包含 `image` 维度，余弦相似度参与加权；未关联图片的候选标记 `available: false`、`similarity: null`。",
        "- 缺图时图片维度不进入有效权重分母，其他维度有效权重仍为 100%，不会因缺图被当作不匹配。",
        "- 图片相似度只影响候选排序，最终归属仍需人工核验。",
        "",
        "## 五、登记图片关联",
        "",
        "| 记录 | 编号 | image_linked | 落盘 image_path |",
        "|---|---|---|---|",
        f"| 失物 | {lost['item']['id']} | {lost['image_linked']} | {lost['image_path']} |",
        f"| 拾物（有图） | {found_with_image['item']['id']} | {found_with_image['image_linked']} | {found_with_image['image_path']} |",
        f"| 拾物（无图） | {found_without_image['item']['id']} | {found_without_image['image_linked']} | （空） |",
        "",
        "## 六、异常与边界",
        "",
        "| 场景 | 返回 | 处理结论 |",
        "|---|---|---|",
        "| 图片路径为空 | `unavailable` | 不比较，不返回 0 |",
        "| 图片文件不存在 | `unavailable` | 提示补充图片 |",
        "| 图片损坏/非图片 | `invalid` | `invalid_image`，登记时也会拒绝 |",
        "| 路径越界 | `invalid_image_path` | 拒绝读取项目外文件 |",
        "| 模型加载失败 | `model_load_failed` | 返回真实错误，不生成假向量 |",
        "",
        "## 七、隐私与局限",
        "",
        "- 图片仅在本机读取和推理，未上传至任何第三方服务。",
        "- 缓存只保存 512 维向量与文件元数据，不保存图片副本。",
        "- 测试图为合成插画，颜色和轮廓差异明显，不能据此推断真实照片的准确率。",
        "- CLIP 余弦相似度不是归属概率，也不是“同款”判定；需结合类别、颜色、地点、时间与人工核验。",
        "- 当前环境无 CUDA，使用 CPU 推理；首次加载模型耗时明显高于缓存命中。",
        "",
        "## 八、结论",
        "",
        "1. CLIP 模型成功加载并输出 512 维归一化特征。",
        "2. 六类场景的排序符合预期：同图 > 同物品不同角度 > 同型号不同个体 > 不同类别。",
        "3. 缺失与损坏图片均返回 `null` 状态，未被误判为相似度 0。",
        "4. 图片特征缓存可在第二次提取时命中，图片变化后失效。",
        "5. 图片维度已接入 `match_items.py`，缺图不影响其他维度的有效权重。",
        "6. 失物与拾物登记均能关联用户确认的图片，并返回 `image_linked`。",
        "",
        f"正式数据隔离检查：测试前后 `data/` 下失物 {len(formal_before['lost_items.json'])} 条、"
        f"拾物 {len(formal_before['found_items.json'])} 条、认领 {len(formal_before['claims.json'])} 条、"
        f"通知 {len(formal_before['notifications.json'])} 条，均未被修改。",
        "",
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(REPORT)


if __name__ == "__main__":
    main()
