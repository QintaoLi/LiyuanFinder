"""智能追问与二次匹配测试。

所有写操作只使用 tests/data/；正式 data/ 仅做只读快照对比。
追问会话写入 tests/.cache/ 下的临时目录，测试结束后清理。
"""
from __future__ import annotations

import json
import os
import shutil
import unittest
from pathlib import Path

from scripts.common import BASE_DIR, BusinessError, data_path, load_json, save_json
from scripts.smart_questioning import smart_questioning

SESSION_ROOT = BASE_DIR / "tests" / ".cache" / "smart_questioning"
NOW = "2026-11-27T10:00:00+08:00"
LABEL = "模拟数据-非真实师生信息-禁止用于真实认领"


def _lost(item_id="L900001", **overrides):
    record = {
        "id": item_id,
        "type": "lost",
        "status": "open",
        "category": "电子产品",
        "subcategory": "手机",
        "color": "",
        "brand": "",
        "location": {"campus": "粤海校区", "zone": "图书馆区", "place": "图书馆", "floor": ""},
        "event_time": "2026-11-25T14:30:00+08:00",
        "description": "在图书馆丢失一部手机，记不清具体颜色。",
        "image_path": "",
        "data_label": LABEL,
        "created_at": NOW,
        "updated_at": NOW,
    }
    record.update(overrides)
    return record


def _found(item_id, color, brand, place, event_time, description, **overrides):
    record = {
        "id": item_id,
        "type": "found",
        "status": "open",
        "category": "电子产品",
        "subcategory": "手机",
        "color": color,
        "brand": brand,
        "location": {"campus": "粤海校区", "zone": "图书馆区", "place": place, "floor": ""},
        "event_time": event_time,
        "description": description,
        "image_path": "",
        "data_label": LABEL,
        "created_at": NOW,
        "updated_at": NOW,
    }
    record.update(overrides)
    return record


class SmartQuestioningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["LIYUAN_SMART_QUESTIONING_DIR"] = str(SESSION_ROOT)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("LIYUAN_SMART_QUESTIONING_DIR", None)
        shutil.rmtree(SESSION_ROOT, ignore_errors=True)

    def setUp(self):
        for filename in ("lost_items.json", "found_items.json", "claims.json", "notifications.json"):
            save_json(data_path(filename, "test"), [])
        save_json(data_path("private/verification.json", "test"), {})
        shutil.rmtree(SESSION_ROOT, ignore_errors=True)
        self.formal_before = {
            name: load_json(data_path(name, "formal"), [])
            for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json")
        }

    def seed_similar(self):
        save_json(data_path("lost_items.json", "test"), [_lost()])
        save_json(data_path("found_items.json", "test"), [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
            _found("F900002", "深蓝色", "iPhone", "图书馆", "2026-11-25T15:20:00+08:00",
                   "深蓝色iPhone手机，带透明保护壳。"),
            _found("F900003", "黑色", "iPhone", "图书馆", "2026-11-25T15:40:00+08:00",
                   "黑色iPhone手机，无保护壳，背面有贴纸。"),
            _found("F900004", "白色", "小米", "食堂", "2026-11-25T12:00:00+08:00",
                   "白色小米手机。"),
        ])

    def start(self, **overrides):
        payload = {"data_mode": "test", "item_type": "lost", "item_id": "L900001"}
        payload.update(overrides)
        return smart_questioning(payload)

    def answer(self, session_id, value):
        return smart_questioning({
            "action": "answer",
            "data_mode": "test",
            "session_id": session_id,
            "answer": value,
        })

    def assert_formal_untouched(self):
        for name, snapshot in self.formal_before.items():
            self.assertEqual(snapshot, load_json(data_path(name, "formal"), []))

    def test_01_trigger_and_first_question(self):
        self.seed_similar()
        result = self.start()
        self.assertEqual("question_ready", result["status"])
        self.assertTrue(result["trigger"]["should_question"])
        self.assertLess(result["trigger"]["gap"], 5.0)
        self.assertEqual(3, len(result["initial_match"]["candidates"]))
        question = result["question"]
        self.assertEqual("color", question["dimension"])
        self.assertGreater(question["information_gain_bits"], 0)
        self.assertEqual(
            {"黑色", "深蓝色"},
            {option["value"] for option in question["options"]},
        )
        self.assertIn("F900001", question["candidate_ids"])

    def test_02_answer_updates_session_only_and_recomputes(self):
        self.seed_similar()
        result = self.start()
        session_id = result["session_id"]
        before_scores = {
            entry["candidate_id"]: entry["score"] for entry in result["initial_match"]["candidates"]
        }
        answered = self.answer(session_id, "黑色")
        self.assertEqual("question_ready", answered["status"])
        comparison = answered["round"]["comparison"]
        after_scores = {entry["candidate_id"]: entry["score"] for entry in comparison["after"]}
        self.assertGreater(after_scores["F900001"], before_scores["F900001"])
        self.assertGreater(after_scores["F900003"], before_scores["F900003"])
        self.assertAlmostEqual(before_scores["F900002"], after_scores["F900002"], places=2)
        self.assertEqual("黑色", answered["round"]["source_change"]["after"])
        # 数据库尚未写入
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual("", records[0]["color"])
        self.assert_formal_untouched()

    def test_03_does_not_repeat_answered_dimension(self):
        self.seed_similar()
        result = self.start()
        session_id = result["session_id"]
        answered = self.answer(session_id, "黑色")
        self.assertNotEqual("color", answered["next_question"]["dimension"])
        status = smart_questioning({
            "action": "status", "data_mode": "test", "session_id": session_id,
        })
        self.assertIn("color", status["asked_dimensions"])
        self.assertEqual(1, status["rounds_used"])

    def test_04_apply_requires_confirmation(self):
        self.seed_similar()
        result = self.start()
        self.answer(result["session_id"], "黑色")
        with self.assertRaises(BusinessError) as context:
            smart_questioning({
                "action": "apply", "data_mode": "test", "session_id": result["session_id"],
            })
        self.assertEqual("confirmation_required", context.exception.code)
        self.assertEqual("", load_json(data_path("lost_items.json", "test"), [])[0]["color"])

        applied = smart_questioning({
            "action": "apply",
            "data_mode": "test",
            "session_id": result["session_id"],
            "confirm": True,
        })
        self.assertEqual("applied", applied["status"])
        self.assertIn({"field": "color", "value": "黑色"}, applied["applied_fields"])
        record = load_json(data_path("lost_items.json", "test"), [])[0]
        self.assertEqual("黑色", record["color"])
        self.assertEqual("smart_questioning", record["supplements"][0]["source"])
        self.assertEqual("黑色", record["supplements"][0]["answer"])
        self.assert_formal_untouched()

        with self.assertRaises(BusinessError) as context:
            smart_questioning({
                "action": "apply",
                "data_mode": "test",
                "session_id": result["session_id"],
                "confirm": True,
            })
        self.assertEqual("already_applied", context.exception.code)

    def test_05_uncertain_answer_ends_without_write(self):
        self.seed_similar()
        result = self.start()
        answered = self.answer(result["session_id"], "不确定")
        self.assertEqual("ended", answered["status"])
        self.assertEqual("user_uncertain", answered["ended_reason"])
        self.assertIsNone(answered["round"]["source_change"])
        record = load_json(data_path("lost_items.json", "test"), [])[0]
        self.assertEqual("", record["color"])
        self.assert_formal_untouched()

    def test_06_at_most_three_rounds(self):
        self.seed_similar()
        result = self.start()
        session_id = result["session_id"]
        rounds = 0
        question = result.get("next_question") or result.get("question")
        while question and rounds < 5:
            result = self.answer(session_id, question["options"][0]["value"])
            rounds += 1
            question = result.get("next_question")
        self.assertLessEqual(rounds, 3)
        self.assertEqual("ended", result["status"])
        status = smart_questioning({
            "action": "status", "data_mode": "test", "session_id": session_id,
        })
        self.assertLessEqual(status["rounds_used"], 3)
        self.assertIn(status["ended_reason"], {
            "max_rounds_reached", "sufficiently_distinguished", "no_discriminating_feature",
        })

    def test_07_clear_winner_does_not_trigger(self):
        save_json(data_path("lost_items.json", "test"), [
            _lost(color="黑色", brand="iPhone", description="黑色iPhone手机，带透明保护壳。")
        ])
        save_json(data_path("found_items.json", "test"), [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
            _found("F900002", "白色", "小米", "食堂", "2026-11-25T12:00:00+08:00",
                   "白色小米手机。"),
        ])
        result = self.start()
        self.assertEqual("no_question_needed", result["status"])
        self.assertFalse(result["trigger"]["should_question"])
        self.assertNotIn("question", result)

    def test_08_single_candidate_with_insufficient_information(self):
        save_json(data_path("lost_items.json", "test"), [
            _lost(location={"campus": "", "zone": "", "place": "", "floor": ""},
                  description="只记得是一部手机。")
        ])
        save_json(data_path("found_items.json", "test"), [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
        ])
        result = self.start(min_score=0)
        self.assertEqual("question_ready", result["status"])
        self.assertTrue(any(
            reason["code"] == "insufficient_information"
            for reason in result["trigger"]["reasons"]
        ))
        self.assertEqual("complete_missing_info", result["question"]["purpose"])

    def test_09_privacy_no_hidden_fields(self):
        self.seed_similar()
        save_json(data_path("private/verification.json", "test"), {
            "F900001": {
                "features": [{"question": "隐藏验证问题测试", "answer": "隐藏答案测试"}],
                "contact_alias": "模拟拾主甲",
            }
        })
        result = self.start()
        session_id = result["session_id"]
        answered = self.answer(session_id, "黑色")
        payload = json.dumps([result, answered], ensure_ascii=False)
        self.assertNotIn("verification_features", payload)
        self.assertNotIn("隐藏答案测试", payload)
        self.assertNotIn("contact_alias", payload)
        self.assertNotIn('"answer": "隐藏答案测试"', payload)
        session_files = list((SESSION_ROOT / "test").glob("*.json"))
        self.assertTrue(session_files)
        session_text = session_files[0].read_text(encoding="utf-8")
        self.assertNotIn("隐藏答案测试", session_text)
        self.assertNotIn("contact_alias", session_text)

    def test_10_invalid_session_and_mode(self):
        with self.assertRaises(BusinessError) as context:
            smart_questioning({"action": "answer", "data_mode": "test", "session_id": "../x", "answer": "黑色"})
        self.assertEqual("invalid_session_id", context.exception.code)
        with self.assertRaises(BusinessError) as context:
            smart_questioning({
                "action": "answer", "data_mode": "test",
                "session_id": "0123456789abcdef", "answer": "黑色",
            })
        self.assertEqual("session_not_found", context.exception.code)

    def test_11_abort_keeps_database_unchanged(self):
        self.seed_similar()
        result = self.start()
        self.answer(result["session_id"], "黑色")
        aborted = smart_questioning({
            "action": "abort", "data_mode": "test", "session_id": result["session_id"],
        })
        self.assertEqual("aborted", aborted["status"])
        self.assertEqual("", load_json(data_path("lost_items.json", "test"), [])[0]["color"])
        self.assert_formal_untouched()


if __name__ == "__main__":
    unittest.main()
