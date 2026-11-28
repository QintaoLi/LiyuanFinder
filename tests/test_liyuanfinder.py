"""端到端与安全性测试；所有写操作只使用 tests/data/。"""
from __future__ import annotations

import base64
import json
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.analyze_items import analyze_items
from scripts.auto_match import auto_match
from scripts.common import (
    BASE_DIR, BusinessError, TEST_DATA_DIR, data_path, load_json, save_json,
)
from scripts.match_items import calculate_match, match_items
from scripts.register_found import register_found
from scripts.register_lost import register_lost
from scripts.search_items import search_items
from scripts.verify_claim import verify_claim


class LiyuanFinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture_path = BASE_DIR / "tests" / "fixtures" / "mock_records.json"
        cls.fixtures = json.loads(fixture_path.read_text(encoding="utf-8"))
        if "模拟数据" not in cls.fixtures["data_label"]:
            raise AssertionError("测试样本必须明确标注为模拟数据")

    def setUp(self):
        for filename in ("lost_items.json", "found_items.json", "claims.json", "notifications.json"):
            save_json(data_path(filename, "test"), [])
        save_json(data_path("private/verification.json", "test"), {})

    def register_pair(self):
        lost = register_lost(self.fixtures["lost"][0])
        found = register_found(self.fixtures["found"][0])
        self.assertEqual("L000001", lost["item"]["id"])
        self.assertEqual("F000001", found["item"]["id"])
        return lost, found

    def test_01_incomplete_natural_language_returns_followup(self):
        result = register_lost({"data_mode": "test", "confirm": True, "text": "在图书馆丢了手机"})
        self.assertEqual("needs_more_info", result["status"])
        self.assertIn("campus", result["missing_fields"])
        self.assertIn("event_time", result["missing_fields"])
        self.assertEqual([], load_json(data_path("lost_items.json", "test"), []))

    def test_02_registration_ids_and_private_storage(self):
        lost, found = self.register_pair()
        self.assertEqual("模拟数据-非真实师生信息", lost["item"]["data_label"])
        private = load_json(data_path("private/verification.json", "test"), {})
        self.assertEqual("LY", private["L000001"]["features"][0]["answer"])
        self.assertNotIn("verification_features", found["item"])
        self.assertNotIn("contact_alias", found["item"])

    def test_03_write_requires_explicit_confirmation(self):
        payload = dict(self.fixtures["lost"][0])
        payload.pop("confirm")
        with self.assertRaises(BusinessError) as context:
            register_lost(payload)
        self.assertEqual("confirmation_required", context.exception.code)
        self.assertEqual([], load_json(data_path("lost_items.json", "test"), []))

    def test_04_weighted_match_and_time_order(self):
        lost, found = self.register_pair()
        result = match_items({"data_mode": "test", "item_type": "lost", "item_id": "L000001", "min_score": 0})
        self.assertGreaterEqual(result["candidates"][0]["score"], 80)
        self.assertEqual("F000001", result["candidates"][0]["item"]["id"])
        reversed_time = calculate_match(
            {**lost["item"], "event_time": "2026-11-25T18:00:00+08:00"},
            {**found["item"], "event_time": "2026-11-25T14:00:00+08:00"},
        )
        self.assertLessEqual(reversed_time["breakdown"]["time"]["similarity"], 0.1)
        self.assertEqual("not_determined", result["ownership_determination"])

    def test_05_natural_fuzzy_and_combined_search(self):
        self.register_pair()
        natural = search_items({"data_mode": "test", "query": "找粤海校区图书馆的黑色手机"})
        self.assertEqual(2, natural["result_count"])
        self.assertEqual({"L000001", "F000001"}, {entry["item"]["id"] for entry in natural["results"]})
        fuzzy = search_items({"data_mode": "test", "query": "透明保护壳", "infer_filters": False})
        self.assertGreaterEqual(fuzzy["result_count"], 1)
        combined = search_items({
            "data_mode": "test", "item_type": "found", "category": "数码产品",
            "campus": "粤海校区", "date_from": "2026-11-25T00:00:00+08:00",
            "date_to": "2026-11-25T23:59:59+08:00",
        })
        self.assertEqual(["F000001"], [entry["item"]["id"] for entry in combined["results"]])

    def test_06_public_results_do_not_leak_private_fields(self):
        self.register_pair()
        result = search_items({"data_mode": "test", "query": "手机"})
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("contact_alias", serialized)
        self.assertNotIn("保护壳内侧", serialized)
        self.assertNotIn('"answer"', serialized)

    def test_07_claim_is_always_pending_and_answers_not_stored(self):
        self.register_pair()
        questions = verify_claim({"data_mode": "test", "found_item_id": "F000001", "lost_item_id": "L000001"})
        self.assertEqual("verification_required", questions["status"])
        result = verify_claim({
            "data_mode": "test", "found_item_id": "F000001", "lost_item_id": "L000001",
            "answers": ["LY"], "claimant_alias": "模拟认领人甲", "confirm": True,
        })
        self.assertEqual("pending_human_review", result["status"])
        self.assertEqual("not_determined", result["claim"]["ownership_determination"])
        self.assertEqual(100, result["claim"]["verification_score"])
        claims_raw = (TEST_DATA_DIR / "claims.json").read_text(encoding="utf-8")
        self.assertNotIn('"answer"', claims_raw)
        self.assertNotIn("LY", claims_raw)

    def test_08_auto_match_notification_is_idempotent(self):
        self.register_pair()
        payload = {"data_mode": "test", "item_type": "lost", "item_id": "L000001", "confirm": True, "min_score": 40}
        first = auto_match(payload)
        second = auto_match(payload)
        self.assertEqual(1, first["notification_count"])
        self.assertEqual(0, second["notification_count"])
        self.assertEqual(1, second["duplicate_count"])
        notifications = load_json(data_path("notifications.json", "test"), [])
        self.assertEqual("pending_human_review", notifications[0]["status"])

    def test_09_analysis_generates_chart_and_json(self):
        for payload in self.fixtures["lost"]:
            register_lost(payload)
        for payload in self.fixtures["found"]:
            register_found(payload)
        result = analyze_items({"data_mode": "test", "output_name": "mock_unit_test.png"})
        self.assertEqual(6, result["totals"]["all"])
        self.assertTrue((BASE_DIR / result["chart_path"]).is_file())
        self.assertGreater((BASE_DIR / result["chart_path"]).stat().st_size, 1000)
        self.assertTrue((BASE_DIR / result["report_path"]).is_file())

    def test_10_corrupted_json_is_not_silently_overwritten(self):
        # 迁移到 SQLite 后，业务数据不再从 JSON 文件读取；JSON 文件损坏不影响 SQLite 数据源。
        path = data_path("lost_items.json", "test")
        path.write_text("{broken", encoding="utf-8")
        self.assertEqual([], load_json(path, []))  # 读取走 SQLite，不受损坏 JSON 影响
        # SQLite 数据库文件损坏时，读取应抛出明确错误而非静默返回空列表。
        # 用独立临时库验证，不破坏测试库。
        import tempfile
        import scripts.db as db

        tmp_dir = Path(tempfile.mkdtemp())
        bad_db = tmp_dir / "bad.db"
        bad_db.write_bytes(b"this is not a sqlite database")
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                db.load("lost_items.json", [], bad_db)
        finally:
            db.close()

    def test_11_path_traversal_and_sensitive_description_rejected(self):
        image_payload = dict(self.fixtures["found"][0], image_path="../outside.png")
        with self.assertRaises(BusinessError) as context:
            register_found(image_payload)
        self.assertEqual("path_outside_project", context.exception.code)
        sensitive = dict(self.fixtures["lost"][0], description="黑色手机，联系电话13800138000")
        with self.assertRaises(BusinessError) as context:
            register_lost(sensitive)
        self.assertEqual("sensitive_data_rejected", context.exception.code)

    def test_12_concurrent_registration_has_unique_ids_and_valid_json(self):
        payloads = []
        for index in range(6):
            payload = dict(self.fixtures["lost"][0])
            payload["description"] = f"模拟黑色手机，透明保护壳，测试序号{index}"
            # 本用例刻意并发登记 6 条高度相似的模拟记录来验证编号唯一性，
            # 因此显式确认“不是重复发布”，避免被重复登记检测拦截。
            payload["duplicate_acknowledged"] = True
            payloads.append(payload)
        with ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(register_lost, payloads))
        ids = sorted(result["item"]["id"] for result in results)
        self.assertEqual([f"L{index:06d}" for index in range(1, 7)], ids)
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual(6, len(records))

    def test_13_json_command_line_interface(self):
        self.register_pair()
        command = [
            sys.executable, str(BASE_DIR / "scripts" / "search_items.py"),
            "--input", json.dumps({"data_mode": "test", "query": "手机"}, ensure_ascii=False),
        ]
        completed = subprocess.run(command, cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, completed.returncode, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertTrue(result["success"])
        self.assertGreaterEqual(result["result_count"], 1)

    def test_14_mock_image_registration_and_formal_data_isolation(self):
        formal_before = {
            name: load_json(data_path(name, "formal"), [])
            for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json")
        }
        image_path = BASE_DIR / "images" / "mock_item.png"
        # 1x1 PNG，仅用于路径和格式测试，不是真实物品或证件照片。
        image_path.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        ))
        result = register_found(dict(self.fixtures["found"][0], image_path="images/mock_item.png"))
        self.assertEqual("images/mock_item.png", result["item"]["image_path"])
        for name, before in formal_before.items():
            self.assertEqual(before, load_json(data_path(name, "formal"), []),
                             msg=f"正式数据 {name} 不应被测试修改")

    def test_15_match_levels_missing_fields_and_time_conflict(self):
        base = {
            "status": "open", "category": "数码产品", "subcategory": "手机",
            "color": "黑色", "brand": "iPhone",
            "location": {"campus": "粤海校区", "place": "图书馆"},
            "event_time": "2026-11-25T14:30:00+08:00",
            "description": "模拟黑色iPhone手机，带透明保护壳。",
            "created_at": "2026-11-26T10:00:00+08:00",
            "updated_at": "2026-11-26T10:00:00+08:00",
        }
        lost = {"id": "L000001", "type": "lost", **base, "contact_alias": "模拟失主"}
        candidates = [
            {"id": "F000001", "type": "found", **{**base, "event_time": "2026-11-25T15:10:00+08:00"},
             "verification_features": [{"question": "隐藏问题测试", "answer": "隐藏答案测试"}]},
            {
                "id": "F000002", "type": "found", "status": "open",
                "category": "生活用品", "subcategory": "水杯", "color": "红色",
                "brand": "", "location": {"campus": "丽湖校区", "place": "食堂"},
                "event_time": "2026-11-25T20:00:00+08:00",
                "description": "模拟红色水杯，白色杯盖。",
                "created_at": "2026-11-26T10:00:00+08:00",
                "updated_at": "2026-11-26T10:00:00+08:00",
            },
            {"id": "F000003", "type": "found", **{**base, "event_time": "2026-11-24T23:00:00+08:00"}},
            {"id": "F000004", "type": "found", **{**base, "status": "returned"}},
        ]
        save_json(data_path("lost_items.json", "test"), [lost])
        save_json(data_path("found_items.json", "test"), candidates)

        result = match_items({
            "data_mode": "test", "item_type": "lost", "item_id": "L000001",
            "min_score": 0, "top_n": 3,
        })
        self.assertEqual("F000001", result["candidates"][0]["item"]["id"])
        self.assertEqual("high", result["candidates"][0]["match_level"])
        self.assertEqual(1, result["excluded_by_status"])
        self.assertEqual(1, result["excluded_by_time_conflict"])
        self.assertNotIn("F000003", {entry["item"]["id"] for entry in result["candidates"]})
        wrong = next(entry for entry in result["candidates"] if entry["item"]["id"] == "F000002")
        self.assertLess(wrong["score"], 40)
        self.assertEqual("not_recommended", wrong["match_level"])

        sparse = match_items({
            "data_mode": "test", "item_type": "lost",
            "item": {"type": "lost", "category": "数码产品", "event_time": "2026-11-25T14:30:00+08:00"},
            "min_score": 0, "top_n": 3,
        })
        sparse_top = sparse["candidates"][0]
        self.assertEqual(45.0, sparse_top["effective_weight_percent"])
        self.assertFalse(sparse_top["information_sufficient"])
        self.assertEqual("insufficient_information", sparse_top["match_level"])

        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("contact_alias", serialized)
        self.assertNotIn("verification_features", serialized)
        self.assertNotIn("隐藏答案测试", serialized)
        self.assertNotIn('"answer"', serialized)

    def test_16_search_id_name_status_and_natural_query(self):
        def record(item_id, item_type, item_name, color, campus, place, event_time, status="open"):
            return {
                "id": item_id, "type": item_type, "status": status,
                "category": "数码产品" if item_name == "耳机" else "生活用品",
                "subcategory": item_name, "color": color, "brand": "",
                "location": {"campus": campus, "place": place},
                "event_time": event_time,
                "description": f"模拟{color}{item_name}，仅用于测试查询。",
                "contact_alias": "不得公开的测试联系人",
                "verification_features": [{"question": "隐藏问题", "answer": "隐藏答案查询测试"}],
                "created_at": "2026-11-26T10:00:00+08:00",
                "updated_at": "2026-11-26T10:00:00+08:00",
            }
        save_json(data_path("lost_items.json", "test"), [
            record("L000001", "lost", "手机", "黑色", "粤海校区", "图书馆", "2026-11-25T14:30:00+08:00"),
        ])
        save_json(data_path("found_items.json", "test"), [
            record("F000001", "found", "耳机", "白色", "粤海校区", "图书馆", "2026-11-25T15:00:00+08:00"),
            record("F000002", "found", "雨伞", "黑色", "丽湖校区", "食堂", "2026-11-24T18:00:00+08:00"),
            record("F000003", "found", "耳机", "白色", "粤海校区", "图书馆", "2026-11-10T09:00:00+08:00"),
            record("F000004", "found", "耳机", "白色", "粤海校区", "图书馆", "2026-11-24T16:00:00+08:00", "returned"),
        ])

        by_id = search_items({
            "data_mode": "test", "item_type": "all", "item_id": "F001", "status": "all",
        })
        self.assertEqual(["F000001"], [entry["item"]["id"] for entry in by_id["results"]])

        natural = search_items({
            "data_mode": "test", "item_type": "found",
            "query": "帮我查询最近三天粤海校区捡到的白色耳机。",
            "status": "open", "date_from": "2026-11-24T00:00:00+08:00",
            "date_to": "2026-11-26T23:59:59+08:00", "limit": 20,
        })
        self.assertEqual(["F000001"], [entry["item"]["id"] for entry in natural["results"]])
        self.assertEqual("structured", natural["query_mode"])

        returned = search_items({
            "data_mode": "test", "item_type": "found", "item_name": "耳机", "status": "returned",
        })
        self.assertEqual(["F000004"], [entry["item"]["id"] for entry in returned["results"]])

        all_earphones = search_items({
            "data_mode": "test", "item_type": "found", "item_name": "耳机", "status": "all",
        })
        self.assertEqual({"F000001", "F000003", "F000004"},
                         {entry["item"]["id"] for entry in all_earphones["results"]})

        empty = search_items({
            "data_mode": "test", "item_type": "found", "item_name": "小提琴", "status": "all",
        })
        self.assertEqual(0, empty["result_count"])

        serialized = json.dumps(natural, ensure_ascii=False)
        self.assertNotIn("contact_alias", serialized)
        self.assertNotIn("verification_features", serialized)
        self.assertNotIn("隐藏答案查询测试", serialized)
        self.assertNotIn('"answer"', serialized)

    def test_17_claim_guards_and_attempt_limit(self):
        self.register_pair()
        questions = verify_claim({"data_mode": "test", "found_item_id": "F000001"})
        self.assertEqual("verification_required", questions["status"])
        self.assertEqual(5, questions["remaining_attempts"])
        self.assertNotIn("LY", json.dumps(questions, ensure_ascii=False))

        wrong = verify_claim({
            "data_mode": "test", "found_item_id": "F000001",
            "answers": ["AB"], "claimant_alias": "模拟认领人甲", "confirm": True,
        })
        self.assertEqual("pending_human_review", wrong["status"])
        self.assertEqual(0.0, wrong["claim"]["verification_score"])
        self.assertEqual(4, wrong["remaining_attempts"])

        right = verify_claim({
            "data_mode": "test", "found_item_id": "F000001",
            "answers": ["LY"], "claimant_alias": "模拟认领人乙", "confirm": True,
        })
        self.assertEqual(100.0, right["claim"]["verification_score"])
        self.assertEqual("not_determined", right["claim"]["ownership_determination"])

        for index in range(3):
            verify_claim({
                "data_mode": "test", "found_item_id": "F000001",
                "answers": ["XX"], "claimant_alias": f"模拟认领人{index}", "confirm": True,
            })
        with self.assertRaises(BusinessError) as limit_ctx:
            verify_claim({
                "data_mode": "test", "found_item_id": "F000001",
                "answers": ["LY"], "claimant_alias": "模拟认领人己", "confirm": True,
            })
        self.assertEqual("verification_attempt_limit_reached", limit_ctx.exception.code)

        claims_raw = (TEST_DATA_DIR / "claims.json").read_text(encoding="utf-8")
        self.assertNotIn('"answer"', claims_raw)
        self.assertNotIn("LY", claims_raw)

        register_found(self.fixtures["found"][1])
        records = load_json(data_path("found_items.json", "test"), [])
        for record in records:
            if record["id"] == "F000002":
                record["status"] = "returned"
        save_json(data_path("found_items.json", "test"), records)
        with self.assertRaises(BusinessError) as returned_ctx:
            verify_claim({"data_mode": "test", "found_item_id": "F000002"})
        self.assertEqual("item_not_claimable", returned_ctx.exception.code)


    def test_18_analysis_report_charts_and_limitations(self):
        self.register_pair()
        register_found(self.fixtures["found"][1])
        found = load_json(data_path("found_items.json", "test"), [])
        for record in found:
            if record["id"] == "F000002":
                record["status"] = "returned"
                record["returned_at"] = "2026-11-25T05:00:00+08:00"
                record["updated_at"] = record["returned_at"]
        save_json(data_path("found_items.json", "test"), found)
        auto_match({
            "data_mode": "test", "item_type": "lost", "item_id": "L000001",
            "confirm": True, "min_score": 45,
        })

        result = analyze_items({"data_mode": "test", "output_name": "mock_test_analysis.png"})
        self.assertEqual(1, result["totals"]["lost"])
        self.assertEqual(2, result["totals"]["found"])
        self.assertEqual({"电子产品": 1}, result["lost_category_counts"])
        self.assertEqual(50.0, result["return_stats"]["return_rate_percent"])
        self.assertEqual(10.0, result["return_stats"]["average_recovery_hours"])
        self.assertEqual(1, result["match_stats"]["high_score_count"])
        self.assertEqual(5, len(result["chart_paths"]))
        for chart_path in result["chart_paths"].values():
            self.assertTrue((BASE_DIR / chart_path).is_file())
            self.assertGreater((BASE_DIR / chart_path).stat().st_size, 1000)

        markdown_path = BASE_DIR / result["markdown_path"]
        self.assertTrue(markdown_path.is_file())
        markdown = markdown_path.read_text(encoding="utf-8")
        self.assertIn("模拟数据声明", markdown)
        self.assertIn("不代表深圳大学真实失物情况", markdown)
        self.assertIn("平均找回时间", markdown)
        self.assertIn("数据局限", markdown)
        self.assertNotIn("模拟拾主甲", markdown)
        self.assertNotIn('"answer"', markdown)


if __name__ == "__main__":
    unittest.main(verbosity=2)
