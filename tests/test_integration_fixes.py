"""技能集成测试中发现缺陷的回归用例：仅日期时间精度（匹配与查询）、结构化类目归一、短编号规范。
所有写操作只使用 tests/data/。
"""
from __future__ import annotations

import unittest

from scripts.common import TEST_DATA_DIR, data_path, load_json, normalize_item_id, save_json
from scripts.match_items import calculate_match, match_items
from scripts.register_found import register_found
from scripts.register_lost import register_lost
from scripts.search_items import search_items
from scripts.verify_claim import verify_claim

LOST_TIME = "2026-11-25T14:30:00+08:00"
FOUND_TIME = "2026-11-25T15:10:00+08:00"
MOCK_FEATURE = [{"question": "保护壳内侧刻着哪两个模拟字母？", "answer": "LY"}]


def _lost(**extra):
    return {
        "data_mode": "test", "confirm": True,
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "campus": "粤海校区", "location": "汇典楼", "event_time": LOST_TIME,
        "description": "2026年11月25日14:30在粤海校区图书馆丢失一部黑色iPhone手机。", **extra,
    }


def _found(**extra):
    return {
        "data_mode": "test", "confirm": True,
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "campus": "粤海校区", "location": "汇典楼", "event_time": FOUND_TIME,
        "description": "2026年11月25日15:10在粤海校区图书馆拾到一部黑色iPhone手机。",
        "verification_features": MOCK_FEATURE, **extra,
    }


class DateOnlyPrecisionTests(unittest.TestCase):
    """仅含日期的事件时间表示“当天未知时刻”，按整天区间处理，不得补造钟点。"""

    def test_date_only_found_on_same_day_is_not_a_conflict(self):
        result = calculate_match({"event_time": LOST_TIME}, {"event_time": "2026-11-25"})
        self.assertFalse(result["excluded"])
        self.assertAlmostEqual(1.0, result["breakdown"]["time"]["similarity"])

    def test_date_only_found_on_previous_day_is_a_conflict(self):
        result = calculate_match({"event_time": LOST_TIME}, {"event_time": "2026-11-24"})
        self.assertTrue(result["excluded"])
        self.assertIn("时间冲突", " ".join(result["match_reasons"]))

    def test_date_only_found_before_date_only_lost_is_a_conflict(self):
        # 双方都只有日期时，拾取日期早于丢失日期（前一日或更早）仍然排除
        result = calculate_match({"event_time": "2026-11-25"}, {"event_time": "2026-11-24"})
        self.assertTrue(result["excluded"])
        self.assertEqual(0.0, result["score"])

    def test_date_only_found_same_day_early_lost_time_is_not_a_conflict(self):
        result = calculate_match({"event_time": "2026-11-25T01:00:00+08:00"}, {"event_time": "2026-11-25"})
        self.assertFalse(result["excluded"])

    def test_date_only_lost_covers_the_whole_day(self):
        result = calculate_match({"event_time": "2026-11-25"}, {"event_time": "2026-11-25T18:05:00+08:00"})
        self.assertFalse(result["excluded"])
        self.assertAlmostEqual(1.0, result["breakdown"]["time"]["similarity"])

    def test_timed_found_clearly_before_lost_is_still_a_conflict(self):
        result = calculate_match({"event_time": LOST_TIME}, {"event_time": "2026-11-25T10:00:00+08:00"})
        self.assertTrue(result["excluded"])
        self.assertEqual(0.0, result["score"])

    def test_two_hour_tolerance_is_unchanged(self):
        result = calculate_match({"event_time": LOST_TIME}, {"event_time": "2026-11-25T12:30:00+08:00"})
        self.assertFalse(result["excluded"])
        self.assertAlmostEqual(1.0, result["breakdown"]["time"]["similarity"])


class StructuredCategoryTests(unittest.TestCase):
    def setUp(self):
        save_json(data_path("lost_items.json", "test"), [])
        save_json(data_path("found_items.json", "test"), [])

    def test_structured_legacy_category_name_is_normalized(self):
        result = register_lost(_lost(category="数码产品"))
        self.assertEqual("registered", result["status"])
        self.assertEqual("电子产品", result["item"]["category"])
        self.assertEqual("手机", result["item"]["subcategory"])

    def test_category_is_made_consistent_with_subcategory(self):
        result = register_lost({
            **_lost(), "category": "服饰箱包", "subcategory": "背包",
            "description": "在粤海校区图书馆丢失一个背包。",
        })
        self.assertEqual(("箱包", "背包"), (result["item"]["category"], result["item"]["subcategory"]))

    def test_unknown_category_and_subcategory_are_preserved(self):
        result = register_lost({
            **_lost(), "category": "玩具", "subcategory": "毛绒玩具",
            "description": "在粤海校区图书馆丢失一个毛绒玩具。",
        })
        self.assertEqual(("玩具", "毛绒玩具"), (result["item"]["category"], result["item"]["subcategory"]))


