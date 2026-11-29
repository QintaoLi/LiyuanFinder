"""重复登记检测与防冒领升级的回归测试；所有写操作只使用 tests/data/。"""
from __future__ import annotations

import json
import unittest

from scripts.claim_review import handler as review_handler
from scripts.common import BusinessError, TEST_DATA_DIR, data_path, load_json, save_json
from scripts.duplicate_check import handler as duplicate_handler
from scripts.register_found import register_found
from scripts.register_lost import register_lost
from scripts.security_policy import audit_events
from scripts.verify_claim import verify_claim
from scripts.verification_vault import evaluate, questions_for

LOST_TIME = "2026-11-25T14:30:00+08:00"
FOUND_TIME = "2026-11-25T15:10:00+08:00"
FEATURE = [{"question": "保护壳内侧刻着哪两个模拟字母？", "answer": "LY"}]


def _lost(**extra):
    return {
        "data_mode": "test", "confirm": True,
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "campus": "粤海校区", "location": "图书馆", "event_time": LOST_TIME,
        "description": "2026年11月25日14:30在粤海校区图书馆丢失一部黑色iPhone手机，带透明保护壳。",
        **extra,
    }


def _found(**extra):
    return {
        "data_mode": "test", "confirm": True,
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "campus": "粤海校区", "location": "图书馆", "event_time": FOUND_TIME,
        "description": "2026年11月25日15:10在粤海校区图书馆拾到一部黑色iPhone手机，带透明保护壳。当前保管位置：图书馆服务台。",
        "verification_features": FEATURE, **extra,
    }


FILES = (
    "lost_items.json", "found_items.json", "claims.json", "notifications.json",
    "private/verification.json", "private/security_audit.json", "private/staff_tokens.json",
)


class SecurityTestBase(unittest.TestCase):
    def setUp(self):
        for filename in FILES:
            save_json(data_path(filename, "test"), {} if "private/" in filename else [])

    def staff_token(self, name="值班员甲") -> str:
        result = review_handler({
            "action": "provision", "data_mode": "test", "name": name, "confirm": True,
        })
        return result["staff_token"]

    def snapshot(self) -> dict:
        return {name: (TEST_DATA_DIR / name).read_text(encoding="utf-8") for name in FILES}


