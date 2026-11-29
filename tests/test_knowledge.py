"""校园知识库功能测试：地点简称/别别名识别、物品同义词识别、跨校区匹配。

数据来源：knowledge/campus_locations.json（按校区-区域-建筑-楼层层级）、
knowledge/item_categories.json（八大类目 + 同义词映射）。
所有写操作只使用 tests/data/。
"""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone

from scripts.common import (
    BASE_DIR, _extract_datetime, build_draft, data_path, extract_item_info, load_campus_knowledge,
    load_category_knowledge, normalize_floor, resolve_campus, resolve_place,
    resolve_category_text, save_json,
)
from scripts.match_items import calculate_match
from scripts.register_lost import register_lost
from scripts.search_items import search_items


def make_record(item_id, item_type, campus, place, **overrides) -> dict:
    record = {
        "id": item_id, "type": item_type, "status": "open",
        "category": "电子产品", "subcategory": "手机",
        "color": "黑色", "brand": "iPhone",
        "location": {"campus": campus, "zone": "图书馆区", "place": place},
        "event_time": "2026-11-25T14:30:00+08:00",
        "description": "模拟黑色iPhone手机。",
        "created_at": "2026-11-26T10:00:00+08:00",
        "updated_at": "2026-11-26T10:00:00+08:00",
    }
    record.update(overrides)
    return record


class KnowledgeBaseStructureTests(unittest.TestCase):
    def test_campus_knowledge_hierarchy(self):
        knowledge = load_campus_knowledge()
        campus_names = set(knowledge["campus_names"].values())
        self.assertEqual({"粤海校区", "丽湖校区"}, campus_names)
        for campus in knowledge["campuses"]:
            self.assertTrue(campus.get("zones"), f"{campus['name']} 应包含区域层级")
            for zone in campus["zones"]:
                self.assertTrue(zone.get("buildings"), f"{campus['name']}/{zone['name']} 应包含建筑")
                for building in zone["buildings"]:
                    for field in ("name", "full_name", "floors", "floors_note", "verified", "source"):
                        self.assertIn(field, building)
                    self.assertIsInstance(building["floors"], list)

    def test_unverified_entries_marked_and_no_coordinates(self):
        raw = json.loads((BASE_DIR / "knowledge" / "campus_locations.json").read_text(encoding="utf-8"))
        self.assertIn("待确认", json.dumps(raw, ensure_ascii=False))
        forbidden_keys = {"latitude", "longitude", "lat", "lng", "x", "y", "distance_m", "经度", "纬度"}
        for campus in raw["campuses"]:
            for zone in campus["zones"]:
                for building in zone["buildings"]:
                    self.assertIn("source", building, "每个建筑必须给出来源")
                    self.assertFalse(
                        forbidden_keys & set(building.keys()),
                        f"{building['name']} 不得包含坐标/距离字段",
                    )

    def test_category_knowledge_eight_groups(self):
        knowledge = load_category_knowledge()
        names = [group["name"] for group in knowledge["categories"]]
        expected = {"电子产品", "学习用品", "生活用品", "衣物饰品", "证件卡片", "体育用品", "箱包", "其他物品"}
        self.assertEqual(expected, set(names))
        # 旧版类目名兼容
        self.assertEqual("电子产品", knowledge["category_aliases"]["数码产品"])
        self.assertEqual("学习用品", knowledge["category_aliases"]["书籍文具"])
        self.assertEqual("生活用品", knowledge["category_aliases"]["钥匙用品"])
        self.assertEqual("衣物饰品", knowledge["category_aliases"]["服饰箱包"])

    def test_floor_normalization(self):
        cases = {
            "3楼": "3", "三楼": "3", "3层": "3", "F3": "3", "f3": "3",
            "B1": "-1", "b1": "-1", "负一层": "-1", "负1楼": "-1", "十二楼": "12", "十楼": "10",
        }
        for raw, expected in cases.items():
            self.assertEqual(expected, normalize_floor(raw), msg=f"{raw} 应标准化为 {expected}")


