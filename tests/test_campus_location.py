"""校园空间距离智能匹配的单元测试。

覆盖：地点归一化与别名、模拟图上的 Dijkstra 数值（含绕行更短路径）、相似度
exp(-d/lambda)、lambda 单调性、跨校区、未知地点、通用指称、多义地点、不可达、
真实图的边完整性，以及 match_items 的地点维度接入与回退。
所有测试只读取知识库与 tests/data/ 下的模拟图，不写入任何业务数据。
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import unittest

from scripts.campus_location import (
    DEFAULT_GRAPH_FILE, load_graph, location_similarity, normalize_place_name,
    resolve_node, shortest_path, spatial_similarity,
)
from scripts.common import BASE_DIR, normalize_text
from scripts.match_items import calculate_match

MOCK_GRAPH = "tests/data/campus_graph_mock.json"
MOCK_CAMPUS = "模拟校区"


def mock_path(start: str, goal: str, graph_file: str = MOCK_GRAPH) -> dict:
    return shortest_path(start, goal, MOCK_CAMPUS, graph_file)


class NormalizationTests(unittest.TestCase):
    """地点名称、简称、别名归一化。"""

    def test_strip_campus_and_school_prefix(self):
        self.assertEqual("汇文楼", normalize_place_name("深圳大学粤海校区汇文楼"))
        self.assertEqual("图书馆", normalize_place_name("深大　图书馆"))
        self.assertEqual("启明楼", normalize_place_name("丽湖校区启明楼"))

    def test_alias_and_short_name(self):
        cases = [("北馆", "汇典楼"), ("北图", "汇典楼"), ("图书馆北馆", "汇典楼"),
                 ("文科楼", "汇文楼"), ("科技楼", "汇星楼"), ("行政楼", "汇元楼")]
        for name, expected in cases:
            resolved = resolve_node(name, "粤海校区")
            self.assertEqual("matched", resolved["status"], msg=name)
            self.assertEqual(expected, resolved["node"], msg=name)

    def test_lake_campus_grid_names(self):
        self.assertEqual("四方楼", resolve_node("教学楼", "丽湖校区")["node"])
        self.assertEqual("至快体育场", resolve_node("操场", "丽湖校区")["node"])
        self.assertEqual("启明楼", resolve_node("中央图书馆", "丽湖校区")["node"])

    def test_same_short_name_needs_campus(self):
        """「图书馆」在两校区指不同建筑：未给校区必须报多义，不得猜测。"""
        resolved = resolve_node("图书馆")
        self.assertEqual("ambiguous", resolved["status"])
        self.assertEqual(["丽湖校区·启明楼", "粤海校区·汇典楼"], sorted(resolved["candidates"]))
        self.assertEqual("汇典楼", resolve_node("图书馆", "粤海校区")["node"])
        self.assertEqual("启明楼", resolve_node("图书馆", "丽湖校区")["node"])

    def test_generic_term_not_resolved_to_specific_building(self):
        """通用指称「食堂」不得被估计成某一家餐厅。"""
        for campus in ("粤海校区", "丽湖校区"):
            resolved = resolve_node("食堂", campus)
            self.assertEqual("unknown", resolved["status"], msg=campus)
            self.assertIn("空间图未覆盖", resolved["reason"])

    def test_unknown_and_foreign_campus(self):
        unknown = resolve_node("南极科考站", "粤海校区")
        self.assertEqual("unknown", unknown["status"])
        self.assertIsNone(unknown["node"])
        foreign = resolve_node("图书馆", "南山校区")
        self.assertEqual("unknown", foreign["status"])
        self.assertIn("未知校区", foreign["reason"])


class MockGraphDijkstraTests(unittest.TestCase):
    """模拟图上的最短路与相似度数值，可手算校验。"""

    def test_direct_edge_distance(self):
        result = mock_path("模拟·东门", "模拟·图书馆")
        self.assertTrue(result["available"])
        self.assertEqual(100.0, result["distance_m"])
        self.assertEqual(["模拟·东门", "模拟·图书馆"], result["path"])

    def test_multi_hop_distance(self):
        result = mock_path("模拟·东门", "模拟·食堂")
        self.assertEqual(300.0, result["distance_m"])
        self.assertEqual(["模拟·东门", "模拟·图书馆", "模拟·食堂"], result["path"])

    def test_dijkstra_prefers_shorter_detour(self):
        """图书馆—体育馆 有 400m 直达边，但经食堂仅 300m，必须走中间节点。"""
        result = mock_path("模拟·图书馆", "模拟·体育馆")
        self.assertEqual(300.0, result["distance_m"])
        self.assertEqual(["模拟·图书馆", "模拟·食堂", "模拟·体育馆"], result["path"])

    def test_undirected_symmetry(self):
        forward = mock_path("模拟·东门", "模拟·体育馆")
        backward = mock_path("模拟·体育馆", "模拟·东门")
        self.assertEqual(400.0, forward["distance_m"])
        self.assertEqual(forward["distance_m"], backward["distance_m"])
        self.assertEqual(list(reversed(forward["path"])), backward["path"])

    def test_same_node(self):
        result = mock_path("模拟·食堂", "模拟·食堂")
        self.assertEqual(0.0, result["distance_m"])
        self.assertEqual(["模拟·食堂"], result["path"])
        self.assertEqual(1.0, spatial_similarity(0.0))

    def test_unreachable_isolated_node(self):
        result = mock_path("模拟·孤岛", "模拟·图书馆")
        self.assertEqual("unreachable", result["status"])
        self.assertFalse(result["available"])
        self.assertIsNone(result["distance_m"])
        self.assertIn("不存在通路", result["reason"])

    def test_unknown_node_in_mock_graph(self):
        result = mock_path("模拟·东门", "模拟·不存在")
        self.assertEqual("unknown", result["status"])
        self.assertFalse(result["available"])

    def test_mock_graph_is_labelled_simulated(self):
        graph = load_graph(MOCK_GRAPH)
        self.assertTrue(graph["is_simulated"])
        self.assertIn("模拟", graph["simulation_notice"])
        self.assertTrue(all(node["name"].startswith("模拟·") for node in graph["nodes"].values()))


class SimilarityFormulaTests(unittest.TestCase):
    """spatial = exp(-d/lambda)。"""

    def test_exponential_decay_values(self):
        for distance in (0, 100, 300, 600, 1000):
            expected = round(math.exp(-distance / 300), 4)
            self.assertAlmostEqual(expected, spatial_similarity(distance), places=4)

    def test_lambda_configurable_and_monotonic(self):
        strict = location_similarity("模拟·东门", "模拟·食堂", MOCK_CAMPUS, MOCK_CAMPUS,
                                     lambda_m=150, graph_file=MOCK_GRAPH)
        loose = location_similarity("模拟·东门", "模拟·食堂", MOCK_CAMPUS, MOCK_CAMPUS,
                                    lambda_m=600, graph_file=MOCK_GRAPH)
        self.assertAlmostEqual(round(math.exp(-300 / 150), 4), strict["similarity"], places=4)
        self.assertAlmostEqual(round(math.exp(-300 / 600), 4), loose["similarity"], places=4)
        self.assertLess(strict["similarity"], loose["similarity"])

    def test_similarity_decreases_with_distance(self):
        values = [spatial_similarity(distance) for distance in (0, 100, 200, 400, 800, 1600)]
        self.assertEqual(sorted(values, reverse=True), values)
        self.assertTrue(all(0.0 < value <= 1.0 for value in values))

    def test_missing_distance_returns_none_not_zero(self):
        """无距离时必须返回 None（不可用），不能当作相似度 0。"""
        self.assertIsNone(spatial_similarity(None))
        result = location_similarity("南极科考站", "汇典楼", "粤海校区", "粤海校区")
        self.assertFalse(result["available"])
        self.assertIsNone(result["similarity"])


class RealGraphTests(unittest.TestCase):
    """真实校园图的结构与可达性。"""

    def test_graph_metadata(self):
        graph = load_graph()
        self.assertEqual("knowledge/campus_graph.json", DEFAULT_GRAPH_FILE)
        self.assertFalse(graph["is_simulated"])
        self.assertEqual(300.0, graph["lambda_default"])
        self.assertGreaterEqual(len(graph["nodes"]), 60)
        self.assertGreaterEqual(graph["verified_edge_count"], 1)
        self.assertIn("估算", graph["simulation_notice"])

    def test_every_edge_endpoint_exists_and_positive(self):
        raw = json.loads((BASE_DIR / DEFAULT_GRAPH_FILE).read_text(encoding="utf-8"))
        names = {node["name"] for node in raw["nodes"]}
        for edge in raw["edges"]:
            self.assertIn(edge["a"], names)
            self.assertIn(edge["b"], names)
            self.assertGreater(edge["distance_m"], 0)
            self.assertIn(edge["distance_basis"], {"估算：按公开资料记载的相对方位与校园平面尺度推算，误差约 ±40%，非实测", "地图路径规划"})
        self.assertEqual(len(raw["edges"]), raw["edge_count"])
        self.assertEqual(len(raw["nodes"]), raw["node_count"])
        self.assertEqual(sum(1 for edge in raw["edges"] if edge["distance_verified"]), raw["verified_edge_count"])

    def test_no_cross_campus_edge(self):
        raw = json.loads((BASE_DIR / DEFAULT_GRAPH_FILE).read_text(encoding="utf-8"))
        campus_of = {node["name"]: node["campus"] for node in raw["nodes"]}
        for edge in raw["edges"]:
            self.assertEqual(campus_of[edge["a"]], campus_of[edge["b"]], msg=f"{edge['a']}—{edge['b']} 跨校区连边")

    def test_verified_distance_edge(self):
        """四方楼—启明楼是唯一经地图路径核实距离的边。"""
        result = shortest_path("四方楼", "启明楼", "丽湖校区")
        self.assertEqual(520.0, result["distance_m"])
        self.assertTrue(all(edge["distance_verified"] for edge in result["edges"]))
        self.assertEqual(1.0, result["verified_ratio"])
        self.assertFalse(result["estimated"])

    def test_estimated_distance_is_labelled(self):
        result = shortest_path("汇文楼", "汇典楼", "粤海校区")
        self.assertTrue(result["available"])
        self.assertTrue(result["estimated"])
        self.assertEqual(0.0, result["verified_ratio"])
        self.assertIn("0 段距离经公开资料核实", result["reason"])
        raw = json.loads((BASE_DIR / DEFAULT_GRAPH_FILE).read_text(encoding="utf-8"))
        edge = next(item for item in raw["edges"] if {item["a"], item["b"]} == {"汇文楼", "汇典楼"})
        self.assertFalse(edge["distance_verified"])
        self.assertIn("估算", edge["distance_basis"])

    def test_cross_campus_is_zero_and_reasoned(self):
        result = location_similarity("汇典楼", "启明楼", "粤海校区", "丽湖校区")
        self.assertEqual("cross_campus", result["status"])
        self.assertEqual(0.0, result["similarity"])
        self.assertFalse(result["available"])
        self.assertIn("跨校区", result["reason"])
        # 同名简称跨校区同样记 0
        same_name = location_similarity("图书馆", "图书馆", "粤海校区", "丽湖校区")
        self.assertEqual(0.0, same_name["similarity"])

    def test_strict_mode_rejects_estimated_distance(self):
        """仅采信核实距离时，含估算边的路径必须回退，而不是给一个假精确的相似度。"""
        strict = location_similarity("汇文楼", "汇典楼", "粤海校区", "粤海校区", require_verified=True)
        self.assertEqual("unverified_distance", strict["status"])
        self.assertFalse(strict["available"])
        self.assertIsNone(strict["similarity"])
        self.assertIn("回退地点层级规则", strict["reason"])
        # 有核实距离的区间在严格模式下仍然可用
        verified = location_similarity("四方楼", "启明楼", "丽湖校区", "丽湖校区", require_verified=True)
        self.assertTrue(verified["available"])
        self.assertAlmostEqual(round(math.exp(-520 / 300), 4), verified["similarity"], places=4)

    def test_isolated_building_unreachable(self):
        result = shortest_path("致信楼", "汇典楼", "粤海校区")
        self.assertEqual("unreachable", result["status"])
        self.assertIsNone(result["similarity"])
        self.assertIn("不存在通路", result["reason"])


class MatchItemsIntegrationTests(unittest.TestCase):
    """地点维度接入：同一建筑 1.0、邻近建筑按距离衰减、无路径回退层级规则。"""

    def _pair(self, lost_place: str, found_place: str, campus: str = "粤海校区", found_campus: str = ""):
        base = {
            "id": "L900001", "type": "lost", "status": "open",
            "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "Apple",
            "event_time": "2026-11-25T14:30:00+08:00", "description": "模拟黑色iPhone手机",
            "location": {"campus": campus, "place": lost_place},
        }
        found = dict(base, id="F900001", type="found", event_time="2026-11-25T15:10:00+08:00",
                     location={"campus": found_campus or campus, "place": found_place})
        return calculate_match(base, found)

    def test_same_building_is_one(self):
        location = self._pair("图书馆", "北馆")["breakdown"]["location"]
        self.assertAlmostEqual(1.0, location["similarity"], places=4)
        self.assertEqual("spatial_graph", location["building_similarity_source"])
        self.assertAlmostEqual(1.0, location["building_similarity"], places=4)

    def test_nearby_building_partial_and_labelled(self):
        location = self._pair("汇文楼", "汇典楼")["breakdown"]["location"]
        self.assertEqual("spatial_graph", location["building_similarity_source"])
        self.assertAlmostEqual(0.0, location["building_similarity"], places=4)
        self.assertGreater(location["spatial_similarity"], 0.0)
        self.assertLess(location["spatial_similarity"], 1.0)
        self.assertGreater(location["similarity"], 0.0)
        self.assertLess(location["similarity"], 1.0)
        self.assertTrue(location["spatial_estimated"])
        self.assertEqual(350.0, location["spatial_distance_m"])

    def test_farther_building_scores_lower(self):
        near = self._pair("汇典楼", "汇智楼")["breakdown"]["location"]["spatial_similarity"]
        far = self._pair("汇典楼", "听山餐厅")["breakdown"]["location"]["spatial_similarity"]
        self.assertGreater(near, far)

    def test_unknown_place_falls_back_to_hierarchy(self):
        location = self._pair("食堂", "汇典楼")["breakdown"]["location"]
        self.assertEqual("hierarchy", location["building_similarity_source"])
        self.assertIsNone(location["spatial_similarity"])
        self.assertIsNone(location["spatial_distance_m"])
        self.assertAlmostEqual(0.0, location["building_similarity"], places=4)
        self.assertGreater(location["similarity"], 0.0)  # 校区/区域仍然计分

    def test_cross_campus_location_zero(self):
        location = self._pair("汇典楼", "启明楼", "粤海校区", "丽湖校区")["breakdown"]["location"]
        self.assertAlmostEqual(0.0, location["similarity"], places=4)

    def test_location_reason_mentions_distance_and_estimate(self):
        result = self._pair("汇文楼", "汇典楼")
        text = " ".join(result["match_reasons"])
        self.assertIn("地点相近", text)
        self.assertIn("350", text)
        self.assertIn("估算距离", text)


class CliTests(unittest.TestCase):
    """命令行入口可用。"""

    def _run(self, payload: dict) -> dict:
        completed = subprocess.run(
            [sys.executable, str(BASE_DIR / "scripts" / "campus_location.py"), "--input", json.dumps(payload, ensure_ascii=False)],
            capture_output=True, text=True, encoding="utf-8", cwd=str(BASE_DIR), check=False,
        )
        self.assertEqual(0, completed.returncode, msg=completed.stderr)
        return json.loads(completed.stdout)

    def test_path_and_similarity_cli(self):
        path = self._run({"action": "path", "from": "四方楼", "to": "启明楼", "campus": "丽湖校区"})
        self.assertTrue(path["available"])
        self.assertEqual(520.0, path["distance_m"])
        similarity = self._run({"action": "similarity", "place_a": "汇文楼", "place_b": "汇典楼", "campus": "粤海校区"})
        self.assertAlmostEqual(round(math.exp(-350 / 300), 4), similarity["similarity"], places=4)

    def test_invalid_action(self):
        completed = subprocess.run(
            [sys.executable, str(BASE_DIR / "scripts" / "campus_location.py"), "--input", '{"action":"nope"}'],
            capture_output=True, text=True, encoding="utf-8", cwd=str(BASE_DIR), check=False,
        )
        self.assertEqual(1, completed.returncode)
        self.assertEqual("invalid_action", json.loads(completed.stdout)["error"]["code"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
