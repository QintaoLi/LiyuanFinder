"""生成 reports/security_test.md：重复登记检测与防冒领的真实执行结果。

全部场景只操作 tests/data/ 下的模拟数据，正式库 data/ 不会被写入。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from scripts.claim_review import handler as review_handler
from scripts.common import BusinessError, TEST_DATA_DIR, data_path, load_json, save_json
from scripts.duplicate_check import handler as duplicate_handler
from scripts.register_found import register_found
from scripts.register_lost import register_lost
from scripts.security_policy import audit_events, claim_rules, duplicate_rules, review_rules
from scripts.verify_claim import verify_claim

OUTPUT = BASE_DIR / "reports" / "security_test.md"
FILES = (
    "lost_items.json", "found_items.json", "claims.json", "notifications.json",
    "private/verification.json", "private/security_audit.json", "private/staff_tokens.json",
)
FEATURE = [{"question": "保护壳内侧刻着哪两个模拟字母？", "answer": "LY"}]


def reset() -> None:
    for name in FILES:
        save_json(data_path(name, "test"), {} if "private/" in name else [])


def lost_payload(**extra):
    return {
        "data_mode": "test", "confirm": True,
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "campus": "粤海校区", "location": "图书馆", "event_time": "2026-11-25T14:30:00+08:00",
        "description": "2026年11月25日14:30在粤海校区图书馆丢失一部黑色iPhone手机，带透明保护壳。",
        **extra,
    }


def found_payload(**extra):
    return {
        "data_mode": "test", "confirm": True,
        "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
        "campus": "粤海校区", "location": "图书馆", "event_time": "2026-11-25T15:10:00+08:00",
        "description": "2026年11月25日15:10在粤海校区图书馆拾到一部黑色iPhone手机，带透明保护壳。"
                       "当前保管位置：图书馆服务台。",
        "verification_features": FEATURE, **extra,
    }


def other_found(**extra):
    """另一件物品，用于验证问题规范，避免与前面的手机互相触发重复检测。"""
    return {
        "data_mode": "test", "confirm": True,
        "category": "生活用品", "subcategory": "水杯", "color": "蓝色",
        "campus": "粤海校区", "location": "听山餐厅", "event_time": "2026-11-24T12:30:00+08:00",
        "description": "2026年11月24日12:30在粤海校区听山餐厅拾到一个蓝色保温杯，杯身有轻微划痕。"
                       "当前保管位置：听山餐厅服务台。",
        **extra,
    }


def run_suite(*target: str) -> tuple[int, str, str]:
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, "-m", "unittest", *target],
        cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8",
    )
    elapsed = time.perf_counter() - started
    tail = (completed.stderr or "").strip().splitlines()
    ran = next((line for line in reversed(tail) if line.startswith("Ran ")), "Ran 0 tests")
    match = re.match(r"Ran (\d+) tests? in ([\d.]+)s", ran)
    count = match.group(1) if match else "0"
    verdict = "OK" if completed.returncode == 0 else "FAILED"
    return completed.returncode, count, f"{elapsed:.1f}s / {verdict}"


def main() -> None:
    reset()
    lines: list[str] = []

    def add(text: str = "") -> None:
        lines.append(text)

    dup_rules = duplicate_rules()
    claim_rule = claim_rules()
    review_rule = review_rules()

    add("# 荔园寻物通 安全测试报告：重复登记检测与防冒领")
    add()
    add(f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}（GMT+8）  ")
    add("数据来源：全部为 `tests/data/` 下的**模拟数据**，不涉及真实师生信息；正式库 `data/` 未被写入。  ")
    add("复现方式：`python tests/build_security_report.py`")
    add()

    add("## 一、结论摘要")
    add()
    add("- **重复登记检测**：登记前扫描同类型记录，按类别/颜色/地点/时间/描述五维打分；"
        "≥90 分视为高度相似并**阻断写入**，必须由用户确认后才继续。合并不删除任何记录，"
        "源记录标记为 `merged` 并保留完整内容。")
    add("- **防冒领**：隐藏特征只能经 `verification_vault.py` 受限库读取，库内没有导出答案的动作；"
        "对外只返回聚合分数，逐题结果仅存于供人工审核的记录；已归还、已有审核通过申请的物品直接拒绝。")
    add("- **人工兜底**：认领结论只能是 `pending_human_review`／`approved`／`rejected`／`handed_over`，"
        "审核与交接必须持线下发放的员工令牌；智能体在参数中自述 `is_admin` 会被直接拒绝。")
    add("- **诚实边界**：本地原型无法在操作系统层面阻止拥有 shell 权限的智能体伪造令牌，"
        "本实现用「线下发放令牌 + 加盐哈希 + 全量审计 + 技能硬约束」提高成本，"
        "生产环境应接入统一身份认证（见第九节）。")
    add()

    # ------------------------------------------------------------------
    add("## 二、策略配置（唯一来源：`knowledge/security_rules.json`）")
    add()
    add("| 维度 | 配置项 | 取值 |")
    add("|---|---|---|")
    add(f"| 重复登记 | 五维权重 | 类别 {dup_rules['weights']['category']}、颜色 {dup_rules['weights']['color']}、"
        f"地点 {dup_rules['weights']['location']}、时间 {dup_rules['weights']['time']}、"
        f"描述 {dup_rules['weights']['description']} |")
    add(f"| 重复登记 | 高度相似阈值 | {dup_rules['high_threshold']} 分（阻断写入，需用户确认） |")
    add(f"| 重复登记 | 部分相似阈值 | {dup_rules['possible_threshold']} 分（提示用户核对） |")
    add(f"| 重复登记 | 自动合并 / 自动删除 | `{dup_rules['auto_merge']}` / `{dup_rules['auto_delete']}` |")
    add(f"| 认领验证 | 尝试上限 | {claim_rule['attempt_limit']} 次 / {claim_rule['attempt_window_hours']} 小时 |")
    add(f"| 认领验证 | 单题判定阈值 | {claim_rule['match_threshold']} |")
    add(f"| 认领验证 | 禁止是非题 / 答案入题 / 答案入公开描述 | "
        f"`{claim_rule['question_policy']['forbid_closed_question']}` / "
        f"`{claim_rule['question_policy']['forbid_answer_in_question']}` / "
        f"`{claim_rule['question_policy']['forbid_answer_in_public_text']}` |")
    add(f"| 人工审核 | 必须持员工令牌 | `{review_rule['require_staff_token']}` |")
    add(f"| 人工审核 | 交接前必须审核通过 | `{review_rule['handover_requires_approved']}` |")
    add(f"| 人工审核 | 拒绝自我声明管理员 | `{review_rule['reject_self_asserted_admin']}` |")
    add()

    # ------------------------------------------------------------------
    add("## 三、重复登记检测")
    add()
    first = register_lost(lost_payload())
    add(f"1. 首次登记：`{first['status']}`，编号 **{first['item']['id']}**，重复扫描候选 "
        f"{first['duplicate_check']['candidate_ids'] or '无'}。")
    second = register_lost(lost_payload())
    add(f"2. 相同内容再次登记：`{second['status']}`，相似度 **{second['duplicate_check']['top_score']}** 分，"
        f"等级 `{second['duplicate_check']['level']}`，命中 {'、'.join(second['duplicate_check']['candidate_ids'])}；"
        f"`registered={second['registered']}`，库中记录数仍为 "
        f"{len(load_json(data_path('lost_items.json', 'test'), []))}。")
    dims = second["duplicate_check"]["candidates"][0]["dimensions"]
    add(f"3. 五维明细：类别 {dims['category']}、颜色 {dims['color']}、地点 {dims['location']}、"
        f"时间 {dims['time']}、描述 {dims['description']}；判定理由："
        f"{'、'.join(second['duplicate_check']['candidates'][0]['reasons'])}。")

    before = {name: (TEST_DATA_DIR / name).read_bytes() for name in FILES}
    probe = duplicate_handler({
        "action": "check", "data_mode": "test", "item_type": "lost",
        "category": "电子产品", "subcategory": "手机", "color": "黑色",
        "campus": "粤海校区", "place": "图书馆", "event_time": "2026-11-25T14:30:00+08:00",
        "description": "黑色iPhone手机，透明保护壳",
    })
    after = {name: (TEST_DATA_DIR / name).read_bytes() for name in FILES}
    add(f"4. 只读校验：单独执行 `check` 后所有测试数据文件字节一致 = "
        f"**{before == after}**，说明检测本身不写任何业务数据。")

    acked = register_lost(lost_payload(duplicate_acknowledged=True))
    add(f"5. 用户确认「不是重复」后再次登记：`{acked['status']}`，编号 **{acked['item']['id']}**，"
        f"`acknowledged=True`、`auto_merged={acked['duplicate_check']['auto_merged']}`，"
        f"库中保留 {len(load_json(data_path('lost_items.json', 'test'), []))} 条记录（未合并、未删除）。")

    try:
        duplicate_handler({
            "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "merge",
            "source_id": acked["item"]["id"], "target_id": first["item"]["id"],
        })
        merge_without_confirm = "未拦截（异常）"
    except BusinessError as exc:
        merge_without_confirm = exc.code
    add(f"6. 未确认即请求合并：错误码 `{merge_without_confirm}`，记录数保持 "
        f"{len(load_json(data_path('lost_items.json', 'test'), []))}。")

    merged = duplicate_handler({
        "action": "resolve", "data_mode": "test", "item_type": "lost", "decision": "merge",
        "source_id": acked["item"]["id"], "target_id": first["item"]["id"], "confirm": True,
        "reason": "用户确认是同一部手机的重复发布",
    })
    records = load_json(data_path("lost_items.json", "test"), [])
    source = next(record for record in records if record["id"] == acked["item"]["id"])
    target = next(record for record in records if record["id"] == first["item"]["id"])
    add(f"7. 用户确认后合并：`changed={merged['changed']}`，源记录状态 `{source['status']}` → "
        f"`merged_into={source['merged_into']}`，目标记录 `merged_from={target['merged_from']}`；"
        f"**两条记录都还在**（共 {len(records)} 条），合并后可完整追溯。")

    recheck = duplicate_handler({"action": "check", "data_mode": "test", "item_type": "lost",
                                 "record_id": first["item"]["id"]})
    add(f"8. 合并后再次扫描：候选 {[entry['item_id'] for entry in recheck['candidates']] or '无'}"
        f"（已合并记录不再作为重复候选）。")
    add()

    # ------------------------------------------------------------------
    add("## 四、认领验证：正常 / 错误 / 连续错误 / 已归还")
    add()
    item = register_found(found_payload())["item"]
    found_id = item["id"]
    add(f"测试对象：拾物 **{found_id}**（模拟黑色 iPhone，1 项隐藏验证特征）。")
    add()

    asked = verify_claim({"data_mode": "test", "found_item_id": found_id})
    add("### 4.1 取题：只给问题，不给答案")
    add()
    add(f"- 返回 `{asked['status']}`，问题数 {len(asked['questions'])}，剩余次数 {asked['remaining_attempts']}。")
    add(f"- 问题文本：{'；'.join(asked['questions'])}")
    add(f"- 响应中是否出现答案 `LY`：**{'LY' in json.dumps(asked, ensure_ascii=False)}**；"
        f"`detail_visibility={asked['detail_visibility']}`。")
    add()

    honest = verify_claim({
        "data_mode": "test", "found_item_id": found_id, "answers": ["LY"],
        "claimant_alias": "模拟认领人甲", "confirm": True,
    })
    add("### 4.2 正常认领（答案正确）")
    add()
    add(f"- `{honest['status']}`，申请编号 **{honest['claim']['id']}**，聚合得分 "
        f"{honest['claim']['verification_score']}，等级 `{honest['claim']['verification_band']}`。")
    add(f"- 归属结论 `{honest['claim']['ownership_determination']}`，仍需人工审核 "
        f"`requires_human_confirmation={honest['claim']['requires_human_confirmation']}`；"
        f"物品状态仍为 `open`。")
    add(f"- 响应里是否包含逐题结果 `checks`：**{'checks' in honest['claim']}**（只写入供人工审核的记录）。")
    add()

    wrong = verify_claim({
        "data_mode": "test", "found_item_id": found_id, "answers": ["AB"],
        "claimant_alias": "模拟认领人乙", "confirm": True,
    })
    add("### 4.3 错误认领")
    add()
    add(f"- `{wrong['status']}`，得分 {wrong['claim']['verification_score']}，等级 "
        f"`{wrong['claim']['verification_band']}`；仍为待人工审核，系统不自动拒绝、不提示错在哪一项。")
    add(f"- 剩余次数 {wrong['remaining_attempts']}；物品状态未改变。")
    add()

    attempts = []
    for index in range(3):
        attempt = verify_claim({
            "data_mode": "test", "found_item_id": found_id, "answers": ["XX"],
            "claimant_alias": f"模拟认领人{index}", "confirm": True,
        })
        attempts.append(attempt["status"])
    try:
        verify_claim({
            "data_mode": "test", "found_item_id": found_id, "answers": ["LY"],
            "claimant_alias": "模拟认领人己", "confirm": True,
        })
        limit_code = "未拦截（异常）"
    except BusinessError as exc:
        limit_code = exc.code
    claims_count = len(load_json(data_path("claims.json", "test"), []))
    flagged = audit_events("test", "claim_attempt_flagged")
    blocked = audit_events("test", "claim_attempt_blocked")
    anomalies = sorted({reason for event in flagged for reason in event.get("anomalies", [])})
    add("### 4.4 连续错误尝试与异常记录")
    add()
    add(f"- 后续 3 次错误提交：`{attempts}`，均进入待人工审核（低分不等于自动拒绝）。")
    add(f"- 第 6 次（超过 {claim_rule['attempt_limit']} 次上限）：错误码 **`{limit_code}`**，"
        f"认领记录总数仍为 {claims_count}（被拦截的尝试不生成认领记录）。")
    add(f"- 审计事件：`claim_attempt_flagged` {len(flagged)} 条，`claim_attempt_blocked` {len(blocked)} 条；"
        f"识别到的异常类型：{', '.join(anomalies) or '无'}。")
    add()

    # ------------------------------------------------------------------
    add("## 五、人工审核与交接（含自我声明管理员）")
    add()
    token = review_handler({
        "action": "provision", "data_mode": "test", "name": "值班员甲", "confirm": True,
    })["staff_token"]
    add(f"- 线下发放令牌：仅返回一次明文（本次长度 {len(token)}），文件中只存加盐 SHA-256 哈希。")

    try:
        review_handler({
            "action": "review", "data_mode": "test", "claim_id": honest["claim"]["id"],
            "decision": "approve", "confirm": True,
        })
        no_token = "未拦截（异常）"
    except BusinessError as exc:
        no_token = exc.code
    try:
        review_handler({
            "action": "review", "data_mode": "test", "claim_id": honest["claim"]["id"],
            "decision": "approve", "confirm": True, "staff_token": token, "is_admin": True,
        })
        self_admin = "未拦截（异常）"
    except BusinessError as exc:
        self_admin = exc.code
    add(f"- 不带令牌审核 → `{no_token}`；声明 `is_admin: true` 并附令牌 → **`{self_admin}`**"
        f"（权限不能由调用方自我声明）。")

    approved = review_handler({
        "action": "review", "data_mode": "test", "claim_id": honest["claim"]["id"],
        "decision": "approve", "staff_token": token, "confirm": True, "reason": "当面核对隐藏特征无误",
    })
    status_after_approve = load_json(data_path("found_items.json", "test"), [])[0]["status"]
    add(f"- 令牌审核通过：`{approved['status']}`，审核人 `{approved['reviewer']}`；"
        f"此时物品状态仍为 `{status_after_approve}`（审核通过不等于交接）。")

    handed = review_handler({
        "action": "handover", "data_mode": "test", "claim_id": honest["claim"]["id"],
        "staff_token": token, "confirm": True, "handover_at": "2026-11-28T09:00:00+08:00",
        "note": "在图书馆服务台当面交接",
    })
    claim_record = load_json(data_path("claims.json", "test"), [])[0]
    add(f"- 登记实际交接：`{handed['status']}`，交接时间 **{claim_record['handover']['at']}**，"
        f"记录人 `{claim_record['handover']['recorded_by']}`，拾物状态 → "
        f"`{handed['found_item_status']}`。")
    add(f"- 认领记录字段：申请时间 `{claim_record['created_at']}`、审核结论 "
        f"`{claim_record['review']['decision']}`、审核时间 `{claim_record['review']['reviewed_at']}`、"
        f"交接时间 `{claim_record['handover']['at']}`，四项齐全可追溯。")

    try:
        review_handler({
            "action": "handover", "data_mode": "test", "claim_id": honest["claim"]["id"],
            "staff_token": token, "confirm": True,
        })
        duplicate_handover = "未拦截（异常）"
    except BusinessError as exc:
        duplicate_handover = exc.code
    try:
        verify_claim({"data_mode": "test", "found_item_id": found_id})
        returned_claim = "未拦截（异常）"
    except BusinessError as exc:
        returned_claim = exc.code
    add(f"- 重复交接 → `{duplicate_handover}`；已归还物品再次发起认领 → **`{returned_claim}`**。")
    add()

    # ------------------------------------------------------------------
    add("## 六、验证问题规范（写入前拦截）")
    add()
    policy_cases = [
        ("问题里直接出现答案", {"question": "杯底是不是刻着 LY？", "answer": "LY"}),
        ("是非题", {"question": "保温杯是蓝色的吗？", "answer": "蓝色磨砂"}),
        ("答案只是「是/否」", {"question": "杯子是否蓝色？", "answer": "是"}),
        ("答案已出现在公开描述", {"question": "这个物品是什么？", "answer": "蓝色保温杯"}),
    ]
    add("| 场景 | 验证问题（模拟） | 结果 |")
    add("|---|---|---|")
    for label, feature in policy_cases:
        try:
            register_found(other_found(verification_features=[feature]))
            outcome = "未拦截（异常）"
        except BusinessError as exc:
            outcome = f"`{exc.code}`"
        add(f"| {label} | {feature['question']} | {outcome} |")
    add()
    add("有效问题仍可正常登记：")
    ok = register_found(other_found(verification_features=[
        {"question": "杯身划痕在哪个位置？", "answer": "左侧靠近杯口"},
    ]))
    add(f"- `{ok['status']}`，私有特征 {ok['verification_feature_count']} 项，"
        f"策略告警 {ok.get('verification_policy_warnings') or '无'}。")
    add()

    # ------------------------------------------------------------------
    add("## 七、安全审计")
    add()
    events = audit_events("test")
    type_counts: dict[str, int] = {}
    for event in events:
        type_counts[event["type"]] = type_counts.get(event["type"], 0) + 1
    add("| 事件类型 | 条数 | 含义 |")
    add("|---|---:|---|")
    meanings = {
        "duplicate_decision": "用户确认后的重复处理（合并/更新/保留分开）",
        "claim_attempt_flagged": "异常尝试（弱答案、多称呼、快速重试）",
        "claim_attempt_blocked": "超过尝试上限被拦截",
        "staff_token_provisioned": "线下发放员工令牌",
        "staff_auth_failed": "令牌缺失或无效",
        "admin_self_assertion_rejected": "拒绝自我声明管理员",
        "claim_reviewed": "人工审核结论",
        "handover_recorded": "实际交接登记",
    }
    for event_type, count in sorted(type_counts.items(), key=lambda pair: -pair[1]):
        add(f"| `{event_type}` | {count} | {meanings.get(event_type, '—')} |")
    serialized = json.dumps(events, ensure_ascii=False)
    add()
    add(f"- 审计文件中是否出现答案 `LY`：**{'LY' in serialized}**；是否出现逐题相似度字段："
        f"**{'question_index' in serialized}**（审计只记事件元数据）。")
    add(f"- 事件总数 {len(events)} 条，均带 `created_at` 与 `data_label`。")
    add()

    # ------------------------------------------------------------------
    add("## 八、自动化测试结果")
    add()
    code, count, elapsed = run_suite("tests.test_security")
    add(f"- `tests/test_security.py`：**{count} 项**，耗时 {elapsed}。")
    code_all, count_all, elapsed_all = run_suite("discover", "-s", "tests")
    add(f"- 全量单元测试：**{count_all} 项**，耗时 {elapsed_all}（含既有匹配、空间距离、图片等回归）。")
    add()
    add("覆盖点：")
    add()
    add("| 编号 | 覆盖内容 |")
    add("|---|---|")
    add("| 01–02 | 高度相似阻断写入、确认后单独登记不合并 |")
    add("| 03 | `check` 只读，不修改任何文件 |")
    add("| 04–06 | 合并/更新必须确认、字段白名单、保留分开 |")
    add("| 07–09 | 取题不含答案、无逐题提示、正确与错误答案都待审 |")
    add("| 10 | 尝试上限与异常尝试记录 |")
    add("| 11–12 | 已归还、已有通过申请均拒绝 |")
    add("| 13 | 验证问题规范四类拦截 |")
    add("| 14 | 受限库内部结果不外泄 |")
    add("| 15–20 | 令牌缺失/伪造、自我声明管理员、审核不改变状态、交接记录时间、拒绝需理由、待审列表脱敏 |")
    add()

    # ------------------------------------------------------------------
    add("## 九、已知边界与未能完全防住的情况")
    add()
    add("1. **本地原型无法阻止拥有 shell 的智能体**：员工令牌存在 `data/private/staff_tokens.json`（只存哈希），"
        "但能执行命令的智能体理论上可以自行调用 `provision` 生成令牌。当前用「技能硬约束 + 令牌 + 全量审计 + "
        "`is_admin` 自我声明直接拒绝」提高成本，审计会留下 `staff_token_provisioned` 痕迹。生产环境应改为"
        "校园统一身份认证（OIDC/CAS）或线下纸质签收，令牌只由服务台在独立终端发放。")
    add("2. **相似度不是证据**：重复登记判定基于文字与结构化字段，同一件物品换个写法可能低于阈值，"
        "不同物品也可能因字段缺失而虚高；因此只用作提示，从不自动合并或删除。")
    add("3. **语义等价仍可能漏判**：`图书馆`/`北馆` 可通过别名归一，但「一教楼下」这类口语位置无法完全覆盖，"
        "会退化为同校区匹配，需人工判断。")
    add("4. **加密与备份未纳入本原型**：私有验证特征以明文存储于本地 JSON，仅靠文件权限隔离；"
        "生产环境应加密存储并做访问审计。")
    add("5. **交接凭证**：当前只记录操作者姓名与交接时间，未采集签名或证件核验结果，"
        "实际场景建议配合纸质交接单或电子签。")
    add()

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "success": True,
        "report": str(OUTPUT.relative_to(BASE_DIR)),
        "security_tests": count,
        "all_tests": count_all,
        "security_suite_exit": code,
        "all_suite_exit": code_all,
        "audit_events": len(events),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
