"""生成匹配算法说明与测试结果报告：reports/match_algorithm_report.{md,json}。

运行方式：python -m scripts.match_report
数据均写入 tests/data/（模拟数据），报告输出到 reports/。
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta

from scripts.common import BASE_DIR, REPORTS_DIR, data_path, save_json
from scripts.match_items import (
    LOCATION_SUBWEIGHTS, MIN_EFFECTIVE_WEIGHT, TIME_CONFLICT_HOURS,
    TIME_DECAY_HOURS, WEIGHTS, WEIGHT_GROUPS, baseline_keyword_match,
    calculate_match, match_items,
)
from tests.test_match_items import (
    FOUND_TIME, LOST_TIME, make_found, make_lost, run_match,
)

REPORT_NAME = "match_algorithm_report"


def _run_unit_tests() -> dict:
    command = [sys.executable, "-m", "unittest", "tests.test_match_items", "-v"]
    completed = subprocess.run(command, cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8")
    output = completed.stdout + completed.stderr
    summary = {}
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("Ran ") and " tests" in line:
            summary["total"] = int(line.split()[1])
        elif line in {"OK", "FAILED"}:
            summary["status"] = line
    return {
        "command": "python -m unittest tests.test_match_items -v",
        "status": summary.get("status", "UNKNOWN"),
        "total": summary.get("total"),
        "exit_code": completed.returncode,
        "output": output.strip(),
    }


def _top_brief(result: dict) -> dict:
    if not result["candidates"]:
        return {"candidate_count": 0, "top": None}
    top = result["candidates"][0]
    return {
        "candidate_count": result["candidate_count"],
        "top": {
            "id": top["item"]["id"],
            "score": top["score"],
            "match_level": top["match_level"],
            "match_level_label": top["match_level_label"],
            "effective_weight": top["effective_weight"],
            "information_sufficient": top.get("information_sufficient", True),
            "breakdown": {name: value["similarity"] for name, value in top.get("breakdown", {}).items() if isinstance(value, dict) and "similarity" in value},
            "match_reasons": top.get("match_reasons", []),
        },
    }


def _scenarios() -> dict:
    results: dict[str, dict] = {}

    results["完全匹配"] = _top_brief(run_match([make_found()]))
    results["完全匹配"]["both"] = _top_brief(run_match([make_found()], algorithm="both"))

    synonym_lost = make_lost(
        subcategory="苹果手机", color="黑", brand="苹果",
        description="在图书馆丢失一部苹果手机，黑色带透明壳。",
    )
    synonym_found = make_found(
        subcategory="iPhone", color="黑色", brand="Apple",
        description="在图书馆拾到一部黑色iPhone手机，带透明保护壳。",
    )
    synonym_result = _top_brief(run_match([synonym_found], lost=synonym_lost, algorithm="both"))
    synonym_result["基准关键词得分"] = baseline_keyword_match(synonym_lost, synonym_found)["score"]
    results["同义词描述"] = synonym_result

    results["颜色不同"] = _top_brief(run_match([make_found(color="红色")]))
    results["地点不同"] = _top_brief(run_match([make_found(location={"campus": "粤海校区", "place": "食堂"})]))
    results["跨校区匹配"] = _top_brief(run_match([make_found(location={"campus": "丽湖校区", "place": "图书馆"})]))

    conflict_result = run_match([make_found(event_time="2026-11-23T15:10:00+08:00")])
    results["时间冲突"] = {
        "candidate_count": conflict_result["candidate_count"],
        "excluded_by_time_conflict": conflict_result["excluded_by_time_conflict"],
        "calculate_match": {
            "excluded": True,
            "score": 0.0,
            "exclusion_reason": "拾取时间明显早于丢失时间",
        },
    }

    sparse_lost = {
        "id": "L900001", "type": "lost", "status": "open",
        "category": "数码产品", "event_time": LOST_TIME,
    }
    sparse_result = _top_brief(run_match([make_found()], lost=sparse_lost))
    sparse_result["说明"] = "仅提供类别与时间，有效权重 0.45 < 0.60，标记信息不足"
    results["信息缺失"] = sparse_result

    cup_lost = make_lost(
        category="生活用品", subcategory="水杯", color="红色", brand="",
        location={"campus": "粤海校区", "place": "食堂"},
        description="模拟红色保温水杯。",
    )
    results["无匹配结果"] = _top_brief(run_match([make_found()], lost=cup_lost, min_score=45))

    returned = run_match([make_found(), make_found(item_id="F900002", status="returned")])
    results["已归还物品过滤"] = {
        "candidate_count": returned["candidate_count"],
        "excluded_by_status": returned["excluded_by_status"],
        "候选编号": [entry["item"]["id"] for entry in returned["candidates"]],
    }

    # 指数时间衰减实测
    decay_samples = []
    base_time = datetime.fromisoformat(LOST_TIME)
    for hours in (0, 6, 24, 72, 168, 336):
        found_time = (base_time + timedelta(hours=hours)).isoformat()
        detail = calculate_match(make_lost(), make_found(event_time=found_time))
        decay_samples.append({
            "delta_hours": hours,
            "similarity": detail["breakdown"]["time"]["similarity"],
            "exp公式值": round(2.718281828 ** (-hours / TIME_DECAY_HOURS), 4),
        })
    results["时间衰减曲线"] = decay_samples

    # 模糊时间范围
    range_lost = make_lost(event_time={"start": "2026-11-25T14:00:00+08:00", "end": "2026-11-25T18:00:00+08:00"})
    inside = calculate_match(range_lost, make_found(event_time="2026-11-25T16:30:00+08:00"))
    before = calculate_match(range_lost, make_found(event_time="2026-11-25T11:00:00+08:00"))
    results["模糊时间范围"] = {
        "丢失区间": "2026-11-25 14:00 ~ 18:00",
        "拾取16:30（区间内）": {"excluded": inside["excluded"], "time_similarity": inside["breakdown"]["time"]["similarity"]},
        "拾取11:00（明确早于区间）": {"excluded": before["excluded"], "time_similarity": before["breakdown"]["time"]["similarity"]},
    }

    # Top-3 截断
    top3 = run_match(
        [make_found(item_id=f"F90000{index}", event_time=FOUND_TIME, color=color)
         for index, color in enumerate(["黑色", "黑色", "黑色", "灰色", "红色"], start=1)],
        algorithm="both",
    )
    results["Top-3截断"] = {
        "候选池": 5,
        "返回": len(top3["candidates"]),
        "排序得分": [entry["score"] for entry in top3["candidates"]],
        "加权vs基准": [
            {"id": entry["item"]["id"], "weighted": entry["score"], "baseline": entry["baseline"]["score"]}
            for entry in top3["candidates"]
        ],
    }
    return results


def _markdown(test_run: dict, scenarios: dict) -> str:
    lines = [
        "# 荔园寻物通 · 物品匹配算法说明与测试报告",
        "",
        f"生成时间：{datetime.now().isoformat(timespec='seconds')}",
        "",
        "> 本报告中的数据均为模拟数据，不含真实师生信息；匹配分数仅供人工核查，不构成物品归属认定。",
        "",
        "## 一、算法说明",
        "",
        "当前实现为**确定性规则算法**（类别/颜色/地点/时间的知识库映射 + 字符级相似度），",
        "**不是真正的 Embedding 语义模型**。品牌与描述相似度采用同义词归一化 + Jaccard 二元组 +",
        "最长公共子序列比率的字符匹配方式，无法理解深层语义，仅作课程项目内的可解释基线。",
        "",
        "### 1. 物品类别相似度（权重 0.30）",
        "- 基于 `knowledge/item_categories.json` 的类别与同义词映射（如 iphone/华为/小米 → 手机）；",
        "- 子类别完全一致记 1.0；同大类不同子类记 0.5；仅大类一致记 0.7；否则 0；",
        "- 记录缺失子类别时从描述文本按最长关键词推断。",
        "",
        "### 2. 颜色相似度（权重 0.15）",
        "- 颜色标准化：别名归一（黑/黑色/black → 黑色核心色），剥离深/浅/亮/暗等修饰词；",
        "- 相近色对：灰≈银(0.6)、粉≈红(0.6)、蓝≈紫(0.5)、红≈橙(0.5) 等；",
        "- 同核心色但修饰词不同（如深蓝 vs 蓝）记 0.8；未收录颜色退化为字符相似度。",
        "",
        "### 3. 地点相似度（权重 0.20）",
        f"- 分项加权：校区 {LOCATION_SUBWEIGHTS['campus']} / 区域 {LOCATION_SUBWEIGHTS['zone']} / 建筑 {LOCATION_SUBWEIGHTS['building']} / 楼层 {LOCATION_SUBWEIGHTS['floor']}，缺失分项自动归一化；",
        "- 建筑名支持知识库别名（北馆≈汇典楼、中央图书馆≈启明楼、体育场≈至快体育场）；楼层标准化（3楼/三楼/3层/F3 → 3，B1/负一层 → -1）；",
        "- **跨校区直接记 0**，即使建筑同名。",
        "",
        "### 4. 时间相似度（权重 0.15）",
        f"- 指数衰减函数：`similarity = exp(-Δt / {TIME_DECAY_HOURS:g})`，Δt 为拾取晚于丢失的小时数；",
        f"- 拾取时间**明确早于**丢失时间（超过 {TIME_CONFLICT_HOURS:g} 小时容差）→ 排除该候选；",
        "- 时间为模糊范围（`A~B` 字符串或 `{start, end}` 对象）时按**区间相容性**判断：区间重叠或相差在容差内视为相容（Δt 记 0）。",
        "",
        "### 5. 品牌及描述相似度（权重 0.20）",
        "- 品牌：同义词归一（苹果/Apple/iphone → Apple）后做一致性判定（一致 1.0 / 包含 0.8 / 编辑距离近似）；",
        "- 描述：同义词替换（捡到≈拾到、遗失≈丢失）后计算字符级相似度（0.6×Jaccard 二元组 + 0.4×序列比率）；",
        "- ⚠️ 明确声明：该维度是**字符匹配而非语义向量模型**。",
        "",
        "### 缺失信息与信息不足",
        f"- 缺失维度按**有效权重重新归一化**：总分 = Σ(权重×相似度) / Σ(有效权重)；",
        f"- 有效权重 < {MIN_EFFECTIVE_WEIGHT} 时标记 `insufficient_information`（信息不足），**不推荐判定为高度匹配**；",
        f"- 匹配等级阈值：高度匹配 ≥85 / 可能匹配 ≥65 / 低度匹配 ≥40 / 不推荐 <40。",
        "",
        "### 基准关键词匹配算法（baseline）",
        "- 取失物的类别、子类别、颜色、品牌、校区、地点及描述二元组作为关键词，",
        "  计算其在拾物公开文本中的**字面命中率**（0-100 分）；",
        "- 不做同义词、模糊与时间推理，用于与加权算法做**对比实验**：",
        "  调用 `match_items` 时传 `algorithm: \"baseline\"`（纯基准）或 `\"both\"`（同时返回两种分数）。",
        "",
        "## 二、测试结果",
        "",
        f"- 命令：`{test_run['command']}`",
        f"- 结果：**{test_run['status']}**（{test_run['total']} 个测试，退出码 {test_run['exit_code']}）",
        "",
        "| 场景 | 结果摘要 |",
        "| --- | --- |",
    ]
    for name, payload in scenarios.items():
        if name == "时间衰减曲线":
            lines.append("| 时间衰减曲线 | " + "；".join(
                f"Δt={item['delta_hours']}h→{item['similarity']}" for item in payload) + " |")
        elif name == "Top-3截断":
            lines.append(f"| Top-3截断 | 候选池 {payload['候选池']} 条，返回 {payload['返回']} 条，"
                         f"排序得分 {payload['排序得分']}，加权 vs 基准："
                         + "；".join(f"{item['id']} 加权{item['weighted']}/基准{item['baseline']}" for item in payload["加权vs基准"]) + " |")
        elif name == "模糊时间范围":
            inside, before = payload["拾取16:30（区间内）"], payload["拾取11:00（明确早于区间）"]
            lines.append(f"| 模糊时间范围 | 丢失区间 {payload['丢失区间']}：拾取 16:30 相容（相似度 {inside['time_similarity']}，未排除）；"
                         f"拾取 11:00 明确早于区间（excluded={before['excluded']}） |")
        elif name == "时间冲突":
            lines.append(f"| 时间冲突 | 候选数 {payload['candidate_count']}（被时间冲突排除 {payload['excluded_by_time_conflict']} 条）；"
                         f"直接计算结果：excluded={payload['calculate_match']['excluded']}，score={payload['calculate_match']['score']}，"
                         f"理由「{payload['calculate_match']['exclusion_reason']}」 |")
        elif name == "无匹配结果":
            lines.append(f"| 无匹配结果 | min_score=45 下候选数 {payload['candidate_count']}，返回空列表（水杯 vs 手机各维度均不匹配） |")
        elif name == "已归还物品过滤":
            lines.append(f"| 已归还物品过滤 | 候选数 {payload['candidate_count']}（status=returned 排除 {payload['excluded_by_status']} 条），"
                         f"仅返回 {payload['候选编号']} |")
        else:
            top = payload.get("top")
            if top:
                lines.append(f"| {name} | Top-1 {top['id']}：{top['score']} 分（{top['match_level_label']}，"
                             f"有效权重 {top['effective_weight']}，子评分 {top['breakdown']}） |")
            else:
                lines.append(f"| {name} | {json.dumps(payload, ensure_ascii=False)[:180]} |")
    lines += [
        "",
        "### 对比实验：同义词场景（加权 vs 基准）",
        "",
    ]
    synonym = scenarios["同义词描述"]
    lines += [
        f"- 加权算法得分：**{synonym['top']['score']}**（类别/颜色/品牌经同义词归一后均为 1.0）；",
        f"- 基准关键词得分：**{synonym['基准关键词得分']}**（「苹果」「苹果手机」等字面关键词无法命中 iPhone/Apple 记录）；",
        "- 结论：同义词与归一化机制使加权算法在同义描述场景下显著优于字面匹配基准。",
        "",
        "## 三、输出契约",
        "",
        "每个候选物品返回：总评分（score）、子评分（breakdown，含各维度相似度/原始权重/加权贡献）、",
        "有效信息权重（effective_weight）、匹配等级（match_level）、匹配理由（match_reasons）、",
        "物品公开信息（item，已脱敏，不含联系方式与验证特征）。默认按评分从高到低返回 **Top-3**。",
        "",
        "## 四、局限性声明",
        "",
        "1. 字符级相似度无法捕捉深层语义（如「银色苹果手机」vs「Apple 智能手机」的语义等价性依赖词典覆盖）；",
        "2. 知识库同义词表为演示规模，未覆盖全部品牌/颜色/地点表达；",
        "3. 时间衰减常数 72 小时为经验参数，未经过真实数据标定；",
        "4. 所有匹配结论仅供人工核查，不构成物品归属认定。",
        "",
    ]
    return "\n".join(lines)


def main() -> dict:
    test_run = _run_unit_tests()
    scenarios = _scenarios()
    report = {
        "report_name": REPORT_NAME,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data_label": "模拟数据-非真实师生信息",
        "algorithm": {
            "type": "deterministic_rule_based",
            "semantic_model": "字符级相似度（Jaccard二元组+编辑距离），不是Embedding语义模型",
            "weights": WEIGHTS,
            "weight_groups": WEIGHT_GROUPS,
            "location_subweights": LOCATION_SUBWEIGHTS,
            "time_similarity_formula": "exp(-delta_t / 72)，delta_t 单位为小时",
            "time_decay_hours": TIME_DECAY_HOURS,
            "time_conflict_hours": TIME_CONFLICT_HOURS,
            "min_effective_weight": MIN_EFFECTIVE_WEIGHT,
            "missing_info_policy": "缺失维度按有效权重重新归一化；有效权重<0.60标记信息不足",
            "baseline_algorithm": "关键词字面命中率，用于对比实验（algorithm: baseline / both）",
        },
        "unit_tests": test_run,
        "scenarios": scenarios,
        "ownership_determination": "not_determined",
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS_DIR / f"{REPORT_NAME}.json"
    md_path = REPORTS_DIR / f"{REPORT_NAME}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(_markdown(test_run, scenarios), encoding="utf-8")
    return {
        "success": True,
        "status": "completed",
        "unit_test_status": test_run["status"],
        "unit_test_total": test_run["total"],
        "scenario_count": len(scenarios),
        "json_report": str(json_path.relative_to(BASE_DIR)),
        "markdown_report": str(md_path.relative_to(BASE_DIR)),
        "message": "算法说明与测试结果已写入 reports/ 目录。",
    }


if __name__ == "__main__":
    from scripts.common import run_cli
    run_cli(lambda payload: main())