class DuplicateDetectionTests(SecurityTestBase):
    def test_01_high_similarity_blocks_write_until_user_confirms(self):
        first = register_lost(_lost())
        self.assertEqual("registered", first["status"])
        self.assertEqual([], first["duplicate_check"]["candidate_ids"])

        second = register_lost(_lost())
        self.assertEqual("duplicate_suspected", second["status"])
        self.assertFalse(second["registered"])
        self.assertEqual("high", second["duplicate_check"]["level"])
        self.assertGreaterEqual(second["duplicate_check"]["top_score"], 90)
        self.assertEqual([first["item"]["id"]], [entry["item_id"] for entry in second["duplicate_check"]["candidates"]])
        # 未写库：仍只有一条记录
        self.assertEqual(1, len(load_json(data_path("lost_items.json", "test"), [])))

    def test_02_acknowledged_duplicate_is_registered_separately_without_merging(self):
        first = register_lost(_lost())
        second = register_lost(_lost(duplicate_acknowledged=True))
        self.assertEqual("registered", second["status"])
        self.assertTrue(second["duplicate_check"]["acknowledged"])
        self.assertFalse(second["duplicate_check"]["auto_merged"])
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual(2, len(records))
        self.assertEqual({first["item"]["id"], second["item"]["id"]}, {record["id"] for record in records})
        self.assertTrue(all(record["status"] == "open" for record in records))

    def test_03_check_action_is_read_only(self):
        register_lost(_lost())
        before = self.snapshot()
        result = duplicate_handler({
            "action": "check", "data_mode": "test", "item_type": "lost",
            "category": "电子产品", "subcategory": "手机", "color": "黑色",
            "campus": "粤海校区", "place": "图书馆", "event_time": LOST_TIME,
            "description": "黑色iPhone手机",
        })
        self.assertTrue(result["success"])
        self.assertIn(result["level"], {"high", "possible"})
        self.assertFalse(result["auto_merge"])
        self.assertEqual(before, self.snapshot())

    def test_04_merge_requires_confirmation_and_keeps_both_records(self):
        first = register_lost(_lost())
        second = register_lost(_lost(duplicate_acknowledged=True))
        with self.assertRaises(BusinessError) as ctx:
            duplicate_handler({
                "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "merge",
                "source_id": second["item"]["id"], "target_id": first["item"]["id"],
            })
        self.assertEqual("confirmation_required", ctx.exception.code)
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual(2, len(records))
        self.assertTrue(all(record["status"] == "open" for record in records))

        merged = duplicate_handler({
            "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "merge",
            "source_id": second["item"]["id"], "target_id": first["item"]["id"], "confirm": True,
            "reason": "用户确认是同一部手机的重复发布",
        })
        self.assertTrue(merged["changed"])
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual(2, len(records), "合并不允许删除记录")
        source = next(record for record in records if record["id"] == second["item"]["id"])
        target = next(record for record in records if record["id"] == first["item"]["id"])
        self.assertEqual("merged", source["status"])
        self.assertEqual(first["item"]["id"], source["merged_into"])
        self.assertIn(second["item"]["id"], target["merged_from"])
        # 合并后不再作为重复候选参与比较
        again = duplicate_handler({
            "action": "check", "data_mode": "test", "item_type": "lost",
            "record_id": first["item"]["id"],
        })
        self.assertNotIn(second["item"]["id"], [entry["item_id"] for entry in again["candidates"]])

    def test_05_update_requires_confirmation_and_field_whitelist(self):
        first = register_lost(_lost())
        with self.assertRaises(BusinessError) as ctx:
            duplicate_handler({
                "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "update",
                "target_id": first["item"]["id"], "changes": {"color": "深空灰"},
            })
        self.assertEqual("confirmation_required", ctx.exception.code)
        with self.assertRaises(BusinessError) as bad:
            duplicate_handler({
                "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "update",
                "target_id": first["item"]["id"], "changes": {"status": "returned"}, "confirm": True,
            })
        self.assertEqual("invalid_changes", bad.exception.code)
        result = duplicate_handler({
            "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "update",
            "target_id": first["item"]["id"], "changes": {"color": "深空灰"}, "confirm": True,
            "reason": "用户更正颜色",
        })
        self.assertTrue(result["changed"])
        record = next(item for item in load_json(data_path("lost_items.json", "test"), [])
                      if item["id"] == first["item"]["id"])
        self.assertEqual("深空灰", record["color"])
        self.assertEqual("open", record["status"])

    def test_06_keep_separate_records_decision_without_touching_business_fields(self):
        first = register_lost(_lost())
        second = register_lost(_lost(duplicate_acknowledged=True))
        result = duplicate_handler({
            "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "keep_separate",
            "source_id": second["item"]["id"], "target_id": first["item"]["id"], "confirm": True,
            "reason": "用户确认是两位同学各自的手机",
        })
        self.assertFalse(result["changed"])
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual(2, len(records))
        self.assertTrue(all(record["status"] == "open" for record in records))
        events = audit_events("test", "duplicate_decision")
        self.assertEqual(1, len(events))
        self.assertEqual("keep_separate", events[0]["decision"])