class ShortItemIdTests(unittest.TestCase):
    def setUp(self):
        for filename in ("lost_items.json", "found_items.json", "claims.json", "notifications.json"):
            save_json(data_path(filename, "test"), [])
        save_json(data_path("private/verification.json", "test"), {})
        register_lost(_lost())
        register_found(_found())

    def test_normalize_item_id(self):
        self.assertEqual("F000001", normalize_item_id("f001"))
        self.assertEqual("L000001", normalize_item_id(" L 1"))
        self.assertEqual("L000001", normalize_item_id("L-000001"))
        self.assertEqual("", normalize_item_id(None))
        self.assertEqual("X1", normalize_item_id("X1"))

    def test_match_accepts_short_id(self):
        result = match_items({"data_mode": "test", "item_type": "lost", "item_id": "L1", "min_score": 0})
        self.assertEqual("L000001", result["source_item"]["id"])
        self.assertEqual("F000001", result["candidates"][0]["item"]["id"])

    def test_verify_accepts_short_id_and_counts_attempts_under_canonical_id(self):
        questions = verify_claim({"data_mode": "test", "found_item_id": "F1"})
        self.assertEqual("verification_required", questions["status"])
        submitted = verify_claim({
            "data_mode": "test", "found_item_id": "F1", "answers": ["LY"], "confirm": True,
        })
        self.assertEqual("pending_human_review", submitted["status"])
        self.assertEqual("F000001", submitted["claim"]["found_item_id"])
        self.assertEqual(1, submitted["attempts_used"])
        # 用六位编号再查询，剩余次数必须已扣减：改写编号不能绕过次数限制
        again = verify_claim({"data_mode": "test", "found_item_id": "F000001"})
        self.assertEqual(4, again["remaining_attempts"])
        self.assertEqual(1, len(load_json(TEST_DATA_DIR / "claims.json", [])))


class SearchDateRangeTests(unittest.TestCase):
    """查询时间范围与仅日期记录：当天未知时刻应与该日的任何子区间求交集。"""

    def setUp(self):
        save_json(data_path("lost_items.json", "test"), [
            {"id": "L000001", "type": "lost", "status": "open", "category": "生活用品", "subcategory": "雨伞",
             "description": "模拟记录。", "event_time": "2026-11-25", "created_at": "2026-11-26T12:00:00+08:00"},
            {"id": "L000002", "type": "lost", "status": "open", "category": "生活用品", "subcategory": "雨伞",
             "description": "模拟记录。", "event_time": "2026-11-25T16:00:00+08:00", "created_at": "2026-11-26T12:00:00+08:00"},
            {"id": "L000003", "type": "lost", "status": "open", "category": "生活用品", "subcategory": "雨伞",
             "description": "模拟记录。", "event_time": "2026-11-24", "created_at": "2026-11-26T12:00:00+08:00"},
        ])
        save_json(data_path("found_items.json", "test"), [])

    def _ids(self, **extra):
        return sorted(entry["item"]["id"] for entry in search_items({"data_mode": "test", **extra})["results"])

    def test_afternoon_range_includes_date_only_record_of_that_day(self):
        self.assertEqual(["L000001", "L000002"], self._ids(
            date_from="2026-11-25T12:00:00+08:00", date_to="2026-11-25T18:00:00+08:00"))

    def test_whole_day_range_and_other_days(self):
        self.assertEqual(["L000001", "L000002"], self._ids(
            date_from="2026-11-25T00:00:00+08:00", date_to="2026-11-25T23:59:59+08:00"))
        self.assertEqual(["L000003"], self._ids(
            date_from="2026-11-24T00:00:00+08:00", date_to="2026-11-24T23:59:59+08:00"))
        self.assertEqual([], self._ids(date_from="2026-11-26T00:00:00+08:00"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
