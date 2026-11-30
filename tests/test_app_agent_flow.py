"""智能助手页面的确定性登记后流程。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app


class AgentPageFlowTests(unittest.TestCase):
    def _state(self) -> dict:
        return {"agent_ui_messages": [], "agent_cards": []}

    def test_lost_registration_match_displays_candidates(self):
        state = self._state()
        result = {
            "ok": True,
            "result": {
                "source_item": {"id": "L000001"},
                "candidates": [{
                    "score": 88.0,
                    "match_level_label": "高度匹配",
                    "item": {"id": "F000001", "type": "found", "status": "open"},
                }],
            },
        }
        with patch.object(app, "st", SimpleNamespace(session_state=state)), \
                patch.object(app, "_call_business", return_value=result):
            app._agent_match_registered_lost("L000001")
        self.assertEqual("match_results", state["agent_cards"][0]["type"])
        self.assertIn("相似的拾物记录", state["agent_ui_messages"][0]["content"])

    def test_lost_registration_without_match_gives_next_step(self):
        state = self._state()
        with patch.object(app, "st", SimpleNamespace(session_state=state)), \
                patch.object(app, "_call_business", return_value={"ok": True, "result": {"candidates": []}}):
            app._agent_match_registered_lost("L000001")
        self.assertEqual([], state["agent_cards"])
        message = state["agent_ui_messages"][0]["content"]
        self.assertIn("暂未发现", message)
        self.assertIn("登记信息已保存", message)

    def test_closed_hidden_question_has_clear_guidance(self):
        problems = app._verification_input_problems(
            "是不是编织线", "是", "黑色编织材质数据线",
        )
        self.assertTrue(any("问题不能" in problem for problem in problems))
        self.assertTrue(any("答案不能" in problem for problem in problems))

    def test_agent_card_suppresses_redundant_assistant_message(self):
        state = {
            **self._state(),
            "agent_model_messages": [],
            "agent_pending_actions": {},
            "agent_tool_trace": [],
        }
        turn = SimpleNamespace(
            messages=[{"role": "assistant", "content": "模型上下文保留"}],
            assistant_message="这段文字不应与卡片重复显示",
            cards=[],
            pending_actions=[{
                "action_id": "action-1", "action_type": "register_lost",
            }],
            tool_trace=[],
        )
        with patch.object(app, "st", SimpleNamespace(session_state=state)):
            app._agent_accept_turn(turn)
        self.assertEqual([], state["agent_ui_messages"])
        self.assertEqual(turn.messages, state["agent_model_messages"])
        self.assertIn("action-1", state["agent_pending_actions"])

    def test_agent_message_remains_when_there_is_no_card(self):
        state = {
            **self._state(),
            "agent_model_messages": [],
            "agent_pending_actions": {},
            "agent_tool_trace": [],
        }
        turn = SimpleNamespace(
            messages=[], assistant_message="请补充物品颜色",
            cards=[], pending_actions=[], tool_trace=[],
        )
        with patch.object(app, "st", SimpleNamespace(session_state=state)):
            app._agent_accept_turn(turn)
        self.assertEqual("请补充物品颜色", state["agent_ui_messages"][0]["content"])

    def test_item_card_uses_readable_labeled_time(self):
        html = app._item_card_html({
            "id": "F000003", "type": "found", "status": "open",
            "category": "电子产品", "subcategory": "数据线", "color": "白色",
            "location": {"campus": "粤海校区"},
            "event_time": "2026-11-28T15:00:00+08:00",
        })
        self.assertIn("拾到时间：2026年11月28日 15:00", html)
        self.assertNotIn("2026-11-28T15:00:00+08:00", html)


if __name__ == "__main__":
    unittest.main()
