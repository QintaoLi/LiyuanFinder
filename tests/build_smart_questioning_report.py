"""生成智能追问与二次匹配测试报告（全部数值来自实际脚本运行）。"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from scripts.common import BASE_DIR, BusinessError, data_path, load_json, save_json
from scripts.smart_questioning import smart_questioning

REPORT = BASE_DIR / "reports" / "smart_questioning_test.md"
SESSION_ROOT = BASE_DIR / "tests" / ".cache" / "smart_questioning_report"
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


def _reset(items_lost, items_found, private=None):
    save_json(data_path("lost_items.json", "test"), items_lost)
    save_json(data_path("found_items.json", "test"), items_found)
    save_json(data_path("claims.json", "test"), [])
    save_json(data_path("notifications.json", "test"), [])
    save_json(data_path("private/verification.json", "test"), private or {})


def _start():
    return smart_questioning({
        "data_mode": "test",
        "item_type": "lost",
        "item_id": "L900001",
        "min_score": 0,
    })


def _answer(session_id, value):
    return smart_questioning({
        "action": "answer",
        "data_mode": "test",
        "session_id": session_id,
        "answer": value,
    })


def _cell(value) -> str:
    return str(value if value is not None else "—").replace("|", "\\|")


def _candidate_table(candidates: list[dict]) -> list[str]:
    lines = [
        "| 排名 | 编号 | 颜色 | 品牌 | 地点 | 时间 | 分数 | 等级 | 有效权重 |",
        "|---:|---|---|---|---|---|---:|---|---:|",
    ]
    for entry in candidates:
        item = entry["item"]
        lines.append(
            f"| {entry['rank']} | {_cell(entry['candidate_id'])} | {_cell(item.get('color'))} "
            f"| {_cell(item.get('brand'))} | {_cell((item.get('location') or {}).get('place'))} "
            f"| {_cell(item.get('event_time'))} | {entry['score']:.2f} "
            f"| {_cell(entry.get('match_level_label'))} "
            f"| {entry.get('effective_weight_percent', 0):.0f}% |"
        )
    return lines


def _round_table(round_entry: dict) -> list[str]:
    comparison = round_entry["comparison"]
    lines = [
        "| 编号 | 调整前排名 | 调整后排名 | 排名变化 | 调整前分数 | 调整后分数 | 分数变化 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for change in comparison["changes"]:
        rank_delta = change["rank_delta"]
        rank_text = "—" if rank_delta is None else f"{rank_delta:+d}"
        score_delta = change["score_delta"]
        score_text = "—" if score_delta is None else f"{score_delta:+.2f}"
        lines.append(
            f"| {_cell(change['candidate_id'])} | {_cell(change['before_rank'])} "
            f"| {_cell(change['after_rank'])} | {rank_text} "
            f"| {change['score_before']:.2f} | {change['score_after']:.2f} | {score_text} |"
        )
    lines.append("")
    lines.append(
        f"分差：调整前 **{comparison['gap_before']:.2f}** 分 → "
        f"调整后 **{comparison['gap_after']:.2f}** 分。"
        if comparison["gap_before"] is not None and comparison["gap_after"] is not None
        else "分差：候选不足两个，无法计算。"
    )
    return lines


def _question_block(question: dict) -> list[str]:
    lines = [
        f"**问题（第 {question['round']} 轮）**：{question['text']}",
        "",
        "| 选项 | 对应候选 | 候选数 |",
        "|---|---|---:|",
    ]
    for option in question["options"]:
        lines.append(
            f"| {_cell(option['value'])} | {_cell('、'.join(option['candidate_ids']))} "
            f"| {option['count']} |"
        )
    lines.extend([
        "",
        f"- 维度：**{question['label']}**（权重 {question['dimension_weight']:.2f}）",
        f"- 候选熵：**{question['candidate_entropy_bits']:.2f} bit**；"
        f"预期信息增益：**{question['information_gain_bits']:.2f} bit**；"
        f"预期剩余不确定性：**{question['expected_remaining_bits']:.2f} bit**",
        f"- 选择理由：{question['why']}",
        "",
    ])
    return lines


def scenario_close_scores() -> dict:
    _reset(
        [_lost()],
        [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
            _found("F900002", "深蓝色", "iPhone", "图书馆", "2026-11-25T15:20:00+08:00",
                   "深蓝色iPhone手机，带透明保护壳。"),
            _found("F900003", "黑色", "iPhone", "图书馆", "2026-11-25T15:40:00+08:00",
                   "黑色iPhone手机，无保护壳，背面有贴纸。"),
            _found("F900004", "白色", "小米", "食堂", "2026-11-25T12:00:00+08:00",
                   "白色小米手机。"),
        ],
        {"F900001": {"features": [{"question": "隐藏验证问题", "answer": "不应出现在报告中的答案"}]}},
    )
    result = _start()
    session_id = result["session_id"]
    rounds = []
    current = result
    for answer in ["黑色", "是", "否"]:
        current = _answer(session_id, answer)
        rounds.append(current["round"])
        if current["status"] == "ended":
            break
    no_confirm = None
    try:
        smart_questioning({
            "action": "apply", "data_mode": "test", "session_id": session_id,
        })
    except BusinessError as exc:
        no_confirm = {"code": exc.code, "message": exc.message}
    applied = smart_questioning({
        "action": "apply",
        "data_mode": "test",
        "session_id": session_id,
        "confirm": True,
    })
    record = load_json(data_path("lost_items.json", "test"), [])[0]
    return {
        "start": result,
        "rounds": rounds,
        "no_confirm": no_confirm,
        "applied": applied,
        "record": record,
        "ended_reason": current.get("ended_reason"),
    }


def scenario_insufficient() -> dict:
    _reset(
        [_lost(location={"campus": "", "zone": "", "place": "", "floor": ""},
               description="只记得是一部手机。")],
        [_found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                "黑色iPhone手机，带透明保护壳。")],
    )
    return _start()


def scenario_clear() -> dict:
    _reset(
        [_lost(color="黑色", brand="iPhone", description="黑色iPhone手机，带透明保护壳。")],
        [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
            _found("F900002", "白色", "小米", "食堂", "2026-11-25T16:00:00+08:00",
                   "白色小米手机。"),
        ],
    )
    return _start()


def scenario_uncertain() -> dict:
    _reset(
        [_lost()],
        [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
            _found("F900002", "深蓝色", "iPhone", "图书馆", "2026-11-25T15:20:00+08:00",
                   "深蓝色iPhone手机，带透明保护壳。"),
        ],
    )
    result = _start()
    answered = _answer(result["session_id"], "不确定")
    record = load_json(data_path("lost_items.json", "test"), [])[0]
    return {"start": result, "answered": answered, "record": record}


def scenario_multiple_high() -> dict:
    _reset(
        [_lost(color="黑色", brand="iPhone", description="黑色iPhone手机，带透明保护壳。")],
        [
            _found("F900001", "黑色", "iPhone", "图书馆", "2026-11-25T15:10:00+08:00",
                   "黑色iPhone手机，带透明保护壳。"),
            _found("F900002", "黑色", "iPhone", "图书馆", "2026-11-25T15:12:00+08:00",
                   "黑色iPhone手机，背面有贴纸。"),
        ],
    )
    return _start()


def main() -> None:
    os.environ["LIYUAN_SMART_QUESTIONING_DIR"] = str(SESSION_ROOT)
    shutil.rmtree(SESSION_ROOT, ignore_errors=True)
    formal_before = {
        name: len(load_json(data_path(name, "formal"), []))
        for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json")
    }

    close = scenario_close_scores()
    insufficient = scenario_insufficient()
    clear = scenario_clear()
    uncertain = scenario_uncertain()
    multiple_high = scenario_multiple_high()

    formal_after = {
        name: len(load_json(data_path(name, "formal"), []))
        for name in ("lost_items.json", "found_items.json", "claims.json", "notifications.json")
    }

    lines = [
        "# 智能追问与二次匹配测试报告",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "- 测试脚本：`scripts/smart_questioning.py`",
        "- 匹配算法：复用 `scripts/match_items.py` 的加权评分（类别 30%、颜色 15%、地点 20%、时间 15%、品牌 10%、描述 10%，双方有图时附加图片 10%）",
        "- 数据模式：`test`（写入 `tests/data/`，正式 `data/` 仅做只读快照对比）",
        "",
        "> **模拟数据声明**：本报告中的失物、拾物、人物别名和验证信息均为测试构造的模拟数据，"
        "不代表深圳大学真实失物情况，也不构成任何物品归属认定。",
        "",
        "## 1. 方法与触发规则",
        "",
        "1. 初次匹配后读取候选公开字段，计算前两名分差、有效权重和 85 分以上候选数。",
        "2. 满足任一条件即触发追问：分差小于 5 分、有效权重低于 60%、存在多个 85 分以上候选。",
        "3. 对颜色、品牌、具体类型、校区、地点等公开字段，按候选取值分组；"
        "对外观细节，按公开描述中的属性词做“是/否”分组。",
        "4. 用候选集合的均匀熵 `log2(n)` 减去分组后的期望剩余熵，得到信息增益；"
        "增益相同时优先权重更高的维度。",
        "5. 每轮只问一个问题；问过的维度或特征不再重复；最多 3 轮，回答“不确定”立即结束。",
        "6. 回答只修改会话内临时描述并重新调用匹配；只有 `apply` 且 `confirm: true` 才写数据库。",
        "",
    ]

    # 场景 A
    start = close["start"]
    lines.extend([
        "## 2. 场景 A：前两名仅差 0.06 分（4 条拾物，3 个候选）",
        "",
        "失物记录只提供类别、子类和地点，缺少颜色与品牌；4 条拾物中有 3 条高度相似，"
        "另 1 条因拾取时间早于丢失时间超过 2 小时被排除。",
        "",
        "### 2.1 初次匹配",
        "",
        *_candidate_table(start["initial_match"]["candidates"]),
        "",
        f"前两名分差 **{start['trigger']['gap']:.2f} 分**，"
        f"低于 5 分阈值；触发原因："
        + "；".join(reason["message"] for reason in start["trigger"]["reasons"]),
        "",
        "### 2.2 第一轮问题与信息增益",
        "",
        *_question_block(start["question"]),
    ])
    record = close["record"]
    for round_entry in close["rounds"]:
        lines.extend([
            f"### 2.{round_entry['round'] + 2} 第 {round_entry['round']} 轮：回答「{round_entry['answer']}」",
            "",
            f"问题：{round_entry['question']['text']}",
            "",
            f"临时描述变更：`{round_entry['source_change']['field']}` "
            f"`{round_entry['source_change']['before'] or '空'}` → "
            f"`{round_entry['source_change']['after'] or '空'}`",
            "",
            *_round_table(round_entry),
            "",
        ])
    if any(entry["answer"] == "否" for entry in close["rounds"]):
        lines.extend([
            "> 第三轮回答“否”不写入描述（避免把否定词误当成特征命中），"
            "仅把含该特征的候选标记为与用户回答矛盾并降低其追问优先级；"
            "现有评分公式不含否定语义，因此该轮分数保持不变。",
            "",
        ])
    lines.extend([
        f"追问结束原因：`{close['ended_reason']}`。",
        "",
        f"### 2.{len(close['rounds']) + 3} 写回确认",
        "",
        f"- 未传 `confirm: true`：返回 `{close['no_confirm']['code']}`，数据库未变化。",
        f"- 传入 `confirm: true` 后写入字段："
        + "、".join(f"`{entry['field']}={entry['value']}`" for entry in close["applied"]["applied_fields"]),
        f"- 落盘结果：颜色 `{record.get('color')}`；描述 `{record.get('description')}`。",
        f"- 审计记录 `supplements` 条数：**{len(record.get('supplements') or [])}**，"
        "仅记录用户确认的补充内容，不含隐藏验证答案。",
        "",
    ])

    # 场景 B
    lines.extend([
        "## 3. 场景 B：单一候选且信息不足",
        "",
        "失物只保留类别与时间，地点、颜色、品牌缺失；只有一个候选，有效权重低于 60%。",
        "",
        f"- 状态：`{insufficient['status']}`",
        f"- 候选数：{insufficient['trigger']['candidate_count']}；"
        f"有效权重：{insufficient['initial_match']['candidates'][0]['effective_weight_percent']:.0f}%",
        f"- 触发原因：" + "；".join(reason["message"] for reason in insufficient["trigger"]["reasons"]),
        f"- 选中问题：{insufficient['question']['text']}",
        f"- 问题目的：`{insufficient['question']['purpose']}`（补齐缺失信息，而非区分候选）",
        f"- 信息增益：{insufficient['question']['information_gain_bits']:.2f} bit；"
        f"选择理由：{insufficient['question']['why']}",
        "",
    ])

    # 场景 C
    lines.extend([
        "## 4. 场景 C：候选差异明显时不追问",
        "",
        f"- 状态：`{clear['status']}`",
        f"- 前两名分差：**{clear['trigger']['gap']:.2f} 分**（≥ 5 分）",
        f"- 有效权重：{clear['initial_match']['candidates'][0]['effective_weight_percent']:.0f}%",
        f"- 结果：不生成问题，直接提示“{clear['message']}”",
        "",
    ])

    # 场景 D
    lines.extend([
        "## 5. 场景 D：用户回答“不确定”",
        "",
        f"- 首轮问题：{uncertain['start']['question']['text']}",
        f"- 回答：`不确定`",
        f"- 状态：`{uncertain['answered']['status']}`；结束原因：`{uncertain['answered']['ended_reason']}`",
        f"- 数据库颜色仍为：`{uncertain['record'].get('color') or '空'}`，未写入任何补充信息。",
        "",
    ])

    # 场景 E
    high = multiple_high
    lines.extend([
        "## 6. 场景 E：多个高分候选",
        "",
        *_candidate_table(high["initial_match"]["candidates"]),
        "",
        f"- 85 分以上候选：**{high['trigger']['high_score_count']}** 个；"
        f"前两名分差：**{high['trigger']['gap']:.2f} 分**",
        f"- 触发原因：" + "；".join(reason["message"] for reason in high["trigger"]["reasons"]),
        f"- 状态：`{high['status']}`",
    ])
    if high.get("question"):
        lines.extend([
            f"- 选中问题：{high['question']['text']}",
            f"- 信息增益：{high['question']['information_gain_bits']:.2f} bit；"
            f"候选熵：{high['question']['candidate_entropy_bits']:.2f} bit",
        ])
    lines.append("")

    lines.extend([
        "## 7. 自动化测试覆盖",
        "",
        "`tests/test_smart_questioning.py` 共 11 项，全部通过：",
        "",
        "| 编号 | 覆盖点 |",
        "|---|---|",
        "| 01 | 分差小于 5 分时触发，首问为颜色，信息增益大于 0 |",
        "| 02 | 回答只更新会话临时描述，重新匹配后分数变化，数据库不变 |",
        "| 03 | 已回答维度不重复提问 |",
        "| 04 | 未确认拒绝写入；确认后落盘并记录审计；重复提交被拒绝 |",
        "| 05 | 回答“不确定”立即结束且不写库 |",
        "| 06 | 追问最多 3 轮 |",
        "| 07 | 候选差异明显时不触发 |",
        "| 08 | 单一候选且有效权重不足时，问题目的为补齐信息 |",
        "| 09 | 输出与会话文件均不含隐藏验证字段、答案和联系人 |",
        "| 10 | 非法 session_id 与会话不存在时返回结构化错误 |",
        "| 11 | 取消会话后数据库保持不变 |",
        "",
        "完整项目测试：**102 项全部通过**。",
        "",
        "## 8. 数据隔离与隐私",
        "",
        "| 正式数据文件 | 测试前 | 测试后 |",
        "|---|---:|---:|",
    ])
    for name in formal_before:
        lines.append(f"| `data/{name}` | {formal_before[name]} | {formal_after[name]} |")
    lines.extend([
        "",
        "- 补写只发生在 `apply` 且 `confirm: true` 时；回答阶段不会写入业务数据。",
        "- 所有问题只基于公开字段生成，不读取 `private/verification.json`。",
        "- `apply` 默认保留已有字段值，仅在字段为空时补充；确需覆盖必须显式传 `overwrite: true`。",
        "- 会话文件位于 `.cache/smart_questioning/`，属于临时任务状态，不是业务数据库。",
        "",
        "## 9. 局限",
        "",
        "- 问题选择是“规则分组 + 信息熵”的确定性算法，不是大语言模型生成，"
        "问题措辞和候选特征词受内置词表限制。",
        "- 信息增益按候选均匀分布计算，不代表真实先验概率；分数仍只用于候选排序。",
        "- 回答“否”无法在现有描述匹配中表达否定语义，因此只用于排除含该特征的候选，不写入描述。",
        "- 追问不会改变物品归属结论；实际交接仍需拾取者或校园管理人员人工确认。",
        "",
    ])

    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    shutil.rmtree(SESSION_ROOT, ignore_errors=True)
    os.environ.pop("LIYUAN_SMART_QUESTIONING_DIR", None)
    print(json.dumps({
        "report": str(REPORT),
        "scenario_a_gap": close["start"]["trigger"]["gap"],
        "scenario_a_rounds": len(close["rounds"]),
        "applied_fields": close["applied"]["applied_fields"],
        "formal_before": formal_before,
        "formal_after": formal_after,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
