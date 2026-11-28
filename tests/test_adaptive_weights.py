"""自适应匹配权重机制的单元测试。

覆盖场景：
1. 权重知识库加载与权重和校验（每个类别权重和为 1）。
2. 按目标物品类别（含子类覆盖）选择权重配置。
3. 固定权重与自适应权重两种模式共存。
4. 缺失特征不参与计算，有效权重重新归一化。
5. 有效信息不足时不判高度匹配。
6. 类别冲突降权、型号/品牌冲突、时间冲突过滤。
7. 图片相似度启用后，缺图时标记不可用，不生成虚假值。

所有写操作只使用 tests/data/，不触碰正式 data/。
"""
from __future__ import annotations

import json
import unittest

from scripts.common import data_path, load_json, save_json
from scripts.match_items import (
    BASE_DIR,
    WEIGHTS,
    calculate_match,
    image_similarity_available,
    load_weight_knowledge,
    match_items,
    resolve_weight_config,
)

LOST_TIME = "2026-11-25T14:30:00+08:00"
FOUND_TIME = "2026-11-25T15:10:00+08:00"


def make_item(item_id, type_, **overrides):
    record = {
        "id": item_id,
        "type": type_,
        "status": "open",
        "category": "电子产品",
        "subcategory": "手机",
        "color": "黑色",
        "brand": "iPhone",
        "location": {"campus": "粤海校区", "place": "图书馆"},
        "event_time": LOST_TIME if type_ == "lost" else FOUND_TIME,
        "description": "黑色iPhone手机，带透明保护壳。",
        "created_at": "2026-11-26T10:00:00+08:00",
        "updated_at": "2026-11-26T10:00:00+08:00",
    }
    record.update(overrides)
    return record


class AdaptiveWeightConfigTests(unittest.TestCase):
    """权重配置与选择逻辑测试。"""

    def test_01_knowledge_loads_and_weights_sum_to_one(self):
        knowledge = load_weight_knowledge()
        self.assertIn("categories", knowledge)
        categories = knowledge["categories"]
        self.assertGreaterEqual(len(categories), 7)
        for name, config in categories.items():
            weights = config["weights"]
            total = sum(weights.values())
            self.assertAlmostEqual(1.0, total, places=6,
                                   msg=f"类别 {name} 权重和应为 1，实际 {total}")
            self.assertIn("reason", config)
            # 图片维度已启用，权重 0.10；缺失图片时不参与归一化
            self.assertAlmostEqual(0.10, weights.get("image", 0.0), places=6)

    def test_02_image_similarity_available(self):
        self.assertTrue(image_similarity_available())
        knowledge = load_weight_knowledge()
        self.assertTrue(knowledge.get("image_available", False))

    def test_03_resolve_weight_by_category(self):
        config = resolve_weight_config("电子产品", "手机")
        self.assertEqual("电子产品", config["key"])
        self.assertEqual("category", config["source"])
        self.assertAlmostEqual(0.17, config["weights"]["brand"])

    def test_04_resolve_weight_by_subcategory_override(self):
        # 雨伞、教材、校园卡 有子类覆盖
        umbrella = resolve_weight_config("生活用品", "雨伞")
        self.assertEqual("雨伞", umbrella["key"])
        self.assertEqual("subcategory", umbrella["source"])

        textbook = resolve_weight_config("学习用品", "教材")
        self.assertEqual("书籍", textbook["key"])
        self.assertEqual("subcategory", textbook["source"])

        campus_card = resolve_weight_config("证件卡片", "校园卡")
        self.assertEqual("证件卡片", campus_card["key"])

    def test_05_resolve_weight_fallback_to_default(self):
        config = resolve_weight_config("不存在的类别", "")
        self.assertEqual("其他物品", config["key"])
        self.assertEqual("default", config["source"])

    def test_06_distinct_weights_per_category(self):
        """不同类别应产生不同的权重配置（电子 vs 证件卡片）。"""
        electronic = resolve_weight_config("电子产品", "手机")["weights"]
        card = resolve_weight_config("证件卡片", "校园卡")["weights"]
        self.assertNotEqual(electronic["category"], card["category"])
        self.assertGreater(card["category"], electronic["color"])