class LocationAbbreviationTests(unittest.TestCase):
    """地点简称、别名与层级识别。"""

    def test_campus_short_names(self):
        self.assertEqual("粤海校区", resolve_campus("粤海"))
        self.assertEqual("粤海校区", resolve_campus("后海校区"))
        self.assertEqual("粤海校区", resolve_campus("深大本部"))
        self.assertEqual("丽湖校区", resolve_campus("丽湖"))
        self.assertEqual("丽湖校区", resolve_campus("西丽校区"))
        self.assertEqual("丽湖校区", resolve_campus("西丽"))

    def test_building_alias_resolution(self):
        self.assertEqual("汇典楼", resolve_place("图书馆", "粤海校区"))
        self.assertEqual("汇典楼", resolve_place("北馆", "粤海校区"))
        self.assertEqual("汇典楼", resolve_place("图书馆北馆", "粤海校区"))
        self.assertEqual("汇文楼", resolve_place("文科楼", "粤海校区"))
        self.assertEqual("启明楼", resolve_place("中央图书馆", "丽湖校区"))
        self.assertEqual("启明楼", resolve_place("丽湖图书馆", "丽湖校区"))
        self.assertEqual("至快体育场", resolve_place("体育场", "丽湖校区"))
        self.assertEqual("田径运动场", resolve_place("操场", "粤海校区"))

    def test_extract_with_abbreviations(self):
        info = extract_item_info("2026年11月25日14:30在后海校区北馆丢了一部黑色手机")
        self.assertEqual("粤海校区", info["location"]["campus"])
        self.assertEqual("汇典楼", info["location"]["place"])
        self.assertEqual("图书馆区", info["location"]["zone"])
        info = extract_item_info("昨天在西丽校区中央图书馆捡到一张校园卡")
        self.assertEqual("丽湖校区", info["location"]["campus"])
        self.assertEqual("启明楼", info["location"]["place"])
        info = extract_item_info("在丽湖的伐木食堂捡到保温杯")
        self.assertEqual("丽湖校区", info["location"]["campus"])
        self.assertEqual("伐木餐厅", info["location"]["place"])

    def test_extract_zone_and_floor(self):
        info = extract_item_info("在粤海校区汇典楼三楼丢了一支笔")
        self.assertEqual("汇典楼", info["location"]["place"])
        self.assertEqual("图书馆区", info["location"]["zone"])
        self.assertEqual("三楼", info["location"]["floor"])
        self.assertEqual("3", normalize_floor(info["location"]["floor"]))

    def test_ambiguous_place_keeps_campus_unknown(self):
        info = extract_item_info("在图书馆丢了一部手机")
        self.assertEqual("", info["location"]["campus"])
        self.assertIn(info["location"]["place"], {"汇典楼", "启明楼"})