class ClaimSecurityTests(SecurityTestBase):
    def setUp(self):
        super().setUp()
        self.item = register_found(_found())["item"]
        self.found_id = self.item["id"]

    def claim(self, answers, **extra):
        return verify_claim({
            "data_mode": "test", "found_item_id": self.found_id,
            "answers": answers, "claimant_alias": "模拟认领人甲", "confirm": True, **extra,
        })

    def test_07_questions_never_include_answer_or_per_item_detail(self):
        result = verify_claim({"data_mode": "test", "found_item_id": self.found_id})
        self.assertEqual("verification_required", result["status"])
        self.assertEqual(1, len(result["questions"]))
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("LY", serialized)
        self.assertNotIn('"answer"', serialized)
        self.assertEqual("staff_only", result["detail_visibility"])
        # 受限库对外也只有聚合结果
        public = questions_for(self.found_id, "test")
        self.assertNotIn("LY", json.dumps(public, ensure_ascii=False))
        self.assertEqual(1, public["question_count"])
        self.assertIn("questions", public)

    def test_08_wrong_answer_is_recorded_pending_review_without_hints(self):
        result = self.claim(["AB"])
        self.assertEqual("pending_human_review", result["status"])
        self.assertEqual(0.0, result["claim"]["verification_score"])
        self.assertNotIn("checks", result["claim"])
        self.assertEqual("not_determined", result["claim"]["ownership_determination"])
        self.assertTrue(result["claim"]["requires_human_confirmation"])
        self.assertEqual("not_completed", result["claim"]["handover_status"])
        stored = load_json(data_path("claims.json", "test"), [])
        self.assertEqual(1, len(stored))
        self.assertIn("checks", stored[0], "逐题信息只保存在供人工审核的记录里")
        self.assertNotIn("LY", json.dumps(stored, ensure_ascii=False))
        # 物品状态不变
        found = load_json(data_path("found_items.json", "test"), [])
        self.assertEqual("open", found[0]["status"])

    def test_09_correct_answer_still_requires_manual_review(self):
        result = self.claim(["LY"])
        self.assertEqual(100.0, result["claim"]["verification_score"])
        self.assertEqual("pending_human_review", result["claim"]["status"])
        self.assertEqual("not_determined", result["claim"]["ownership_determination"])

    def test_10_attempt_limit_records_abnormal_attempt(self):
        for index in range(5):
            result = self.claim(["XX"], claimant_alias=f"模拟认领人{index}")
            self.assertEqual("pending_human_review", result["status"])
        with self.assertRaises(BusinessError) as ctx:
            self.claim(["LY"], claimant_alias="模拟认领人己")
        self.assertEqual("verification_attempt_limit_reached", ctx.exception.code)
        self.assertEqual(5, len(load_json(data_path("claims.json", "test"), [])))
        blocked = audit_events("test", "claim_attempt_blocked")
        self.assertEqual(1, len(blocked))
        self.assertEqual("attempt_limit", blocked[0]["reason"])
        flagged = audit_events("test", "claim_attempt_flagged")
        self.assertTrue(flagged)
        anomalies = {reason for event in flagged for reason in event["anomalies"]}
        self.assertIn("weak_band", anomalies)
        self.assertIn("multiple_aliases", anomalies)

    def test_11_returned_item_cannot_be_claimed(self):
        records = load_json(data_path("found_items.json", "test"), [])
        records[0]["status"] = "returned"
        save_json(data_path("found_items.json", "test"), records)
        with self.assertRaises(BusinessError) as ctx:
            verify_claim({"data_mode": "test", "found_item_id": self.found_id})
        self.assertEqual("item_not_claimable", ctx.exception.code)

    def test_12_approved_claim_blocks_new_attempt_even_if_status_not_updated(self):
        token = self.staff_token()
        claim = self.claim(["LY"])
        review_handler({
            "action": "review", "data_mode": "test", "claim_id": claim["claim"]["id"],
            "decision": "approve", "staff_token": token, "confirm": True, "reason": "当面核对无误",
        })
        with self.assertRaises(BusinessError) as ctx:
            verify_claim({"data_mode": "test", "found_item_id": self.found_id})
        self.assertEqual("item_not_claimable", ctx.exception.code)
        self.assertIn("审核通过", ctx.exception.message)

    def test_13_verification_question_policy(self):
        leaky = dict(_found(), verification_features=[{"question": "保护壳内侧是不是刻着 LY？", "answer": "LY"}])
        with self.assertRaises(BusinessError) as ctx:
            register_found(leaky)
        self.assertIn(ctx.exception.code, {"verification_answer_leaked", "verification_question_closed"})

        closed = dict(_found(), verification_features=[{"question": "保护壳是透明的吗？", "answer": "透明磨砂"}])
        with self.assertRaises(BusinessError) as closed_ctx:
            register_found(closed)
        self.assertEqual("verification_question_closed", closed_ctx.exception.code)

        generic = dict(_found(), verification_features=[{"question": "手机是否黑色？", "answer": "是"}])
        with self.assertRaises(BusinessError) as generic_ctx:
            register_found(generic)
        self.assertIn(generic_ctx.exception.code, {"verification_question_closed", "verification_answer_too_generic"})

        leaked_public = dict(_found(), verification_features=[
            {"question": "屏幕上显示的是哪个词？", "answer": "透明保护壳"},
        ])
        with self.assertRaises(BusinessError) as public_ctx:
            register_found(leaked_public)
        self.assertEqual("verification_answer_in_public_text", public_ctx.exception.code)

    def test_14_evaluate_is_internal_only_and_hides_details(self):
        detail = evaluate(self.found_id, ["LY"], "test")
        self.assertEqual(100.0, detail["score"])
        self.assertEqual("strong", detail["band"])
        self.assertEqual(1, detail["matched_count"])
        self.assertNotIn("answer", json.dumps(detail, ensure_ascii=False))


