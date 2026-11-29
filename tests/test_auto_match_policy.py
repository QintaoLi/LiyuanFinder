from __future__ import annotations

import unittest
from unittest.mock import patch

from scripts import auto_match as auto_match_module


class AutoMatchEvidencePolicyTests(unittest.TestCase):
    def test_insufficient_candidate_remains_visible_but_creates_no_notification(self):
        match_result = {
            "success": True,
            "status": "completed",
            "candidates": [{
                "item": {"id": "F900001", "type": "found", "status": "open"},
                "score": 50.0,
                "information_sufficient": False,
                "effective_weight_percent": 45.0,
            }],
            "message": "匹配完成",
        }
        with patch.object(auto_match_module, "match_items", return_value=match_result):
            result = auto_match_module.auto_match({
                "data_mode": "test", "item_type": "lost", "item_id": "L900001",
                "min_score": 45, "confirm": True,
            })
        self.assertEqual(1, len(result["candidates"]), "弱候选仍应保留供人工查询")
        self.assertEqual(0, result["notification_count"])
        self.assertEqual(1, result["suppressed_insufficient_count"])
        self.assertIn("证据不足", result["message"])

    def test_sufficient_candidate_is_still_eligible(self):
        match_result = {
            "success": True,
            "status": "completed",
            "candidates": [{
                "item": {"id": "F900001", "type": "found", "status": "open"},
                "score": 86.0,
                "information_sufficient": True,
                "effective_weight_percent": 85.0,
            }],
            "message": "匹配完成",
        }
        with patch.object(auto_match_module, "match_items", return_value=match_result), \
             patch.object(auto_match_module, "update_json", return_value={"created": [], "duplicates": 1}):
            result = auto_match_module.auto_match({
                "data_mode": "test", "item_type": "lost", "item_id": "L900001",
                "min_score": 45, "confirm": True,
            })
        self.assertEqual(1, result["notification_eligible_count"])
        self.assertEqual(0, result["suppressed_insufficient_count"])


if __name__ == "__main__":
    unittest.main()
