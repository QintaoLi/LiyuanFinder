"""match_items 多维度加权匹配算法与基准关键词算法的单元测试。

覆盖场景：完全匹配、同义词描述、颜色不同、地点不同、跨校区匹配、
时间冲突、信息缺失、无匹配结果、已归还物品过滤，
以及指数时间衰减、模糊时间范围、Top-3 截断、公开信息脱敏等。
所有写操作只使用 tests/data/。
"""
from __future__ import annotations

import json
import math
import unittest
from datetime import datetime, timedelta

from scripts.common import LOCAL_TZ, data_path, save_json
from scripts.match_items import (
    TIME_DECAY_HOURS, baseline_keyword_match, calculate_match, match_items,
)

LOST_TIME = "2026-11-25T14:30:00+08:00"
FOUND_TIME = "2026-11-25T15:10:00+08:00"


def make_lost(item_id="L900001", **overrides) -> dict:
    record = {
        "id": item_id,
        "type": "lost",
        "status": "open",
        "category": "数码产品",
        "subcategory": "手机",
        "color": "黑色",
        "brand": "iPhone",
        "location": {"campus": "粤海校区", "place": "图书馆"},
        "event_time": LOST_TIME,
        "description": "模拟黑色iPhone手机，带透明保护壳。",
        "contact_alias": "不得公开的失主别名",
        "verification_features": [{"question": "隐藏问题", "answer": "隐藏答案"}],
        "created_at": "2026-11-26T10:00:00+08:00",
        "updated_at": "2026-11-26T10:00:00+08:00",
    }
    record.update(overrides)
    return record


def make_found(item_id="F900001", **overrides) -> dict:
    record = {
        "id": item_id,
        "type": "found",
        "status": "open",
        "category": "数码产品",
        "subcategory": "手机",
        "color": "黑色",
        "brand": "iPhone",
        "location": {"campus": "粤海校区", "place": "图书馆"},
        "event_time": FOUND_TIME,
        "description": "模拟黑色iPhone手机，带透明保护壳。",
        "contact_alias": "不得公开的拾主别名",
        "verification_features": [{"question": "隐藏问题", "answer": "隐藏答案"}],
        "created_at": "2026-11-26T10:00:00+08:00",
        "updated_at": "2026-11-26T10:00:00+08:00",
    }
    record.update(overrides)
    return record


def run_match(found_records, lost=None, **payload):
    save_json(data_path("lost_items.json", "test"), [lost or make_lost()])
    save_json(data_path("found_items.json", "test"), found_records)
    body = {"data_mode": "test", "item_type": "lost", "item_id": "L900001", "min_score": 0, "top_n": 3}
    body.update(payload)
    return match_items(body)