class ManualClaimFallbackTests(SecurityTestBase):
    def setUp(self):
        super().setUp()
        self.found_id = register_found(_found(verification_features=[]))["item"]["id"]

    def test_missing_private_features_can_submit_manual_review(self):
        prepared = verify_claim({"data_mode": "test", "found_item_id": self.found_id})
        self.assertEqual("manual_verification_required", prepared["status"])
        self.assertTrue(prepared["can_submit_manual_review"])
        self.assertTrue(prepared["handover_location"])
        self.assertEqual([], prepared["questions"])

        submitted = verify_claim({
            "data_mode": "test", "found_item_id": self.found_id,
            "manual_review_requested": True, "claimant_alias": "模拟认领人甲", "confirm": True,
        })
        self.assertEqual("pending_human_review", submitted["status"])
        self.assertTrue(submitted["manual_review_only"])
        self.assertEqual("manual_only", submitted["claim"]["verification_band"])
        self.assertIsNone(submitted["claim"]["verification_score"])
        self.assertNotIn("checks", submitted["claim"])
        self.assertEqual([], load_json(data_path("claims.json", "test"), [])[0]["checks"])

    def test_chinese_hidden_answer_can_be_registered_and_verified(self):
        feature = [{"question": "杯套里面画的是什么？", "answer": "一片银杏叶"}]
        registered = register_found(_found(
            verification_features=feature, duplicate_acknowledged=True,
        ))
        found_id = registered["item"]["id"]

        prepared = verify_claim({"data_mode": "test", "found_item_id": found_id})
        self.assertEqual(["杯套里面画的是什么？"], prepared["questions"])
        submitted = verify_claim({
            "data_mode": "test", "found_item_id": found_id,
            "answers": ["一片银杏叶"], "claimant_alias": "中文答案测试人", "confirm": True,
        })
        self.assertEqual("pending_human_review", submitted["status"])
        self.assertEqual(100.0, submitted["claim"]["verification_score"])