class AdaptiveMatchScoreTests(unittest.TestCase):
    """自适应匹配评分与冲突处理测试。"""

    def setUp(self):
        save_json(data_path("lost_items.json", "test"), [])
        save_json(data_path("found_items.json", "test"), [])

    def _run(self, lost, found_list, **payload):
        save_json(data_path("lost_items.json", "test"), [lost])
        save_json(data_path("found_items.json", "test"), found_list)
        body = {"data_mode": "test", "item_type": "lost", "item_id": lost["id"],
                "min_score": 0, "top_n": 3, "weight_mode": "adaptive"}
        body.update(payload)
        return match_items(body)

    def test_07_adaptive_mode_selects_weight_and_reports_it(self):
        lost = make_item("L910001", "lost")
        found = make_item("F910001", "found")
        result = self._run(lost, [found])
        self.assertEqual("adaptive", result["weight_mode"])
        self.assertIsNotNone(result["weight_config"])
        self.assertEqual("电子产品", result["weight_config"]["key"])
        self.assertTrue(result["image_similarity_available"])
        top = result["candidates"][0]
        self.assertEqual("adaptive", top["weight_mode"])
        # 品牌维度应采用电子产品配置的 0.17（而非固定 0.10）
        self.assertAlmostEqual(0.17, top["breakdown"]["brand"]["original_weight"], places=3)
        # 双方未关联图片时，图片维度标记不可用且不参与评分
        self.assertFalse(top["breakdown"]["image"]["available"])
        self.assertIsNone(top["breakdown"]["image"]["similarity"])

    def test_08_fixed_mode_keeps_original_weights(self):
        lost = make_item("L910001", "lost")
        found = make_item("F910001", "found")
        save_json(data_path("lost_items.json", "test"), [lost])
        save_json(data_path("found_items.json", "test"), [found])
        result = match_items({"data_mode": "test", "item_type": "lost", "item_id": "L910001",
                              "min_score": 0, "top_n": 1, "weight_mode": "fixed"})
        self.assertEqual("fixed", result["weight_mode"])
        top = result["candidates"][0]
        self.assertAlmostEqual(0.10, top["breakdown"]["brand"]["original_weight"], places=3)
        self.assertEqual(WEIGHTS, result["weights"])

    def test_09_missing_feature_renormalized(self):
        """缺失颜色与品牌时，应不参与计算并按剩余有效权重重新归一化。"""
        lost = make_item("L910001", "lost", color="", brand="")
        found = make_item("F910001", "found")
        result = self._run(lost, [found])
        top = result["candidates"][0]
        self.assertNotIn("color", top["compared_dimensions"])
        self.assertNotIn("brand", top["compared_dimensions"])
        self.assertIn("category", top["compared_dimensions"])
        # 有效权重 < 1（color 0.10 + brand 0.17 未参与）
        self.assertLess(top["effective_weight"], 1.0)

    def test_10_insufficient_info_not_high_match(self):
        """只有类别可用时，有效权重不足，不得判高度匹配。"""
        sparse_lost = {
            "id": "L910001", "type": "lost", "status": "open",
            "category": "电子产品", "subcategory": "手机",
            "event_time": LOST_TIME,
        }
        found = make_item("F910001", "found")
        result = self._run(sparse_lost, [found])
        top = result["candidates"][0]
        self.assertFalse(top["information_sufficient"])
        self.assertLess(top["effective_weight_percent"], 60)
        self.assertEqual("insufficient_information", top["match_level"])
        self.assertNotEqual("high", top["match_level"])

    def test_11_category_conflict_penalized(self):
        """类别完全不同时应触发类别冲突降权。"""
        lost = make_item("L910001", "lost", category="电子产品", subcategory="手机")
        found = make_item("F910001", "found", category="生活用品", subcategory="水杯",
                          color="红色", brand="")
        result = self._run(lost, [found])
        top = result["candidates"][0]
        self.assertTrue(top["conflicts"]["category"])
        self.assertIn("类别冲突", " ".join(top["match_reasons"]))

    def test_12_brand_conflict_recorded(self):
        """双方品牌均有值且完全不同时，记录品牌冲突。"""
        lost = make_item("L910001", "lost", brand="iPhone")
        found = make_item("F910001", "found", brand="Huawei")
        result = self._run(lost, [found])
        top = result["candidates"][0]
        self.assertTrue(top["conflicts"]["brand"])
        self.assertAlmostEqual(0.0, top["breakdown"]["brand"]["similarity"])
        self.assertIn("品牌冲突", " ".join(top["match_reasons"]))

    def test_13_time_conflict_excluded(self):
        """拾取时间明显早于丢失时间应被排除。"""
        lost = make_item("L910001", "lost")
        early = make_item("F910001", "found", event_time="2026-11-23T15:10:00+08:00")
        result = self._run(lost, [early])
        self.assertEqual(0, result["candidate_count"])
        self.assertEqual(1, result["excluded_by_time_conflict"])

    def test_14_weight_mode_invalid_rejected(self):
        with self.assertRaises(Exception) as ctx:
            match_items({"data_mode": "test", "item_type": "lost", "item_id": "L910001",
                         "weight_mode": "unknown"})
        # BusinessError 的 code 应为 invalid_weight_mode
        exc = ctx.exception
        self.assertTrue(hasattr(exc, "code"))
        self.assertEqual("invalid_weight_mode", exc.code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
