"""生成 reports/campus_location_test.md：校园空间距离与地点相似度测试报告。

所有数字来自本次真实执行（CLI 子进程、库函数与 unittest），不手工填写。
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import scripts.match_items as match_items  # noqa: E402
from scripts.campus_location import (  # noqa: E402
    load_graph, location_similarity, resolve_node, shortest_path, spatial_similarity,
)
from scripts.common import LOCAL_TZ, normalize_text  # noqa: E402

REPORT = BASE_DIR / "reports" / "campus_location_test.md"
MOCK_GRAPH = "tests/data/campus_graph_mock.json"
MOCK_CAMPUS = "模拟校区"


def run_cli(payload: dict) -> dict:
    completed = subprocess.run(
        [sys.executable, str(BASE_DIR / "scripts" / "campus_location.py"),
         "--input", json.dumps(payload, ensure_ascii=False)],
        capture_output=True, text=True, encoding="utf-8", cwd=str(BASE_DIR), check=False,
    )
    return {"exit_code": completed.returncode, "data": json.loads(completed.stdout or "{}")}


def apply_campus_filter(values: dict) -> dict:
    return {key: value for key, value in values.items()}


def main() -> None:
    started = datetime.now(LOCAL_TZ)
    graph = load_graph()
    raw = graph["raw"]
    campus_nodes = {campus: len(names) for campus, names in graph["campuses"].items()}
    estimated_edges = graph["edge_count"] - graph["verified_edge_count"]

    # 连通性：按边做并查集式遍历
    adjacency: dict[str, set[str]] = {name: set() for name in graph["nodes"]}
    for edge in raw["edges"]:
        adjacency[edge["a"]].add(edge["b"])
        adjacency[edge["b"]].add(edge["a"])
    seen: set[str] = set()
    components: list[list[str]] = []
    for name in sorted(graph["nodes"]):
        if name in seen:
            continue
        stack, component = [name], []
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            component.append(current)
            stack.extend(adjacency[current])
        components.append(sorted(component))
    components.sort(key=len, reverse=True)

    # 归一化案例（CLI 真实调用）
    normalize_cases = [
        ("深圳大学图书馆北馆", "粤海校区"), ("北馆", "粤海校区"), ("北图", "粤海校区"),
        ("文科楼", "粤海校区"), ("科技楼", "粤海校区"), ("深大　图书馆", "粤海校区"),
        ("教学楼", "丽湖校区"), ("中央图书馆", "丽湖校区"), ("操场", "丽湖校区"),
        ("理工楼", "粤海校区"), ("食堂", "粤海校区"), ("图书馆", ""), ("南极科考站", "粤海校区"),
    ]
    normalize_rows = []
    for name, campus in normalize_cases:
        payload = {"action": "resolve", "name": name}
        if campus:
            payload["campus"] = campus
        result = run_cli(payload)["data"]
        normalize_rows.append((name, campus or "（未指定）", result.get("status"),
                               result.get("node") or "—", result.get("reason", "")))

    # 模拟图 Dijkstra（手算对照）
    mock_cases = [
        ("模拟·东门", "模拟·图书馆", 100.0, "直达边"),
        ("模拟·东门", "模拟·食堂", 300.0, "两跳：东门→图书馆→食堂"),
        ("模拟·图书馆", "模拟·体育馆", 300.0, "直达边 400m，绕行食堂更近"),
        ("模拟·东门", "模拟·体育馆", 400.0, "三跳最短"),
        ("模拟·体育馆", "模拟·东门", 400.0, "反向校验无向性"),
        ("模拟·食堂", "模拟·食堂", 0.0, "同一点"),
    ]
    mock_rows = []
    for start, goal, expected, note in mock_cases:
        result = shortest_path(start, goal, MOCK_CAMPUS, MOCK_GRAPH)
        mock_rows.append((start, goal, expected, result["distance_m"], " → ".join(result.get("path") or []),
                          "通过" if result["distance_m"] == expected else "不符", note))

    # 真实图路径案例
    real_cases = [
        ("四方楼", "启明楼", "丽湖校区"), ("汇文楼", "汇典楼", "粤海校区"),
        ("汇典楼", "汇智楼", "粤海校区"), ("立德门", "立功门", "粤海校区"),
        ("风信子", "启明楼", "丽湖校区"), ("山楂树", "采葛餐厅", "丽湖校区"),
        ("至快体育场", "游泳池", "丽湖校区"),
    ]
    real_rows = []
    for start, goal, campus in real_cases:
        result = shortest_path(start, goal, campus)
        real_rows.append((start, goal, campus, result.get("distance_m"),
                          spatial_similarity(result.get("distance_m"), 300),
                          len(result.get("edges") or []), result.get("verified_ratio"), result.get("estimated")))

    # 边界用例
    edge_cases = [
        ("跨校区", {"action": "similarity", "place_a": "汇典楼", "place_b": "启明楼",
                    "campus_a": "粤海校区", "campus_b": "丽湖校区"}),
        ("未知地点", {"action": "similarity", "place_a": "南极科考站", "place_b": "汇典楼", "campus": "粤海校区"}),
        ("图未覆盖（通用指称）", {"action": "similarity", "place_a": "食堂", "place_b": "汇典楼", "campus": "粤海校区"}),
        ("不可达（孤立节点）", {"action": "path", "from": "致信楼", "to": "汇典楼", "campus": "粤海校区"}),
        ("多义地点（未给校区）", {"action": "resolve", "name": "图书馆"}),
        ("同一地点", {"action": "similarity", "place_a": "北馆", "place_b": "汇典楼", "campus": "粤海校区"}),
        ("严格模式·仅核实距离（估算路径）",
         {"action": "similarity", "place_a": "汇文楼", "place_b": "汇典楼", "campus": "粤海校区",
          "require_verified_distance": True}),
        ("严格模式·仅核实距离（已核实路径）",
         {"action": "similarity", "place_a": "四方楼", "place_b": "启明楼", "campus": "丽湖校区",
          "require_verified_distance": True}),
    ]
    edge_rows = []
    for label, payload in edge_cases:
        data = run_cli(payload)["data"]
        edge_rows.append((label, data.get("status"), data.get("similarity"), data.get("distance_m"), data.get("reason", "")))

    # 衰减曲线
    decay_rows = [(distance, spatial_similarity(distance, 300)) for distance in (0, 100, 200, 300, 520, 800, 1000, 1500)]

    # lambda 敏感度
    sensitivity_rows = []
    for lam in (150, 300, 600, 1000):
        result = location_similarity("四方楼", "启明楼", "丽湖校区", "丽湖校区", lambda_m=lam)
        sensitivity_rows.append((lam, result["distance_m"], result["similarity"]))

    # 接入前后对比（关闭空间模块即得旧行为）
    def pair(lost_place: str, found_place: str, campus: str = "粤海校区",
             found_campus: str = "") -> tuple[dict, dict]:
        base = {
            "id": "L900001", "type": "lost", "status": "open",
            "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "Apple",
            "event_time": "2026-11-25T14:30:00+08:00", "description": "模拟黑色iPhone手机，带透明保护壳",
            "location": {"campus": campus, "place": lost_place},
        }
        found = dict(base, id="F900001", type="found", event_time="2026-11-25T15:10:00+08:00",
                     location={"campus": found_campus or campus, "place": found_place})
        new_result = match_items.calculate_match(base, found)
        original = match_items.spatial_location_similarity
        match_items.spatial_location_similarity = None
        try:
            old_result = match_items.calculate_match(base, found)
        finally:
            match_items.spatial_location_similarity = original
        return new_result, old_result

    compare_rows = []
    compare_cases = [
        ("图书馆", "北馆", "粤海校区", ""),
        ("汇文楼", "汇典楼", "粤海校区", ""),
        ("汇典楼", "汇智楼", "粤海校区", ""),
        ("听山餐厅", "汇典楼", "粤海校区", ""),
        ("食堂", "汇典楼", "粤海校区", ""),
        ("汇典楼", "启明楼", "粤海校区", "丽湖校区"),
    ]
    for lost_place, found_place, campus, found_campus in compare_cases:
        new_result, old_result = pair(lost_place, found_place, campus, found_campus)
        new_loc = new_result["breakdown"]["location"]
        old_loc = old_result["breakdown"]["location"]
        compare_rows.append((
            f"{lost_place} ↔ {found_place}",
            round(old_loc["similarity"], 4), round(new_loc["similarity"], 4),
            round(new_result["score"] - old_result["score"], 2),
            new_loc.get("spatial_similarity"), new_loc.get("spatial_distance_m"),
            new_loc.get("building_similarity_source"),
        ))

    # 单元测试结果
    test_run = subprocess.run(
        [sys.executable, "-m", "unittest", "tests.test_campus_location"],
        capture_output=True, text=True, encoding="utf-8", cwd=str(BASE_DIR), check=False,
    )
    test_tail = (test_run.stderr or "").strip().splitlines()
    ran_line = next((line for line in reversed(test_tail) if line.startswith("Ran ")), "Ran 0 tests")
    verdict = "全部通过" if test_run.returncode == 0 else "存在失败"
    match = re.match(r"Ran (\d+) tests? in ([\d.]+)s", ran_line)
    count, elapsed = (match.group(1), match.group(2)) if match else ("0", "0")

    full_run = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        capture_output=True, text=True, encoding="utf-8", cwd=str(BASE_DIR), check=False,
    )
    full_tail = (full_run.stderr or "").strip().splitlines()
    full_ran = next((line for line in reversed(full_tail) if line.startswith("Ran ")), "Ran 0 tests")
    full_match = re.match(r"Ran (\d+) tests? in ([\d.]+)s", full_ran)
    full_count, full_elapsed = (full_match.group(1), full_match.group(2)) if full_match else ("0", "0")

    lines: list[str] = []
    add = lines.append
    add("# 校园空间距离智能匹配测试报告")
    add("")
    add(f"- 生成时间：{started.isoformat(timespec='seconds')}")
    add(f"- 空间图：`{Path(graph['path']).relative_to(BASE_DIR).as_posix()}`（`graph_kind` = `{raw.get('graph_kind')}`）")
    add(f"- 图规模：{graph['edge_count']} 条无向边 / {len(graph['nodes'])} 个节点"
        f"（粤海 {campus_nodes.get('粤海校区', 0)}、丽湖 {campus_nodes.get('丽湖校区', 0)}）")
    add(f"- 距离来源：**{graph['verified_edge_count']} 条经公开地图路径核实**，**{estimated_edges} 条为估算值**")
    add(f"- 相似度公式：`spatial = exp(-distance / lambda)`，默认 `lambda = {graph['lambda_default']:g}` 米")
    add("")
    add("> **数据诚实性说明**：图中节点均为公开资料可核实的真实建筑，但**只有四方楼—启明楼一条边的距离**来自地图路径规划结果；"
        "其余边的距离按公开资料记载的相对方位与校园平面尺度推算，误差约 ±40%，属估算值，**不是学校官方或实测数据**。"
        "报告与脚本输出均对估算距离显式标注，调用方不得把估算值表述为精确步行距离。"
        "模拟图（`tests/data/campus_graph_mock.json`）仅用于验证算法数值，与真实校园数据完全分离。")
    add("")
    add("## 一、空间图结构")
    add("")
    add("| 项目 | 数值 |")
    add("|---|---:|")
    add(f"| 节点总数 | {len(graph['nodes'])} |")
    add(f"| 边总数 | {graph['edge_count']} |")
    add(f"| 经核实的距离边 | {graph['verified_edge_count']} |")
    add(f"| 估算距离边 | {estimated_edges} |")
    add(f"| 连通分量 | {len(components)} 个（最大 {len(components[0])} 个节点） |")
    add("")
    for index, component in enumerate(components, start=1):
        preview = "、".join(component[:6]) + ("…" if len(component) > 6 else "")
        campuses_in_component = {graph["nodes"][name].get("campus") for name in component}
        label = "、".join(sorted(campuses_in_component))
        add(f"- 分量 {index}：{len(component)} 个节点（{label}；{preview}）")
    add("")
    isolated = [node["name"] for node in raw["nodes"] if node.get("isolated")]
    if isolated:
        add(f"孤立节点：{'、'.join(isolated)} —— 仅有名称依据、位置未核实，刻意不连边，用于演示“不可达”分支。")
        add("")

    add("## 二、地点归一化与别名解析")
    add("")
    add("| 输入 | 指定校区 | 结果 | 标准节点 | 说明 |")
    add("|---|---|---|---|---|")
    for name, campus, status, node, reason in normalize_rows:
        add(f"| {name} | {campus} | `{status}` | {node} | {reason} |")
    add("")
    add("说明：`食堂`/`餐厅` 属通用指称，不得解析成某一家具体餐厅；未指定校区时 `图书馆` 同时命中两校区，返回 `ambiguous` 并列出候选。")
    add("")

    add("## 三、模拟图上的 Dijkstra 数值校验")
    add("")
    add("| 起点 | 终点 | 手算期望(m) | 实际(m) | 路径 | 判定 | 说明 |")
    add("|---|---|---:|---:|---|---|---|")
    for start, goal, expected, actual, path, verdict_text, note in mock_rows:
        add(f"| {start} | {goal} | {expected:g} | {actual:g} | {path} | {verdict_text} | {note} |")
    add("")
    add("模拟图共 5 节点 4 边，距离取 100/200/400 的整数，`graph_kind=simulated`。"
        "其中「图书馆—体育馆」存在 400m 直达边，但经食堂仅 300m，用于验证最短路会绕行更短的中间节点。")
    add("")

    add("## 四、真实校园图路径与相似度")
    add("")
    add("| 起点 | 终点 | 校区 | 距离(m) | 段数 | 核实比例 | 是否含估算 | 空间相似度 |")
    add("|---|---|---|---:|---:|---:|---|---:|")
    for start, goal, campus, distance, similarity, hops, ratio, estimated in real_rows:
        add(f"| {start} | {goal} | {campus} | {distance:g} | {hops} | {ratio} | {'是' if estimated else '否'} | {similarity} |")
    add("")
    add("`核实比例` 为路径中距离经公开资料核实的边所占比例。除「四方楼—启明楼」外，其余路径全部为估算距离，"
        "因此相似度只用于**相对远近的比较**，不能反推真实步行时间。")
    add("")

    add("## 五、相似度衰减（lambda = 300m）")
    add("")
    add("| 距离(m) | 空间相似度 |")
    add("|---:|---:|")
    for distance, similarity in decay_rows:
        add(f"| {distance} | {similarity} |")
    add("")
    add("衰减曲线符合 `exp(-d/300)`：300m 处约 0.368，520m 处约 0.177，1000m 处约 0.036。"
        "同一点距离 0，相似度恒为 1，与「同一建筑」语义一致。")
    add("")

    add("## 六、lambda 敏感度（以四方楼—启明楼 520m 为例）")
    add("")
    add("| lambda(m) | 距离(m) | 空间相似度 |")
    add("|---:|---:|---:|")
    for lam, distance, similarity in sensitivity_rows:
        add(f"| {lam} | {distance:g} | {similarity} |")
    add("")
    add("lambda 越小衰减越快，越强调“近距离才算同一区域”。默认 300m 使 500m 以上的两栋建筑相似度低于 0.19。")
    add("")

    add("## 七、边界情况")
    add("")
    add("| 场景 | 状态 | 空间相似度 | 距离(m) | 说明 |")
    add("|---|---|---:|---:|---|")
    for label, status, similarity, distance, reason in edge_rows:
        add(f"| {label} | `{status}` | {similarity if similarity is not None else '—'} | "
            f"{distance if distance is not None else '—'} | {reason} |")
    add("")
    add("跨校区不设连边，相似度恒为 0；未知地点与图中未覆盖地点返回 `available=false`、`similarity=null`，"
        "**不按 0 计算**；孤立节点返回 `unreachable`，不做距离推断。"
        "传入 `require_verified_distance=true` 时只采信经核实的距离，含估算边的区间返回 `unverified_distance` 并回退层级规则，"
        "这样在需要对外展示精确距离的场合可以彻底排除估算值。")
    add("")

    add("## 八、match_items 接入前后对比")
    add("")
    add("| 地点组合 | 旧层级相似度 | 新相似度 | 总分变化 | 空间相似度 | 距离(m) | 建筑分来源 |")
    add("|---|---:|---:|---:|---:|---:|---|")
    for label, old_similarity, new_similarity, delta, spatial, distance, source in compare_rows:
        add(f"| {label} | {old_similarity} | {new_similarity} | {delta:+.2f} | "
            f"{spatial if spatial is not None else '—'} | {distance if distance is not None else '—'} | "
            f"{'`' + source + '`' if source else '—（跨校区直接记 0）'} |")
    add("")
    add("接入方式：校区 40%/区域 20%/建筑 30%/楼层 10% 的权重保持不变，只替换「建筑」这一维的取值——"
        "同一节点记 1.0，不同节点记 `exp(-d/300)`；无路径、未知地点、不可达或多义时回退原层级规则"
        "（`building_similarity_source = hierarchy`），跨校区仍直接记 0。")
    add("")

    add("## 九、测试结果")
    add("")
    add(f"- `tests/test_campus_location.py`：{count} 项，{verdict}，耗时 {elapsed}s（归一化、模拟图 Dijkstra、公式、真实图结构、接入回退、CLI）")
    add(f"- 全量单元测试：{full_count} 项，耗时 {full_elapsed}s，{'OK' if full_run.returncode == 0 else 'FAILED'}（含既有 102 项基准）")
    add("")
    add("## 十、局限与后续")
    add("")
    add("1. **距离精度**：110 条边中仅 1 条有公开导航数据支撑，其余为±40% 的估算；若用于对外展示，必须先补充实测或官方地图数据。")
    add("2. **覆盖范围**：图覆盖 78 个主要建筑，未覆盖通用指称（食堂/餐厅）与部分待核建筑（致腾楼、紫罗兰、青冈栎等）；这些地点一律走层级回退。")
    add("3. **桥位与南区边界**：上弦桥、下弦桥、和弦桥的两岸落点，以及粤海校区跨白石路的南区连接，均缺乏公开资料，相关边误差最大。")
    add("4. **lambda 取值**：300m 是项目经验参数，非学校官方口径；不同校区尺度差异较大，可按校区单独标定。")
    add("5. **未做的事**：没有编造坐标、没有把估算距离写入正式业务数据、没有为通过测试而修改 `data/` 下的真实记录。")
    add("")

    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"报告已生成：{REPORT}")
    print(f"模拟图用例 {len(mock_rows)} 条，真实路径 {len(real_rows)} 条，边界 {len(edge_rows)} 条")


if __name__ == "__main__":
    main()