class StaffReviewTests(SecurityTestBase):
    def setUp(self):
        super().setUp()
        self.found_id = register_found(_found())["item"]["id"]
        self.claim_id = verify_claim({
            "data_mode": "test", "found_item_id": self.found_id,
            "answers": ["LY"], "claimant_alias": "模拟认领人甲", "confirm": True,
        })["claim"]["id"]

    def test_15_review_requires_staff_token(self):
        with self.assertRaises(BusinessError) as ctx:
            review_handler({
                "action": "review", "data_mode": "test", "claim_id": self.claim_id,
                "decision": "approve", "confirm": True,
            })
        self.assertEqual("staff_auth_required", ctx.exception.code)
        with self.assertRaises(BusinessError) as bad:
            review_handler({
                "action": "review", "data_mode": "test", "claim_id": self.claim_id,
                "decision": "approve", "confirm": True, "staff_token": "伪造令牌",
            })
        self.assertEqual("invalid_staff_token", bad.exception.code)

    def test_16_agent_self_asserted_admin_is_rejected(self):
        token = self.staff_token()
        for assertion in ({"is_admin": True}, {"role": "admin"}, {"permissions": ["all"]}):
            with self.assertRaises(BusinessError) as ctx:
                review_handler({
                    "action": "review", "data_mode": "test", "claim_id": self.claim_id,
                    "decision": "approve", "staff_token": token, "confirm": True, **assertion,
                })
            self.assertEqual("admin_self_assertion_rejected", ctx.exception.code)
        self.assertEqual("pending_human_review",
                         load_json(data_path("claims.json", "test"), [])[0]["status"])

    def test_17_approve_then_handover_records_time_and_closes_item(self):
        token = self.staff_token()
        approved = review_handler({
            "action": "review", "data_mode": "test", "claim_id": self.claim_id,
            "decision": "approve", "staff_token": token, "confirm": True, "reason": "当面核对无误",
        })
        self.assertEqual("approved", approved["status"])
        self.assertEqual("open", load_json(data_path("found_items.json", "test"), [])[0]["status"],
                         "审核通过不得自动归还")

        handover = review_handler({
            "action": "handover", "data_mode": "test", "claim_id": self.claim_id,
            "staff_token": token, "confirm": True, "handover_at": "2026-11-28T09:00:00+08:00",
            "note": "在图书馆服务台当面交接",
        })
        self.assertEqual("handed_over", handover["status"])
        self.assertEqual("returned", handover["found_item_status"])
        claims = load_json(data_path("claims.json", "test"), [])
        self.assertEqual("handed_over", claims[0]["status"])
        self.assertEqual("2026-11-28T09:00:00+08:00", claims[0]["handover"]["at"])
        self.assertEqual("completed", claims[0]["handover_status"])
        self.assertTrue(claims[0]["handover"]["manual"])
        found = load_json(data_path("found_items.json", "test"), [])
        self.assertEqual("returned", found[0]["status"])
        self.assertEqual("2026-11-28T09:00:00+08:00", found[0]["returned_at"])

        with self.assertRaises(BusinessError) as duplicate:
            review_handler({
                "action": "handover", "data_mode": "test", "claim_id": self.claim_id,
                "staff_token": token, "confirm": True,
            })
        self.assertEqual("handover_duplicate", duplicate.exception.code)
        with self.assertRaises(BusinessError) as revoked:
            verify_claim({"data_mode": "test", "found_item_id": self.found_id})
        self.assertEqual("item_not_claimable", revoked.exception.code)
        self.assertEqual(1, len(audit_events("test", "handover_recorded")))

    def test_18_handover_requires_approved_claim(self):
        token = self.staff_token()
        with self.assertRaises(BusinessError) as ctx:
            review_handler({
                "action": "handover", "data_mode": "test", "claim_id": self.claim_id,
                "staff_token": token, "confirm": True,
            })
        self.assertEqual("handover_requires_approval", ctx.exception.code)

    def test_19_reject_requires_reason_and_keeps_item_open(self):
        token = self.staff_token()
        with self.assertRaises(BusinessError) as ctx:
            review_handler({
                "action": "review", "data_mode": "test", "claim_id": self.claim_id,
                "decision": "reject", "staff_token": token, "confirm": True,
            })
        self.assertEqual("missing_reason", ctx.exception.code)
        result = review_handler({
            "action": "review", "data_mode": "test", "claim_id": self.claim_id,
            "decision": "reject", "staff_token": token, "confirm": True,
            "reason": "认领人无法说明隐藏特征",
        })
        self.assertEqual("rejected", result["status"])
        self.assertEqual("open", load_json(data_path("found_items.json", "test"), [])[0]["status"])
        reviewed = audit_events("test", "claim_reviewed")
        self.assertEqual("reject", reviewed[0]["decision"])
        self.assertEqual("值班员甲", reviewed[0]["reviewer"])

    def test_20_pending_list_hides_answers_and_requires_token(self):
        token = self.staff_token()
        listing = review_handler({"action": "list", "data_mode": "test", "staff_token": token})
        self.assertEqual(1, listing["pending_count"])
        self.assertNotIn("LY", json.dumps(listing, ensure_ascii=False))
        self.assertNotIn("checks", json.dumps(listing, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
