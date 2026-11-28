"""evaluate-matching 实验脚手架的自检测试。

只校验“数据集与指标实现”是否自洽，不重跑完整实验（完整实验耗时约 2 分钟，
由 `python tests/evaluate_matching.py` 单独执行）。
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.match_items import calculate_match  # noqa: E402
from tests.evaluate_matching import (  # noqa: E402
    FIXED_NO_IMAGE,
    build_datasets,
    build_one_entry,
    compose_score,
    metrics,
    select_threshold,
)


class ExperimentDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test, cls.valid = build_datasets()

    def test_01_dataset_size_and_labels(self):
        self.assertEqual(100, len(self.test["lost_items"]))
        self.assertEqual(100, len(self.test["found_items"]))
        self.assertEqual(70, len(self.test["labels"]))
        negatives = [item for item in self.test["lost_items"] if item.get("no_match")]
        distractors = [item for item in self.test["found_items"] if item.get("distractor_of")]
        self.assertEqual(30, len(negatives))
        self.assertEqual(30, len(distractors))
        self.assertEqual(100, len(self.test["labels"]) + len(distractors))

    def test_02_each_pair_points_to_a_real_found_item(self):
        found_ids = {item["id"] for item in self.test["found_items"]}
        for label in self.test["labels"]:
            self.assertIn(label["found_id"], found_ids)
            self.assertTrue(label["found_id"].startswith("F"))

    def test_03_validation_is_independent_from_test(self):
        test_lost = {item["id"] for item in self.test["lost_items"]}
        valid_lost = {item["id"] for item in self.valid["lost_items"]}
        test_found = {item["id"] for item in self.test["found_items"]}
        valid_found = {item["id"] for item in self.valid["found_items"]}
        self.assertEqual(set(), test_lost & valid_lost)
        self.assertEqual(set(), test_found & valid_found)
        self.assertEqual(30, len(self.valid["labels"]))
        self.assertTrue(self.valid["meta"]["with_images"] is False)

    def test_04_answer_bank_never_contains_candidate_ids(self):
        for lost_id, answers in self.test["question_answers"].items():
            payload = " ".join(str(value) for value in answers.values())
            self.assertNotRegex(payload, r"[LF]\d{6}", f"{lost_id} 的回答里出现了候选编号")

    def test_05_twin_distractors_are_colocated_and_time_close(self):
        found = {item["id"]: item for item in self.test["found_items"]}
        pairs = {label["lost_id"]: label["found_id"] for label in self.test["labels"]}
        twins = [item for item in self.test["found_items"] if item.get("distractor_of")]
        checked = 0
        for twin in twins:
            if not twin.get("image_path"):
                continue
            true_found = found[pairs[twin["distractor_of"]]]
            self.assertEqual(true_found["location"]["place"], twin["location"]["place"])
            self.assertEqual(true_found["location"]["campus"], twin["location"]["campus"])
            delta = abs(
                (datetime.fromisoformat(twin["event_time"])
                 - datetime.fromisoformat(true_found["event_time"])).total_seconds()
            ) / 3600
            self.assertLessEqual(delta, 2.0)
            checked += 1
        self.assertGreaterEqual(checked, 2, "应至少有 2 条带图片的同款干扰物")

    def test_06_referenced_images_exist(self):
        manifest = self.test["image_manifest"]
        self.assertTrue(manifest)
        for entry in manifest:
            for key in ("lost_image", "found_image"):
                path = entry.get(key)
                if path:
                    self.assertTrue((BASE_DIR / path).exists(), f"图片不存在：{path}")

    def test_07_composer_matches_production_scorer(self):
        lost = self.test["lost_items"][0]
        found = self.test["found_items"][0]
        mine, _ = compose_score(build_one_entry(lost, found), FIXED_NO_IMAGE)
        theirs = calculate_match(lost, found, weights=FIXED_NO_IMAGE)["score"]
        self.assertAlmostEqual(theirs, mine, delta=0.02)


class MetricsTest(unittest.TestCase):
    def _row(self, truth, ranked, has_image=False):
        return {"query_id": "Q", "truth_id": truth, "has_image": has_image, "ranked": ranked}

    def test_top1_top3_mrr(self):
        rows = [
            self._row("F1", [("F1", 90.0), ("F2", 80.0)]),
            self._row("F2", [("F1", 90.0), ("F2", 80.0)]),
            self._row("F3", [("F1", 90.0), ("F2", 80.0), ("F3", 70.0)]),
            self._row(None, [("F1", 90.0)]),
        ]
        value = metrics(rows, threshold=85)
        self.assertAlmostEqual(1 / 3, value["top1_accuracy"], places=3)
        self.assertAlmostEqual(1.0, value["top3_accuracy"])
        self.assertAlmostEqual((1 + 0.5 + 1 / 3) / 3, round(value["mrr"], 4), places=3)
        self.assertAlmostEqual(1.0, value["false_recommend_rate"])

    def test_threshold_zero_recommends_everything(self):
        rows = [self._row("F1", [("F1", 10.0)]), self._row(None, [("F9", 5.0)])]
        value = metrics(rows, threshold=0)
        self.assertEqual(1, value["tp"])
        self.assertEqual(1, value["fp"])
        # 负样本也被推荐 → 有 1 个 FP，Precision 应为 1/(1+1)
        self.assertEqual(0.5, value["precision"])
        self.assertEqual(1.0, value["false_recommend_rate"])

    def test_select_threshold_avoids_extreme_plateau(self):
        # 全部满分时 F1 在 0–100 都是 1.0，应取平台中位而不是 100
        rows = [self._row("F1", [("F1", 100.0)]), self._row(None, [("F2", 0.0)])]
        threshold, value = select_threshold(rows)
        self.assertLess(threshold, 100)
        self.assertEqual(1.0, value["f1"])


if __name__ == "__main__":
    unittest.main()
