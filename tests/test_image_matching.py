"""CLIP 图片匹配与匹配评分接入测试。

所有图片为本地生成的合成测试图，不含个人信息；所有写操作只使用
tests/data/，正式 data/ 仅做只读快照对比。
"""
from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path

from scripts.common import BASE_DIR, data_path, load_json, save_json
from scripts.image_matching import (
    MODEL_NAME,
    backend_status,
    compare_images,
    embed_image,
    similarity_between,
)
from scripts.match_items import match_items
from scripts.register_found import register_found
from scripts.register_lost import register_lost

FIXTURE_IMAGES = BASE_DIR / "tests" / "fixtures" / "images"
IMAGE_DIR = BASE_DIR / "images"


class ImageMatchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        IMAGE_DIR.mkdir(parents=True, exist_ok=True)
        for name in (
            "backpack_front.png", "backpack_angle.png",
            "backpack_other.png", "umbrella.png", "corrupted.jpg",
        ):
            shutil.copyfile(FIXTURE_IMAGES / name, IMAGE_DIR / f"test_{name}")
        cls.fixtures = json.loads(
            (BASE_DIR / "tests" / "fixtures" / "mock_records.json").read_text(encoding="utf-8")
        )
        cls.front = "images/test_backpack_front.png"
        cls.angle = "images/test_backpack_angle.png"
        cls.other = "images/test_backpack_other.png"
        cls.umbrella = "images/test_umbrella.png"
        cls.corrupted = "images/test_corrupted.jpg"

    def setUp(self):
        for filename in ("lost_items.json", "found_items.json", "claims.json", "notifications.json"):
            save_json(data_path(filename, "test"), [])
        save_json(data_path("private/verification.json", "test"), {})

    def test_01_backend_status(self):
        status = backend_status()
        self.assertTrue(status["available"], status.get("error"))
        self.assertEqual(MODEL_NAME, status["model"])
        self.assertEqual(512, status["feature_dim"])
        self.assertIn(status["device"], {"cpu", "cuda"})

    def test_02_same_image_similarity_and_cache(self):
        first = embed_image(self.front)
        self.assertEqual(512, first["dim"])
        second = embed_image(self.front)
        self.assertTrue(second["cached"])
        result = similarity_between(self.front, self.front)
        self.assertEqual("ok", result["status"])
        self.assertAlmostEqual(1.0, result["similarity"], places=4)

    def test_03_same_item_different_angle(self):
        result = similarity_between(self.front, self.angle)
        self.assertEqual("ok", result["status"])
        self.assertGreater(result["similarity"], 0.90)
        self.assertLess(result["similarity"], 1.0)

    def test_04_same_type_different_individual(self):
        angle = similarity_between(self.front, self.angle)["similarity"]
        other = similarity_between(self.front, self.other)["similarity"]
        different = similarity_between(self.front, self.umbrella)["similarity"]
        self.assertGreater(angle, other)
        self.assertGreater(other, different)
        self.assertGreater(other, 0.80)
        self.assertLess(different, 0.85)

    def test_05_missing_image_is_unavailable_not_zero(self):
        result = similarity_between(self.front, "images/test_not_exists.png")
        self.assertEqual("unavailable", result["status"])
        self.assertIsNone(result["similarity"])

        comparison = compare_images({
            "image_path": self.front,
            "candidates": [
                {"candidate_id": "missing", "image_path": "images/test_not_exists.png"},
                {"candidate_id": "ok", "image_path": self.front},
            ],
        })
        self.assertEqual(1, comparison["available_count"])
        self.assertEqual(1, comparison["unavailable_count"])
        missing = next(entry for entry in comparison["candidates"] if entry["candidate_id"] == "missing")
        self.assertIsNone(missing["similarity"])
        self.assertEqual("unavailable", missing["status"])

        missing_target = compare_images({
            "image_path": "images/test_not_exists.png",
            "candidates": [{"candidate_id": "ok", "image_path": self.front}],
        })
        self.assertEqual("unavailable", missing_target["status"])
        self.assertIsNone(missing_target["candidates"][0]["similarity"])

    def test_06_corrupted_image_invalid(self):
        result = similarity_between(self.front, self.corrupted)
        self.assertEqual("invalid", result["status"])
        self.assertIsNone(result["similarity"])
        self.assertIn("无法解码", result["reason"])

    def test_07_cache_invalidates_after_file_change(self):
        target = IMAGE_DIR / "test_cache_probe.png"
        shutil.copyfile(FIXTURE_IMAGES / "backpack_front.png", target)
        first = embed_image("images/test_cache_probe.png")
        self.assertFalse(first["cached"])
        self.assertTrue(embed_image("images/test_cache_probe.png")["cached"])
        target.write_bytes(target.read_bytes() + b"\x00")
        changed = embed_image("images/test_cache_probe.png")
        self.assertFalse(changed["cached"])

    def test_08_registration_links_confirmed_image(self):
        lost = register_lost(dict(self.fixtures["lost"][0], image_path=self.front))
        found = register_found(dict(self.fixtures["found"][0], image_path=self.front))
        self.assertTrue(lost["image_linked"])
        self.assertTrue(found["image_linked"])
        lost_records = load_json(data_path("lost_items.json", "test"), [])
        found_records = load_json(data_path("found_items.json", "test"), [])
        self.assertEqual(self.front, lost_records[0]["image_path"])
        self.assertEqual(self.front, found_records[0]["image_path"])

    def test_09_match_uses_image_dimension(self):
        register_lost(dict(self.fixtures["lost"][0], image_path=self.front))
        register_found(dict(self.fixtures["found"][0], image_path=self.front))
        result = match_items({
            "data_mode": "test", "item_type": "lost", "item_id": "L000001",
            "min_score": 0, "top_n": 3,
        })
        top = result["candidates"][0]
        image = top["breakdown"]["image"]
        self.assertTrue(image["available"])
        self.assertIn("image", top["compared_dimensions"])
        self.assertAlmostEqual(0.10, image["original_weight"], places=3)
        self.assertGreaterEqual(image["similarity"], 0.999)
        self.assertIn("图片相似", " ".join(top["match_reasons"]))

    def test_10_match_without_image_not_penalized(self):
        register_lost(dict(self.fixtures["lost"][0], image_path=self.front))
        register_found(self.fixtures["found"][0])
        result = match_items({
            "data_mode": "test", "item_type": "lost", "item_id": "L000001",
            "min_score": 0, "top_n": 3,
        })
        top = result["candidates"][0]
        image = top["breakdown"]["image"]
        self.assertFalse(image["available"])
        self.assertEqual("unavailable", image["status"])
        self.assertIsNone(image["similarity"])
        self.assertEqual(1.0, top["effective_weight"])

    def test_11_formal_data_isolation(self):
        before = {
            name: load_json(data_path(name, "formal"), [])
            for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json")
        }
        register_lost(dict(self.fixtures["lost"][0], image_path=self.front))
        register_found(dict(self.fixtures["found"][0], image_path=self.front))
        for name, snapshot in before.items():
            self.assertEqual(snapshot, load_json(data_path(name, "formal"), []))

    def test_12_corrupted_image_rejected_at_registration(self):
        from scripts.common import BusinessError

        with self.assertRaises(BusinessError) as ctx:
            register_found(dict(self.fixtures["found"][0], image_path=self.corrupted))
        self.assertEqual("invalid_image", ctx.exception.code)
        self.assertEqual([], load_json(data_path("found_items.json", "test"), []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