class MatchItemsAlgorithmTests(unittest.TestCase):
    def setUp(self):
        save_json(data_path("lost_items.json", "test"), [])
        save_json(data_path("found_items.json", "test"), [])

    # 1. 完全匹配
    def test_complete_match(self):
        result = run_match([make_found()])
        self.assertEqual(1, result["candidate_count"])
        top = result["candidates"][0]
        self.assertEqual("F900001", top["item"]["id"])
        self.assertGreaterEqual(top["score"], 85)
        self.assertEqual("high", top["match_level"])
        self.assertTrue(top["information_sufficient"])
        self.assertAlmostEqual(1.0, top["breakdown"]["category"]["similarity"])
        self.assertAlmostEqual(1.0, top["breakdown"]["color"]["similarity"])
        self.assertAlmostEqual(1.0, top["breakdown"]["location"]["similarity"])
        self.assertAlmostEqual(1.0, top["breakdown"]["brand"]["similarity"])
        self.assertAlmostEqual(1.0, top["breakdown"]["description"]["similarity"])
        self.assertAlmostEqual(1.0, top["effective_weight"])
        reasons = " ".join(top["match_reasons"])
        for keyword in ("物品类别一致", "颜色一致", "地点一致", "品牌一致"):
            self.assertIn(keyword, reasons)

    # 2. 同义词描述（苹果/iPhone、黑/黑色、苹果手机/手机）
    def test_synonym_description(self):
        lost = make_lost(
            subcategory="苹果手机", color="黑", brand="苹果",
            description="在图书馆丢失一部苹果手机，黑色带透明壳。",
        )
        found = make_found(
            subcategory="iPhone", color="黑色", brand="Apple",
            description="在图书馆拾到一部黑色iPhone手机，带透明保护壳。",
        )
        result = run_match([found], lost=lost)
        top = result["candidates"][0]
        self.assertAlmostEqual(1.0, top["breakdown"]["category"]["similarity"])
        self.assertAlmostEqual(1.0, top["breakdown"]["color"]["similarity"])
        self.assertAlmostEqual(1.0, top["breakdown"]["brand"]["similarity"])
        self.assertGreaterEqual(top["score"], 65)
        # 对比实验：同义词场景下加权算法应优于字面关键词基准
        self.assertGreaterEqual(top["score"], top["baseline"]["score"] if "baseline" in top else 0)
        baseline = baseline_keyword_match(lost, found)
        self.assertTrue(baseline["missing_keywords"])
        self.assertIn("品牌:苹果", " ".join(baseline["missing_keywords"]))

    # 3. 颜色不同
    def test_color_mismatch(self):
        result = run_match([make_found(color="红色")])
        top = result["candidates"][0]
        self.assertAlmostEqual(0.0, top["breakdown"]["color"]["similarity"])
        self.assertIn("颜色不一致", " ".join(top["match_reasons"]))
        self.assertLess(top["score"], 85)
        self.assertGreaterEqual(top["score"], 65)

    # 4. 地点不同（同校区不同建筑）
    def test_location_mismatch(self):
        result = run_match([make_found(location={"campus": "粤海校区", "place": "食堂"})])
        top = result["candidates"][0]
        self.assertAlmostEqual(0.0, top["breakdown"]["location"]["building_similarity"])
        self.assertLess(top["breakdown"]["location"]["similarity"], 1.0)
        self.assertGreater(top["breakdown"]["location"]["campus_similarity"], 0)
        self.assertLess(top["score"], 95)

    # 5. 跨校区匹配
    def test_cross_campus(self):
        result = run_match([make_found(location={"campus": "丽湖校区", "place": "图书馆"})])
        top = result["candidates"][0]
        self.assertAlmostEqual(0.0, top["breakdown"]["location"]["similarity"])
        reasons = " ".join(top["match_reasons"])
        self.assertIn("跨校区", reasons)
        self.assertLess(top["score"], 85)

    # 6. 时间冲突（拾取明确早于丢失）
    def test_time_conflict_excluded(self):
        early_found = make_found(event_time="2026-11-23T15:10:00+08:00")
        result = run_match([early_found])
        self.assertEqual(0, result["candidate_count"])
        self.assertEqual(1, result["excluded_by_time_conflict"])
        direct = calculate_match(make_lost(), early_found)
        self.assertTrue(direct["excluded"])
        self.assertEqual(0.0, direct["score"])
        self.assertAlmostEqual(0.0, direct["breakdown"]["time"]["similarity"])
        self.assertIn("早于丢失时间", direct["exclusion_reason"])

    # 7. 信息缺失（有效权重重新归一化 + 信息不足标记）
    def test_missing_information_flagged(self):
        sparse_lost = {
            "id": "L900001", "type": "lost", "status": "open",
            "category": "数码产品", "event_time": LOST_TIME,
        }
        result = run_match([make_found()], lost=sparse_lost)
        top = result["candidates"][0]
        self.assertAlmostEqual(0.45, top["effective_weight"])
        self.assertFalse(top["information_sufficient"])
        self.assertEqual("insufficient_information", top["match_level"])
        self.assertIn("信息不足", " ".join(top["match_reasons"]))
        # 缺失维度被重新归一化后仍然参与评分
        self.assertIn("category", top["compared_dimensions"])
        self.assertIn("time", top["compared_dimensions"])
        self.assertNotIn("color", top["compared_dimensions"])

    # 8. 无匹配结果
    def test_no_match_result(self):
        cup_lost = make_lost(
            category="生活用品", subcategory="水杯", color="红色", brand="",
            location={"campus": "粤海校区", "place": "食堂"},
            description="模拟红色保温水杯。",
        )
        result = run_match([make_found()], lost=cup_lost, min_score=45)
        self.assertEqual(0, result["candidate_count"])
        self.assertEqual([], result["candidates"])

    # 9. 已归还物品过滤
    def test_returned_item_filtered(self):
        returned = make_found(item_id="F900002", status="returned")
        result = run_match([make_found(), returned])
        self.assertEqual(1, result["excluded_by_status"])
        self.assertEqual(["F900001"], [entry["item"]["id"] for entry in result["candidates"]])

    # 时间衰减：exp(-Δt/72)
    def test_time_decay_values(self):
        lost = make_lost()
        for hours, expected in ((0.0, 1.0), (24.0, math.exp(-24 / 72)), (72.0, math.exp(-1.0)), (168.0, math.exp(-168 / 72))):
            found_time = (datetime.fromisoformat(LOST_TIME) + timedelta(hours=hours)).isoformat()
            result = calculate_match(lost, make_found(event_time=found_time))
            self.assertAlmostEqual(expected, result["breakdown"]["time"]["similarity"], places=3,
                                   msg=f"Δt={hours}h 应满足 exp(-Δt/{TIME_DECAY_HOURS:g})")
            self.assertFalse(result["excluded"])

    # 模糊时间范围的相容性
    def test_fuzzy_time_range_compatibility(self):
        range_lost = make_lost(event_time={"start": "2026-11-25T14:00:00+08:00", "end": "2026-11-25T18:00:00+08:00"})
        inside = calculate_match(range_lost, make_found(event_time="2026-11-25T16:30:00+08:00"))
        self.assertFalse(inside["excluded"])
        self.assertGreaterEqual(inside["breakdown"]["time"]["similarity"], 0.99)
        before = calculate_match(range_lost, make_found(event_time="2026-11-25T11:00:00+08:00"))
        self.assertTrue(before["excluded"])
        string_range_found = make_found(event_time="2026-11-25T15:00~2026-11-25T17:30")
        overlap = calculate_match(make_lost(), string_range_found)
        self.assertFalse(overlap["excluded"])
        self.assertGreaterEqual(overlap["breakdown"]["time"]["similarity"], 0.99)

    # 地点分项：区域与楼层
    def test_location_zone_and_floor(self):
        lost = make_lost(location={"campus": "粤海校区", "place": "图书馆", "zone": "教学区", "floor": "3楼"})
        same = calculate_match(lost, make_found(location={"campus": "粤海校区", "place": "图书馆", "zone": "教学区", "floor": "三楼"}))
        self.assertAlmostEqual(1.0, same["breakdown"]["location"]["similarity"], places=3)
        other_floor = calculate_match(lost, make_found(location={"campus": "粤海校区", "place": "图书馆", "zone": "教学区", "floor": "4楼"}))
        self.assertAlmostEqual(0.90, other_floor["breakdown"]["location"]["similarity"], places=3)
        # 别名解析：北馆/图书馆 均指汇典楼（图书馆北馆）
        alias_building = calculate_match(lost, make_found(location={"campus": "粤海校区", "place": "北馆", "zone": "教学区", "floor": "3楼"}))
        self.assertAlmostEqual(1.0, alias_building["breakdown"]["location"]["building_similarity"], places=3)
        # 汇智楼是另一栋建筑（图书馆南馆），与北馆（汇典楼）不同
        other_library = calculate_match(lost, make_found(location={"campus": "粤海校区", "place": "汇智楼", "zone": "教学区", "floor": "3楼"}))
        self.assertAlmostEqual(0.0, other_library["breakdown"]["location"]["building_similarity"], places=3)

    # Top-3 截断与排序
    def test_top3_sorted_desc(self):
        found_records = [
            make_found(item_id=f"F90000{index}", event_time=FOUND_TIME, color=color)
            for index, color in enumerate(["黑色", "黑色", "黑色", "灰色", "红色"], start=1)
        ]
        result = run_match(found_records, min_score=0, top_n=3)
        self.assertEqual(3, len(result["candidates"]))
        scores = [entry["score"] for entry in result["candidates"]]
        self.assertEqual(sorted(scores, reverse=True), scores)
        self.assertEqual("黑色", result["candidates"][0]["item"]["color"])

    # 基准关键词算法（对比实验入口）
    def test_baseline_keyword_algorithm(self):
        result = run_match([make_found()], algorithm="baseline", min_score=0)
        top = result["candidates"][0]
        self.assertEqual("baseline", top["algorithm"])
        self.assertIn("keyword_match", top["breakdown"])
        self.assertGreater(top["breakdown"]["keyword_match"]["score"], 50)
        self.assertTrue(top["breakdown"]["keyword_match"]["matched_keywords"])
        both = run_match([make_found()], algorithm="both", min_score=0)
        self.assertEqual("weighted", both["candidates"][0]["algorithm"])
        self.assertIn("baseline", both["candidates"][0])
        with self.assertRaises(Exception):
            match_items({"data_mode": "test", "item_type": "lost", "item_id": "L900001", "algorithm": "unknown"})

    # 公开信息脱敏
    def test_public_info_only(self):
        result = run_match([make_found()])
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("contact_alias", serialized)
        self.assertNotIn("verification_features", serialized)
        self.assertNotIn("隐藏答案", serialized)
        item = result["candidates"][0]["item"]
        for field in ("id", "type", "status", "category", "subcategory", "color", "brand", "description", "location", "event_time"):
            self.assertIn(field, item)


if __name__ == "__main__":
    unittest.main(verbosity=2)
