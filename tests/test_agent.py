from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts import agent, agent_tools, llm  # noqa: E402
from scripts.common import BusinessError, data_path, load_json  # noqa: E402


def tool_call(name: str, arguments: dict | str, call_id: str = "call_1") -> dict:
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)
    return {
        "content": "",
        "finish_reason": "tool_calls",
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": raw},
        }],
    }


class SequenceModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, messages, tools):
        self.calls.append((messages, tools))
        return self.responses.pop(0)


class AgentRuntimeTests(unittest.TestCase):
    def test_relative_time_is_resolved_before_model_call(self):
        model = SequenceModel([
            {"content": "我会使用已经换算的日期。", "tool_calls": [], "finish_reason": "stop"},
        ])
        agent.run_agent(
            [{"role": "user", "content": "昨天晚上捡到的"}],
            {"data_mode": "test"},
            model,
        )
        system_contents = [
            message.get("content", "") for message in model.calls[0][0]
            if message.get("role") == "system"
        ]
        self.assertTrue(any("不要再追问具体日期" in content for content in system_contents))
        self.assertTrue(any("T20:00:00+08:00" in content for content in system_contents))

    def test_tool_call_result_then_final_answer(self):
        model = SequenceModel([
            tool_call("search_items", {"item_type": "all", "status": "open", "limit": 2}),
            {"content": "我找到了公开记录，请查看查询结果卡片。", "tool_calls": [], "finish_reason": "stop"},
        ])
        turn = agent.run_agent([{"role": "user", "content": "帮我看看最近的失物"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "completed")
        self.assertEqual(len(turn.tool_trace), 1)
        self.assertEqual(turn.tool_trace[0]["tool"], "search_items")
        self.assertTrue(any(card["type"] == "search_results" for card in turn.cards))
        second_messages = model.calls[1][0]
        self.assertTrue(any(message.get("role") == "tool" for message in second_messages))

    def test_prepare_registration_returns_pending_without_write(self):
        before = len(load_json(data_path("lost_items.json", "test"), []))
        args = {
            "category": "电子产品", "subcategory": "耳机", "color": "绿色",
            "brand": "测试品牌", "campus": "粤海校区", "place": "图书馆",
            "event_time": "2026-11-29T16:00:00+08:00",
            "description": "绿色测试耳机，外壳有星形贴纸。",
        }
        model = SequenceModel([
            tool_call("prepare_register_lost", args),
            {"content": "登记草稿已准备，请在卡片中确认。", "tool_calls": [], "finish_reason": "stop"},
        ])
        with patch.dict(os.environ, {"LIYUAN_ENABLE_LLM": "0"}):
            turn = agent.run_agent([{"role": "user", "content": "帮我登记"}], {"data_mode": "test"}, model)
        after = len(load_json(data_path("lost_items.json", "test"), []))
        self.assertEqual(before, after)
        self.assertEqual(turn.status, "needs_confirmation")
        self.assertEqual(turn.pending_actions[0]["action_type"], "register_lost")
        self.assertNotIn("confirm", turn.pending_actions[0]["execution_payload"])

    def test_tool_schema_rejects_confirm_and_unknown_fields(self):
        with self.assertRaises(BusinessError) as caught:
            agent_tools.validate_tool_arguments("prepare_register_lost", {"text": "耳机", "confirm": True})
        self.assertEqual(caught.exception.code, "invalid_agent_tool_arguments")

    def test_invalid_json_is_returned_to_model_for_recovery(self):
        model = SequenceModel([
            tool_call("search_items", "{bad json"),
            {"content": "参数格式有误，请重新描述查询条件。", "tool_calls": [], "finish_reason": "stop"},
        ])
        turn = agent.run_agent([{"role": "user", "content": "查询"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "completed")
        tool_messages = [message for message in model.calls[1][0] if message.get("role") == "tool"]
        self.assertIn("invalid_tool_json", tool_messages[-1]["content"])

    def test_unknown_tool_is_safe_error_result(self):
        model = SequenceModel([
            tool_call("delete_everything", {}),
            {"content": "该操作不受支持。", "tool_calls": [], "finish_reason": "stop"},
        ])
        turn = agent.run_agent([{"role": "user", "content": "删除数据"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "completed")
        self.assertEqual(turn.tool_trace[0]["error_code"], "unknown_agent_tool")

    def test_repeated_tool_call_stops_loop(self):
        response = tool_call("search_items", {"query": "耳机"})
        model = SequenceModel([response, response])
        turn = agent.run_agent([{"role": "user", "content": "查耳机"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "error")
        self.assertEqual(turn.error["code"], "repeated_tool_call")

    def test_multiple_tool_calls_are_serialized(self):
        first = tool_call("search_items", {"query": "耳机"})["tool_calls"][0]
        second = tool_call("search_items", {"query": "手机"}, "call_2")["tool_calls"][0]
        model = SequenceModel([
            {"content": "", "tool_calls": [first, second], "finish_reason": "tool_calls"},
            {"content": "两项查询已按顺序完成。", "tool_calls": [], "finish_reason": "stop"},
        ])
        turn = agent.run_agent([{"role": "user", "content": "查询"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "completed")
        self.assertEqual([entry["tool"] for entry in turn.tool_trace], ["search_items", "search_items"])
        second_round = model.calls[1][0]
        self.assertEqual(len([message for message in second_round if message.get("role") == "tool"]), 2)

    def test_registration_and_search_in_same_response_keep_confirmation(self):
        registration = tool_call("prepare_register_lost", {
            "category": "电子产品", "subcategory": "手机", "color": "银色",
            "campus": "粤海校区", "place": "图书馆",
            "event_time": "2026-11-28T20:00:00+08:00",
            "description": "在图书馆丢失一部银色手机。",
        }, "prepare_1")["tool_calls"][0]
        search = tool_call("search_items", {"query": "银色手机", "item_type": "found"}, "search_1")["tool_calls"][0]
        model = SequenceModel([
            {"content": "", "tool_calls": [registration, search], "finish_reason": "tool_calls"},
            {"content": "草稿和候选查询均已准备，请先确认登记。", "tool_calls": [], "finish_reason": "stop"},
        ])
        with patch.dict(os.environ, {"LIYUAN_ENABLE_LLM": "0"}):
            turn = agent.run_agent([{"role": "user", "content": "我丢了银色手机"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "needs_confirmation")
        self.assertEqual(len(turn.pending_actions), 1)
        self.assertEqual(turn.pending_actions[0]["action_type"], "register_lost")
        self.assertFalse(
            any(card["type"] == "search_results" for card in turn.cards),
            "空查询结果不应生成长期占据页面的卡片",
        )

    def test_max_steps_stops_without_write(self):
        model = SequenceModel([
            tool_call("search_items", {"query": "耳机"}, "call_1"),
            tool_call("search_items", {"query": "手机"}, "call_2"),
        ])
        with patch.object(agent, "AGENT_MAX_STEPS", 2):
            turn = agent.run_agent([{"role": "user", "content": "连续查询"}], {"data_mode": "test"}, model)
        self.assertEqual(turn.status, "error")
        self.assertEqual(turn.error["code"], "agent_max_steps_reached")

    def test_prepare_claim_is_read_only_pending_action(self):
        read_only = {
            "success": True, "status": "verification_required",
            "questions": ["物品有什么隐藏特征？"],
            "attempt_limit": 5, "attempts_used": 0, "remaining_attempts": 5,
        }
        with patch.object(agent_tools, "verify_claim", return_value=read_only) as handler:
            result = agent_tools.dispatch_tool(
                "prepare_claim", {"found_item_id": "F000001"}, {"data_mode": "test"},
            )
        self.assertNotIn("answers", handler.call_args.args[0])
        self.assertNotIn("confirm", handler.call_args.args[0])
        self.assertEqual(result["status"], "confirmation_required")
        self.assertTrue(result["_pending_action"]["display_payload"]["questions"])
        self.assertNotIn("answers", result["_pending_action"]["execution_payload"])

    def test_phone_number_is_redacted_before_model_call(self):
        model = SequenceModel([{"content": "请不要在聊天中发送联系方式。", "tool_calls": [], "finish_reason": "stop"}])
        agent.run_agent([{"role": "user", "content": "手机号是13800138000"}], {"data_mode": "test"}, model)
        sent = json.dumps(model.calls[0][0], ensure_ascii=False)
        self.assertNotIn("13800138000", sent)
        self.assertIn("手机号已脱敏", sent)

    def test_confirm_executor_injects_confirm_and_is_one_time(self):
        action = {
            "action_id": "action-1",
            "action_type": "register_lost",
            "display_payload": {},
            "execution_payload": {"data_mode": "test", "description": "测试"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with patch.object(agent_tools, "register_lost", return_value={"success": True, "status": "registered"}) as handler:
            result = agent_tools.execute_pending_action(action, {"contact_alias": "测试同学"}, set())
        self.assertEqual(result["status"], "executed")
        self.assertTrue(handler.call_args.args[0]["confirm"])
        self.assertEqual(handler.call_args.args[0]["contact_alias"], "测试同学")
        with self.assertRaises(BusinessError) as caught:
            agent_tools.execute_pending_action(action, {}, {"action-1"})
        self.assertEqual(caught.exception.code, "pending_action_already_used")

    def test_expired_action_is_rejected(self):
        action = {
            "action_id": "expired",
            "action_type": "register_found",
            "display_payload": {},
            "execution_payload": {"data_mode": "test"},
            "created_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        }
        with self.assertRaises(BusinessError) as caught:
            agent_tools.execute_pending_action(action)
        self.assertEqual(caught.exception.code, "pending_action_expired")

    def test_claim_answers_only_enter_trusted_executor(self):
        action = {
            "action_id": "claim-1",
            "action_type": "submit_claim",
            "display_payload": {"questions": ["特征？"]},
            "execution_payload": {"data_mode": "test", "found_item_id": "F000001"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with patch.object(agent_tools, "verify_claim", return_value={"success": True, "status": "pending_human_review"}) as handler:
            agent_tools.execute_pending_action(action, {"answers": ["秘密答案"], "claimant_alias": "同学"})
        payload = handler.call_args.args[0]
        self.assertEqual(payload["answers"], ["秘密答案"])
        self.assertTrue(payload["confirm"])

    def test_hidden_verification_features_only_enter_trusted_executor(self):
        action = {
            "action_id": "found-1",
            "action_type": "register_found",
            "display_payload": {},
            "execution_payload": {"data_mode": "test", "description": "公开描述"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        secret = [{"question": "内侧有什么图案？", "answer": "星星"}]
        with patch.object(agent_tools, "register_found", return_value={"success": True, "status": "registered"}) as handler:
            agent_tools.execute_pending_action(action, {"verification_features": secret})
        payload = handler.call_args.args[0]
        self.assertEqual(payload["verification_features"], secret)
        self.assertTrue(payload["confirm"])

    def test_chat_with_tools_disables_parallel_and_thinking(self):
        with patch.object(llm, "_chat", return_value={"content": "ok"}) as wrapped:
            llm.chat_with_tools([{"role": "user", "content": "hi"}], agent_tools.TOOL_SCHEMAS)
        kwargs = wrapped.call_args.kwargs
        self.assertEqual(kwargs["tool_choice"], "auto")
        self.assertFalse(kwargs["parallel_tool_calls"])
        self.assertFalse(kwargs["thinking"])


if __name__ == "__main__":
    unittest.main()