class ItemSynonymTests(unittest.TestCase):
    """物品同义词识别。"""

    def test_synonym_extraction(self):
        cases = [
            ("捡到一个保温杯", "生活用品", "水杯"),
            ("丢了一部苹果手机", "电子产品", "手机"),
            ("捡到一台笔记本电脑", "电子产品", "笔记本电脑"),
            ("丢了一根数据线", "电子产品", "数据线"),
            ("捡到一张饭卡", "证件卡片", "校园卡"),
            ("丢了一张深圳通", "证件卡片", "交通卡"),
            ("捡到一个黑色双肩包", "箱包", "背包"),
            ("丢了一个钱包", "箱包", "钱包"),
            ("捡到一件卫衣", "衣物饰品", "外套"),
            ("丢了一个篮球", "体育用品", "球类"),
            ("捡到一把折叠伞", "生活用品", "雨伞"),
            ("丢了一串钥匙", "生活用品", "钥匙"),
            ("捡到一本高等数学", "学习用品", "教材"),
        ]
        for text, category, subcategory in cases:
            info = extract_item_info(text)
            self.assertEqual(category, info["category"], msg=text)
            self.assertEqual(subcategory, info["subcategory"], msg=text)

    def test_resolve_category_backward_compat(self):
        self.assertEqual(("电子产品", "手机"), resolve_category_text("数码产品", "手机"))

    def test_data_cable_in_user_text_overrides_generic_charger_label(self):
        draft = build_draft({
            "text": "在粤海校区致理楼捡到一根黑色编织数据线",
            "subcategory": "充电器",
            "event_time": "2026-11-28",
        })
        self.assertEqual("数据线", draft["subcategory"])

    def test_relative_and_dot_dates_are_normalized(self):
        current = datetime(2026, 11, 29, 10, 0, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(
            "2026-11-28T20:00:00+08:00",
            _extract_datetime("昨天晚上", current),
        )
        self.assertEqual(
            "2026-11-28T12:00:00+08:00",
            _extract_datetime("2026.11.28", current),
        )
        self.assertEqual(("箱包", "背包"), resolve_category_text("服饰箱包", "背包"))
        self.assertEqual(("生活用品", "雨伞"), resolve_category_text("服饰箱包", "雨伞"))
        self.assertEqual(("电子产品", "手机"), resolve_category_text("", "", "一部iphone手机"))

    def test_brand_synonym_extraction(self):
        info = extract_item_info("丢了一部苹果手机，黑色")
        self.assertEqual("苹果", info["brand"])


class CrossCampusMatchTests(unittest.TestCase):
    """不同校区匹配：同名/同义建筑跨校区不得判定为同一地点。"""

    def test_cross_campus_location_zero(self):
        lost = make_record("L900001", "lost", "粤海校区", "汇典楼")
        found = make_record("F900001", "found", "丽湖校区", "启明楼")
        result = calculate_match(lost, found)
        self.assertAlmostEqual(0.0, result["breakdown"]["location"]["similarity"])
        self.assertIn("跨校区", " ".join(result["match_reasons"]))
        # 两边都用「图书馆」简称：校区不同仍应为 0
        generic_lost = make_record("L900002", "lost", "粤海校区", "图书馆")
        generic_found = make_record("F900002", "found", "丽湖校区", "图书馆")
        generic = calculate_match(generic_lost, generic_found)
        self.assertAlmostEqual(0.0, generic["breakdown"]["location"]["similarity"])
        self.assertIn("跨校区", " ".join(generic["match_reasons"]))

    def test_same_campus_same_building_high(self):
        lost = make_record("L900001", "lost", "粤海校区", "图书馆")
        found = make_record("F900001", "found", "粤海校区", "北馆")
        result = calculate_match(lost, found)
        self.assertAlmostEqual(1.0, result["breakdown"]["location"]["building_similarity"], places=3)


class KnowledgeIntegrationTests(unittest.TestCase):
    """登记、匹配与查询功能实际读取知识库。"""

    def setUp(self):
        save_json(data_path("lost_items.json", "test"), [])
        save_json(data_path("found_items.json", "test"), [])

    def test_registration_normalizes_abbreviations(self):
        result = register_lost({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月25日14:30在后海校区图书馆丢了一部黑色iPhone手机，带透明保护壳。",
            "contact_alias": "模拟失主甲",
        })
        self.assertEqual("registered", result["status"])
        item = result["item"]
        self.assertEqual("粤海校区", item["location"]["campus"])
        self.assertEqual("汇典楼", item["location"]["place"])
        self.assertEqual("图书馆区", item["location"]["zone"])
        self.assertEqual("电子产品", item["category"])
        self.assertEqual("手机", item["subcategory"])

    def test_search_with_category_alias_and_place_alias(self):
        save_json(data_path("lost_items.json", "test"), [
            make_record("L000001", "lost", "粤海校区", "汇典楼", description="模拟黑色iPhone手机。"),
        ])
        # 旧类目名「数码产品」查询应命中新类目「电子产品」记录
        legacy = search_items({"data_mode": "test", "item_type": "lost", "category": "数码产品"})
        self.assertEqual(["L000001"], [entry["item"]["id"] for entry in legacy["results"]])
        # 地点别名「北馆」查询应命中「汇典楼」记录
        by_alias = search_items({"data_mode": "test", "item_type": "lost", "location": "北馆"})
        self.assertEqual(["L000001"], [entry["item"]["id"] for entry in by_alias["results"]])
        by_full = search_items({"data_mode": "test", "item_type": "lost", "location": "汇典楼"})
        self.assertEqual(["L000001"], [entry["item"]["id"] for entry in by_full["results"]])

    def test_match_items_uses_zone_from_knowledge(self):
        save_json(data_path("lost_items.json", "test"), [
            make_record("L000001", "lost", "丽湖校区", "伐木餐厅", zone="二期生活区", subcategory="水杯", category="生活用品", description="模拟保温杯。"),
        ])
        save_json(data_path("found_items.json", "test"), [
            make_record("F000001", "found", "丽湖校区", "伐木食堂", zone="二期生活区", subcategory="保温杯", category="生活用品", description="模拟保温杯。"),
        ])
        from scripts.match_items import match_items
        result = match_items({"data_mode": "test", "item_type": "lost", "item_id": "L000001", "min_score": 0})
        top = result["candidates"][0]
        self.assertEqual("F000001", top["item"]["id"])
        self.assertAlmostEqual(1.0, top["breakdown"]["location"]["building_similarity"], places=3)
        self.assertAlmostEqual(1.0, top["breakdown"]["location"]["zone_similarity"], places=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
