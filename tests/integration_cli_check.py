"""技能集成测试（CLI 级）：按 SKILL.md 规定的调用方式逐个技能真实验证。

用法：
    python tests/integration_cli_check.py <label>    # label 如 baseline / final

本脚本会先把模拟数据目录 tests/data/ 重置为确定基线，可重复运行。

可选环境变量（用于把同一套用例跑在“修复前”的副本上，得到严格可比的基线）：
    LIYUAN_TEST_PROJECT_ROOT  另一个项目根目录（含 scripts/、knowledge/、tests/data/）
    LIYUAN_TEST_SKILL_ROOT    另一套技能文档目录（含 <技能名>/SKILL.md）

约束：
- 所有写操作只使用 data_mode=test，写入 tests/data/；正式目录 data/ 全程只读，
  并在结束时校验哈希未变化。
- 每次调用都等价于技能文档中的 `python scripts/xxx.py --input '{...}'`，
  且工作目录设在项目之外，用于验证脚本不依赖当前目录。
- 不读取、不输出私有验证答案；私有验证文件只核对“条目数量”。
- 结果写入 reports/integration_test_results_<label>.json；有失败项时退出码为 1。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(os.environ.get("LIYUAN_TEST_PROJECT_ROOT") or Path(__file__).resolve().parents[1]).resolve()
SCRIPTS = BASE_DIR / "scripts"
FORMAL_DIR = BASE_DIR / "data"
TEST_DIR = BASE_DIR / "tests" / "data"
REPORTS_DIR = BASE_DIR / "reports"
IMAGES_DIR = BASE_DIR / "images"
# 指向“原始脚本 + 原始技能文档”的副本即可重跑修复前基线（见 build 步骤说明）。
SKILL_ROOT = Path(os.environ.get("LIYUAN_TEST_SKILL_ROOT") or Path.home() / ".workbuddy" / "skills")
FOREIGN_CWD = Path(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp")

SKILLS = ("register-lost", "register-found", "match-items", "search-items", "verify-claim", "analyze-items")
SCRIPT_OF = {
    "register-lost": "register_lost.py",
    "register-found": "register_found.py",
    "match-items": "match_items.py",
    "search-items": "search_items.py",
    "verify-claim": "verify_claim.py",
    "analyze-items": "analyze_items.py",
}
PUBLIC_FIELDS = {
    "id", "type", "status", "category", "subcategory", "color", "brand",
    "description", "location", "event_time", "created_at", "image_path", "data_label",
}
PRIVATE_KEYS = {"contact_alias", "verification_features", "answer", "answers", "features", "verification"}
MOCK_LABEL = "模拟数据-非真实师生信息"
# 仅用于 test 模式的模拟验证问答，不会被打印或写入报告。
_MOCK_Q1, _MOCK_A1 = "杯身贴纸是什么图案？", "橙色小猫"
_MOCK_Q2, _MOCK_A2 = "杯底刻着哪个字母？", "K"

RESULTS: list[dict] = []
ENVELOPE_ISSUES: list[str] = []
ENCODING_ISSUES: list[str] = []


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def case(case_id: str, skill: str, title: str, expected: str, passed: bool, actual: str) -> None:
    RESULTS.append({
        "id": case_id, "skill": skill, "title": title,
        "expected": expected, "passed": bool(passed), "actual": actual,
    })


def run(script: str, payload: dict):
    """按技能文档方式调用脚本：绝对路径 + --input JSON，工作目录在项目之外。"""
    command = [sys.executable, str(SCRIPTS / script), "--input", json.dumps(payload, ensure_ascii=False)]
    process = subprocess.run(command, capture_output=True, cwd=str(FOREIGN_CWD))
    output = process.stdout.decode("utf-8", errors="replace")
    stderr = process.stderr.decode("utf-8", errors="replace")
    if "\ufffd" in output or "\ufffd" in stderr:
        ENCODING_ISSUES.append(f"{script} 输出含无法解码的字符")
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict) or "success" not in data:
        ENVELOPE_ISSUES.append(f"{script} 输出不是含 success 字段的 JSON 对象（stderr={stderr.strip()[:120]}）")
    elif data["success"] is False:
        if not (isinstance(data.get("error"), dict) and data["error"].get("code") and process.returncode == 1):
            ENVELOPE_ISSUES.append(f"{script} 失败结果缺少 error.code 或退出码不为 1")
    elif not (data.get("status") and process.returncode == 0):
        ENVELOPE_ISSUES.append(f"{script} 成功结果缺少 status 或退出码不为 0")
    return process.returncode, data if isinstance(data, dict) else {}, output


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def find(records: list, item_id: str):
    return next((record for record in records if record.get("id") == item_id), None)


def leak_keys(value, keys: set[str] | None = None) -> set[str]:
    """递归查找不应出现的字段名；默认使用完整私有字段集合。"""
    watched = PRIVATE_KEYS if keys is None else keys
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in watched:
                found.add(key)
            found |= leak_keys(item, watched)
    elif isinstance(value, list):
        for item in value:
            found |= leak_keys(item, watched)
    return found


# 存储文件中允许保留的内部联络线索 contact_alias（默认占位文本，不对外公开）；验证类字段绝不允许出现。
VERIFICATION_KEYS = {"verification_features", "answer", "answers", "features"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "absent"


def text_of(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def error_code(data: dict) -> str:
    error = data.get("error")
    return str(error.get("code")) if isinstance(error, dict) else "(无 error)"


def register_lost(payload: dict) -> dict:
    return run("register_lost.py", payload)[1]


# ---------------------------------------------------------------------------
# E：环境静态检查
# ---------------------------------------------------------------------------

def check_environment() -> None:
    missing = [name for name in SKILLS if not (SKILL_ROOT / name / "SKILL.md").is_file()]
    case("E1", "全部", "六个技能目录与 SKILL.md 是否存在", "六个 SKILL.md 均存在",
         not missing, "缺失：" + ("、".join(missing) or "无"))

    bad_names = []
    for name in SKILLS:
        text = (SKILL_ROOT / name / "SKILL.md").read_text(encoding="utf-8")
        match = re.search(r"^name:\s*(\S+)\s*$", text.split("---", 2)[1], re.MULTILINE)
        has_description = re.search(r"^description:\s*\S", text.split("---", 2)[1], re.MULTILINE)
        if not text.startswith("---") or not match or match.group(1) != name or not has_description:
            bad_names.append(name)
    case("E2", "全部", "SKILL.md frontmatter（name 与目录一致、含 description）", "六个 frontmatter 均正确",
         not bad_names, "异常：" + ("、".join(bad_names) or "无"))

    missing_scripts = [name for name in SCRIPT_OF.values() if not (SCRIPTS / name).is_file()]
    case("E3", "全部", "技能引用的 Python 脚本是否存在", "六个脚本均存在于 scripts/", not missing_scripts,
         "缺失：" + ("、".join(missing_scripts) or "无"))

    probe = subprocess.run(
        [sys.executable, "-c",
         "import matplotlib, msvcrt; print(matplotlib.__version__)"],
        capture_output=True, text=True,
    )
    version = probe.stdout.strip()
    case("E4", "全部", "Python 依赖（matplotlib、msvcrt）", "matplotlib 可导入",
         probe.returncode == 0 and bool(version), f"Python {sys.version.split()[0]}，matplotlib {version or '导入失败'}")

    stray = []
    for name in SKILLS:
        text = (SKILL_ROOT / name / "SKILL.md").read_text(encoding="utf-8")
        for path in re.findall(r"(?<![A-Za-z])[A-Za-z]:[/\\][^ `\"')，。；]+", text):
            if not path.replace("\\", "/").startswith("D:/LiyuanFinder"):
                stray.append(f"{name}:{path}")
    case("E5", "全部", "所有技能是否只引用同一项目目录 D:/LiyuanFinder", "无项目外路径", not stray,
         "项目外引用：" + ("、".join(stray) or "无"))

    expert_file = (Path.home() / ".workbuddy" / "plugins" / "marketplaces" / "my-experts" / "plugins"
                   / "liyuanfinder" / "agents" / "liyuanfinder.md")
    expert_text = expert_file.read_text(encoding="utf-8") if expert_file.is_file() else ""
    declared = re.search(r"^skills:\s*\[(.*?)\]", expert_text, re.MULTILINE | re.DOTALL)
    undeclared = [name for name in SKILLS if not declared or not re.search(rf"\b{re.escape(name)}\b", declared.group(1))]
    case("E6", "全部", "专家提示词声明六个技能", "liyuanfinder.md 存在且 skills 列表包含全部六个技能",
         expert_text.startswith("---") and not undeclared, "未声明：" + ("、".join(undeclared) or "无"))


# ---------------------------------------------------------------------------
# R：register-lost
# ---------------------------------------------------------------------------

LOST_FILE = TEST_DIR / "lost_items.json"


def check_register_lost() -> dict:
    skill = "register-lost"
    ids = {}
    baseline = len(load(LOST_FILE, []))

    data = run("register_lost.py", {"data_mode": "test", "confirm": True, "text": "在图书馆丢了手机"})[1]
    case("R1", skill, "信息不足时追问且不写入", "status=needs_more_info，记录数不变",
         data.get("status") == "needs_more_info" and len(load(LOST_FILE, [])) == baseline,
         f"status={data.get('status')}，missing_fields={data.get('missing_fields')}，记录数={len(load(LOST_FILE, []))}")

    full = {
        "data_mode": "test", "confirm": True,
        "category": "数码产品", "subcategory": "水杯", "color": "蓝色", "brand": "",
        "campus": "粤海校区", "location": "听山餐厅", "event_time": "2026-11-24T12:30:00+08:00",
        "description": "2026年11月24日12:30左右在粤海校区听山餐厅丢失一个蓝色保温杯，杯身有轻微划痕。",
        "image_path": "",
    }
    data = run("register_lost.py", {key: value for key, value in full.items() if key != "confirm"})[1]
    case("R2", skill, "未传 confirm:true 时拒绝写入", "error.code=confirmation_required，记录数不变",
         error_code(data) == "confirmation_required" and len(load(LOST_FILE, [])) == baseline,
         f"error.code={error_code(data)}，记录数={len(load(LOST_FILE, []))}")

    data = run("register_lost.py", full)[1]
    item = data.get("item") or {}
    ids["A"] = str(item.get("id") or "")
    record = find(load(LOST_FILE, []), ids["A"])
    case("R3", skill, "完整信息登记并核验落盘（含中文无乱码）",
         "success=true、status=registered、文件中存在同编号 type=lost 记录、关键字段一致",
         bool(record) and data.get("status") == "registered" and record.get("type") == "lost"
         and record.get("description") == full["description"] and record.get("event_time") == full["event_time"]
         and record.get("data_label") == MOCK_LABEL and not leak_keys(data),
         f"编号={ids['A'] or error_code(data)}，落盘={'是' if record else '否'}，type={record.get('type') if record else '-'}，"
         f"description一致={'是' if record and record.get('description') == full['description'] else '否'}")

    # 结构化字段传入旧版类目名「数码产品」时，应按知识库归一为与子类「水杯」对应的标准类目「生活用品」，
    # 否则统计会把同类物品拆成「数码产品」「生活用品」两类。
    case("R4", skill, "结构化字段中的旧版类目名归一为知识库标准名",
         "category 存储为知识库标准名「生活用品」（与子类「水杯」一致），subcategory 为「水杯」",
         bool(record) and record.get("category") == "生活用品" and record.get("subcategory") == "水杯",
         f"category={record.get('category') if record else '-'}，subcategory={record.get('subcategory') if record else '-'}")

    leaked = run("register_lost.py", {**full, "description": "在听山餐厅丢失保温杯，联系电话13800138000。"})[1]
    case("R5", skill, "描述含手机号时拒绝登记", "error.code=sensitive_data_rejected，记录数不变",
         error_code(leaked) == "sensitive_data_rejected" and len(load(LOST_FILE, [])) == baseline + 1,
         f"error.code={error_code(leaked)}，记录数={len(load(LOST_FILE, []))}")

    bad_campus = run("register_lost.py", {**full, "campus": "深圳校区"})[1]
    case("R6", skill, "非法校区被拒绝", "error.code=invalid_campus", error_code(bad_campus) == "invalid_campus",
         f"error.code={error_code(bad_campus)}")

    bad_time = run("register_lost.py", {**full, "event_time": "2026-13-45T25:00:00+08:00"})[1]
    case("R7", skill, "非法时间被拒绝", "error.code=invalid_datetime", error_code(bad_time) == "invalid_datetime",
         f"error.code={error_code(bad_time)}")

    date_only = run("register_lost.py", {
        "data_mode": "test", "confirm": True,
        "category": "生活用品", "subcategory": "雨伞", "color": "黑色",
        "campus": "丽湖", "location": "采薇餐厅", "event_time": "2026-11-25",
        "description": "2026年11月25日在丽湖校区采薇餐厅丢失一把黑色折叠雨伞，伞柄为木质。",
    })[1]
    ids["B"] = str((date_only.get("item") or {}).get("id") or "")
    record_b = find(load(LOST_FILE, []), ids["B"])
    case("R8", skill, "仅给日期时不补造钟点，校区别名归一", "event_time 原样保存为 2026-11-25，campus=丽湖校区",
         bool(record_b) and record_b.get("event_time") == "2026-11-25"
         and (record_b.get("location") or {}).get("campus") == "丽湖校区",
         f"编号={ids['B'] or error_code(date_only)}，event_time={(record_b or {}).get('event_time')}，"
         f"campus={(record_b or {}).get('location', {}).get('campus')}")

    outside = run("register_lost.py", {**full, "image_path": "README.md"})[1]
    missing_image = run("register_lost.py", {**full, "image_path": "images/not_exist.png"})[1]
    case("R9", skill, "图片路径校验（目录外、不存在）", "README.md→invalid_image_location；不存在→invalid_image",
         error_code(outside) == "invalid_image_location" and error_code(missing_image) == "invalid_image",
         f"README.md→{error_code(outside)}；images/not_exist.png→{error_code(missing_image)}")

    draft = run("register_lost.py", {"data_mode": "test", "confirm": True, "text": "昨天在图书馆丢了一个东西"})[1]
    case("R10", skill, "自然语言缺时间/校区/地点时集中追问", "status=needs_more_info 且给出 questions",
         draft.get("status") == "needs_more_info" and bool(draft.get("questions")),
         f"status={draft.get('status')}，missing_fields={draft.get('missing_fields')}")
    return ids


# ---------------------------------------------------------------------------
# F：register-found
# ---------------------------------------------------------------------------

FOUND_FILE = TEST_DIR / "found_items.json"
PRIVATE_FILE = TEST_DIR / "private" / "verification.json"


def check_register_found() -> dict:
    skill = "register-found"
    ids = {}
    baseline = len(load(FOUND_FILE, []))

    first = run("register_found.py", {
        "data_mode": "test", "confirm": True,
        "category": "生活用品", "subcategory": "水杯", "color": "蓝色",
        "campus": "粤海", "location": "听山餐厅", "event_time": "2026-11-24",
        "description": "2026年11月24日在粤海校区听山餐厅拾到一个蓝色保温杯，杯身有轻微划痕。当前保管位置：听山餐厅服务台。",
        "image_path": "images/mock_item.png",
        "verification_features": [
            {"question": _MOCK_Q1, "answer": _MOCK_A1},
            {"question": _MOCK_Q2, "answer": _MOCK_A2},
        ],
    })
    data, output = first[1], first[2]
    ids["A"] = str((data.get("item") or {}).get("id") or "")
    record = find(load(FOUND_FILE, []), ids["A"])
    public_raw = text_of(record) if record else ""
    private = load(PRIVATE_FILE, {})
    private_count = len(((private.get(ids["A"]) or {}).get("features") or [])) if ids["A"] in private else -1
    leaked_answers = any(secret in output or secret in public_raw for secret in (_MOCK_A1, _MOCK_A2))
    case("F1", skill, "拾物登记：公开记录与私有验证分离保存",
         "registered；公开记录无验证字段/答案；私有条目 2 项；返回计数=2；图片路径已保存",
         bool(record) and data.get("status") == "registered" and record.get("type") == "found"
         and not leak_keys(record, VERIFICATION_KEYS) and not leak_keys(data) and not leaked_answers
         and private_count == 2
         and data.get("verification_feature_count") == 2 and record.get("image_path") == "images/mock_item.png"
         and "当前保管位置：听山餐厅服务台" in record.get("description", ""),
         f"编号={ids['A'] or error_code(data)}，公开记录验证字段={sorted(leak_keys(record, VERIFICATION_KEYS)) or '无'}，"
         f"私有条目数={private_count if private_count >= 0 else '缺失'}，返回计数={data.get('verification_feature_count')}，"
         f"答案泄露={'是' if leaked_answers else '否'}")

    too_many = run("register_found.py", {
        "data_mode": "test", "confirm": True, "category": "生活用品", "campus": "粤海校区",
        "location": "听山餐厅", "event_time": "2026-11-24", "description": "拾到水杯",
        "verification_features": [{"question": f"问题{n}", "answer": "答案"} for n in range(6)],
    })[1]
    empty_answer = run("register_found.py", {
        "data_mode": "test", "confirm": True, "category": "生活用品", "campus": "粤海校区",
        "location": "听山餐厅", "event_time": "2026-11-24", "description": "拾到水杯",
        "verification_features": [{"question": "问题", "answer": "  "}],
    })[1]
    case("F2", skill, "隐藏验证特征数量/空答案校验", "超过 5 项与空答案均返回 invalid_verification",
         error_code(too_many) == "invalid_verification" and error_code(empty_answer) == "invalid_verification",
         f"6 项→{error_code(too_many)}；空答案→{error_code(empty_answer)}")

    second = run("register_found.py", {
        "data_mode": "test", "confirm": True,
        "category": "生活用品", "subcategory": "雨伞", "color": "黑色",
        "campus": "丽湖校区", "location": "采薇餐厅", "event_time": "2026-11-25T18:05:00+08:00",
        "description": "2026年11月25日18:05在丽湖校区采薇餐厅拾到一把黑色折叠雨伞，伞柄为木质。当前保管位置：丽湖校区食堂服务台。",
        "image_path": "", "verification_features": [],
    })[1]
    ids["B"] = str((second.get("item") or {}).get("id") or "")
    record_b = find(load(FOUND_FILE, []), ids["B"])
    case("F3", skill, "无隐藏特征时计数为 0 且不创建私有条目", "registered，verification_feature_count=0，私有文件无该编号",
         bool(record_b) and second.get("verification_feature_count") == 0 and ids["B"] not in load(PRIVATE_FILE, {}),
         f"编号={ids['B'] or error_code(second)}，计数={second.get('verification_feature_count')}")

    temp_image = IMAGES_DIR / "_integration_tmp.txt"
    try:
        temp_image.write_text("not an image", encoding="utf-8")
        bad_type = run("register_found.py", {
            "data_mode": "test", "confirm": True, "category": "生活用品", "campus": "粤海校区",
            "location": "听山餐厅", "event_time": "2026-11-24", "description": "拾到水杯",
            "image_path": "images/_integration_tmp.txt",
        })[1]
    finally:
        temp_image.unlink(missing_ok=True)
    case("F4", skill, "images/ 内非图片格式被拒绝", "error.code=invalid_image_type",
         error_code(bad_type) == "invalid_image_type", f"error.code={error_code(bad_type)}")

    image_only = run("register_found.py", {
        "data_mode": "test", "confirm": True, "image_path": "images/mock_item.png",
    })[1]
    case("F5", skill, "只有图片没有文字描述时不登记并追问", "status=needs_more_info，记录数不变",
         image_only.get("status") == "needs_more_info" and len(load(FOUND_FILE, [])) == baseline + 2,
         f"status={image_only.get('status')}，记录数={len(load(FOUND_FILE, []))}")

    conflict = run("register_found.py", {
        "data_mode": "test", "confirm": True,
        "category": "生活用品", "subcategory": "雨伞", "color": "黑色",
        "campus": "丽湖校区", "location": "采薇餐厅", "event_time": "2026-11-23T10:00:00+08:00",
        "description": "2026年11月23日10:00在丽湖校区采薇餐厅拾到一把黑色雨伞。当前保管位置：丽湖校区食堂服务台。",
        "image_path": "", "verification_features": [],
    })[1]
    ids["C"] = str((conflict.get("item") or {}).get("id") or "")
    labels_ok = all(record.get("data_label") == MOCK_LABEL for record in load(FOUND_FILE, []))
    case("F6", skill, "拾物登记时间冲突样本 + 测试数据标记", "登记成功；tests/data 所有拾物均带模拟数据标记",
         bool(ids["C"]) and labels_ok, f"编号={ids['C'] or error_code(conflict)}，全部带模拟标记={'是' if labels_ok else '否'}")
    return ids


# ---------------------------------------------------------------------------
# M：match-items
# ---------------------------------------------------------------------------

def check_match(lost_ids: dict, found_ids: dict) -> None:
    skill = "match-items"

    def match(**extra):
        return run("match_items.py", {"data_mode": "test", "min_score": 0, "top_n": 3, **extra})[1]

    def candidate_ids(data: dict) -> list[str]:
        return [str((entry.get("item") or {}).get("id")) for entry in data.get("candidates") or []]

    data = match(item_type="lost", item_id="L000001")
    candidates = data.get("candidates") or []
    scores = [entry.get("score") for entry in candidates]
    first = candidates[0] if candidates else {}
    case("M1", skill, "失物 L000001 匹配拾物", "首选 F000001、高度匹配；已归还的 F000002 被排除；分数降序",
         data.get("success") is True and str((first.get("item") or {}).get("id")) == "F000001"
         and first.get("match_level") == "high" and data.get("excluded_by_status") == 1
         and scores == sorted(scores, reverse=True) and len(candidates) <= 3,
         f"status={data.get('status')}，候选={candidate_ids(data)}，首选分数={first.get('score')}，"
         f"等级={first.get('match_level_label')}，按状态排除={data.get('excluded_by_status')}")

    data = match(item_type="lost", item_id=lost_ids["A"])
    case("M2", skill, "拾取记录只有日期（与丢失同日）不应被判为时间冲突",
         f"候选包含 {found_ids['A']}；时间冲突排除数=1（仅样本 {found_ids['C']}）",
         found_ids["A"] in candidate_ids(data) and data.get("excluded_by_time_conflict") == 1,
         f"候选={candidate_ids(data)}，时间冲突排除={data.get('excluded_by_time_conflict')}，"
         f"按状态排除={data.get('excluded_by_status')}")

    data = match(item_type="found", item_id=found_ids["B"])
    entry = next((item for item in data.get("candidates") or []
                  if str((item.get("item") or {}).get("id")) == lost_ids["B"]), None)
    time_similarity = (((entry or {}).get("breakdown") or {}).get("time") or {}).get("similarity")
    case("M3", skill, "失物只有日期时按区间相容计分", f"候选包含 {lost_ids['B']} 且时间相似度≥0.99",
         entry is not None and time_similarity is not None and time_similarity >= 0.99,
         f"候选={candidate_ids(data)}，{lost_ids['B']} 时间相似度={time_similarity}")

    data = match(item_type="lost", item_id=lost_ids["B"])
    case("M4", skill, "拾取时间早于丢失时间的记录被排除", f"{found_ids['C']} 不在候选中，时间冲突排除数=2",
         found_ids["C"] not in candidate_ids(data) and data.get("excluded_by_time_conflict") == 2,
         f"候选={candidate_ids(data)}，时间冲突排除={data.get('excluded_by_time_conflict')}")

    not_found = match(item_type="lost", item_id="L999999")
    mismatch = match(item_type="found", item_id="L000001")
    bad_type = match(item_type="all", item_id="L000001")
    missing = match(item_type="lost")
    bad_param = match(item_type="lost", item_id="L000001", top_n=0)
    case("M5", skill, "匹配参数校验", "L999999→item_not_found；类型不符→item_not_found；all→invalid_item_type；"
         "缺编号→missing_item；top_n=0→invalid_match_parameter",
         error_code(not_found) == "item_not_found" and error_code(mismatch) == "item_not_found"
         and error_code(bad_type) == "invalid_item_type" and error_code(missing) == "missing_item"
         and error_code(bad_param) == "invalid_match_parameter",
         f"L999999→{error_code(not_found)}；found+L 编号→{error_code(mismatch)}；all→{error_code(bad_type)}；"
         f"缺编号→{error_code(missing)}；top_n=0→{error_code(bad_param)}")

    formal = run("match_items.py", {"data_mode": "formal", "item_type": "lost", "item_id": "L000001", "min_score": 0, "top_n": 3})[1]
    formal_source = formal.get("source_item") or {}
    formal_label = formal_source.get("data_label", "")
    case("M6", skill, "正式与测试数据不混用", "formal 模式无记录，或 source_item.data_label=正式登记数据",
         error_code(formal) == "item_not_found"
         or (formal.get("success") is True and formal_label == "正式登记数据"),
         f"formal 模式 L000001→{error_code(formal) if not formal.get('success') else formal_label or '成功但无标签'}")

    short = match(item_type="lost", item_id="L1")
    case("M7", skill, "短编号自动补足（与 search 脚本一致）", "item_id=L1 等价于 L000001",
         short.get("success") is True and (short.get("source_item") or {}).get("id") == "L000001",
         f"L1→{error_code(short) if not short.get('success') else (short.get('source_item') or {}).get('id')}")

    data = match(item_type="lost", item_id="L000001")
    weights = data.get("weights") or {}
    entry = (data.get("candidates") or [{}])[0]
    location = (entry.get("breakdown") or {}).get("location") or {}
    case("M8", skill, "输出结构与文档一致", "weights=类别0.30/颜色0.15/地点0.20/时间0.15/品牌0.10/描述0.10/图片0.10；"
         "地点分项为 campus/zone/building/floor；归属恒为 not_determined；候选无私有字段",
         weights == {"category": 0.30, "color": 0.15, "location": 0.20, "time": 0.15,
                     "brand": 0.10, "description": 0.10, "image": 0.10}
         and all(key in location for key in ("campus_similarity", "zone_similarity", "building_similarity"))
         and data.get("ownership_determination") == "not_determined"
         and not leak_keys(data.get("candidates")),
         f"weights={weights}，地点分项键={sorted(key for key in location if key.endswith('_similarity'))}，"
         f"ownership={data.get('ownership_determination')}，候选私有字段={'有' if leak_keys(data.get('candidates')) else '无'}")


# ---------------------------------------------------------------------------
# S：search-items
# ---------------------------------------------------------------------------

def check_search(lost_ids: dict) -> None:
    skill = "search-items"

    def search(**extra):
        return run("search_items.py", {"data_mode": "test", **extra})[1]

    def result_ids(data: dict) -> list[str]:
        return [str((entry.get("item") or {}).get("id")) for entry in data.get("results") or []]

    data = search(item_id="F001", status="all")
    case("S1", skill, "短编号 F001 自动补为 F000001", "返回 F000001", result_ids(data) == ["F000001"],
         f"结果={result_ids(data)}，applied_filters.item_id={(data.get('applied_filters') or {}).get('item_id')}")

    data = search(
        item_type="found", query="帮我查询最近三天粤海校区捡到的黑色手机。", item_name="手机", color="黑色",
        campus="粤海校区", status="open", date_from="2026-11-24T00:00:00+08:00",
        date_to="2026-11-26T23:59:59+08:00", limit=20,
    )
    filters = data.get("applied_filters") or {}
    case("S2", skill, "自然语言 + 结构化条件 + 时间范围查询", "仅返回 F000001，条件全部生效",
         result_ids(data) == ["F000001"] and filters.get("color") == "黑色" and filters.get("campus") == "粤海校区",
         f"结果={result_ids(data)}，applied_filters={filters}")

    data = search(query="透明保护壳", infer_filters=False, fuzzy=True, limit=20)
    case("S3", skill, "纯关键词模糊查询", "命中 L000001 与 F000001", sorted(result_ids(data)) == ["F000001", "L000001"],
         f"结果={result_ids(data)}，query_mode={data.get('query_mode')}")

    formal = run("search_items.py", {"data_mode": "formal", "status": "all"})[1]
    formal_items = [entry.get("item") or {} for entry in formal.get("results") or []]
    formal_labels = {item.get("data_label") for item in formal_items}
    case("S4", skill, "正式模式只返回正式数据", "success=true、status=completed、data_mode=formal；0 条或全部 data_label=正式登记数据",
         formal.get("success") is True and formal.get("status") == "completed"
         and formal.get("data_mode") == "formal"
         and formal_labels <= {"正式登记数据"},
         f"success={formal.get('success')}，status={formal.get('status')}，result_count={formal.get('result_count')}，"
         f"labels={sorted(formal_labels) or '无'}")

    data = search(status="all", limit=100)
    items = [entry.get("item") or {} for entry in data.get("results") or []]
    extra_keys = sorted({key for item in items for key in item} - PUBLIC_FIELDS)
    case("S5", skill, "查询结果隐私（不含联系方式/验证信息）", "结果项只含公开字段",
         not extra_keys and not leak_keys(data.get("results")),
         f"非公开字段={extra_keys or '无'}")

    everything = search(item_type="found", item_name="背包", status="all")
    open_only = search(item_type="found", item_name="背包", status="open")
    case("S6", skill, "状态过滤：已归还记录默认不出现在结果中", "status=all 含 F000002；默认 open 不含",
         "F000002" in result_ids(everything) and "F000002" not in result_ids(open_only),
         f"all→{result_ids(everything)}；open→{result_ids(open_only)}")

    bad_range = search(date_from="2026-11-26T00:00:00+08:00", date_to="2026-11-24T00:00:00+08:00")
    bad_limit = search(limit=500)
    bad_type = search(item_type="everything")
    bad_time = search(date_from="2026-11-31T00:00:00+08:00")
    case("S7", skill, "查询参数校验", "起止倒置→invalid_date_range；limit=500→invalid_limit；"
         "item_type=everything→invalid_item_type；无效日期→invalid_datetime",
         error_code(bad_range) == "invalid_date_range" and error_code(bad_limit) == "invalid_limit"
         and error_code(bad_type) == "invalid_item_type" and error_code(bad_time) == "invalid_datetime",
         f"起止倒置→{error_code(bad_range)}；limit=500→{error_code(bad_limit)}；"
         f"item_type=everything→{error_code(bad_type)}；无效日期→{error_code(bad_time)}")

    legacy = search(item_type="lost", category="数码产品", status="all")
    case("S8", skill, "旧版类目名可作为查询条件", "category=数码产品 能命中类目为「电子产品」的失物",
         legacy.get("success") is True and legacy.get("result_count", 0) >= 1
         and "L000001" in result_ids(legacy),
         f"result_count={legacy.get('result_count')}，结果={result_ids(legacy)}")

    limited = search(status="all", limit=2)
    case("S9", skill, "limit 生效并报告总数", "返回 2 条且 result_count>2", len(limited.get("results") or []) == 2
         and limited.get("result_count", 0) > 2, f"返回={len(limited.get('results') or [])}，result_count={limited.get('result_count')}")

    afternoon = search(item_type="lost", status="all", date_from="2026-11-25T12:00:00+08:00", date_to="2026-11-25T18:00:00+08:00")
    case("S10", skill, "半天时间范围的查询兼顾仅日期记录",
         f"命中 L000001（11-25 14:30）与仅登记日期的 {lost_ids['B']}（11-25），不含 11-24 的 {lost_ids['A']}",
         sorted(result_ids(afternoon)) == sorted(["L000001", lost_ids["B"]]),
         f"结果={result_ids(afternoon)}，result_count={afternoon.get('result_count')}")


# ---------------------------------------------------------------------------
# V：verify-claim
# ---------------------------------------------------------------------------

CLAIMS_FILE = TEST_DIR / "claims.json"


def check_verify(lost_ids: dict, found_ids: dict) -> None:
    skill = "verify-claim"

    def claim(**extra):
        return run("verify_claim.py", {"data_mode": "test", **extra})

    first = claim(found_item_id=found_ids["A"])
    data, output = first[1], first[2]
    case("V1", skill, "获取验证问题（不含答案）", "status=verification_required，2 个问题，剩余 5 次，输出无 answer 字段",
         data.get("status") == "verification_required" and len(data.get("questions") or []) == 2
         and data.get("remaining_attempts") == 5 and not leak_keys(data)
         and _MOCK_A1 not in output and _MOCK_A2 not in output,
         f"status={data.get('status')}，问题数={len(data.get('questions') or [])}，剩余={data.get('remaining_attempts')}，"
         f"私有字段={sorted(leak_keys(data)) or '无'}")

    before = len(load(CLAIMS_FILE, []))
    submitted = claim(found_item_id=found_ids["A"], lost_item_id=lost_ids["A"],
                      answers=[_MOCK_A1, _MOCK_A2], claimant_alias="模拟认领人甲", confirm=True)
    data = submitted[1]
    record_claim = data.get("claim") or {}
    claim_id = str(record_claim.get("id") or "")
    stored = find(load(CLAIMS_FILE, []), claim_id)
    raw_claims = CLAIMS_FILE.read_text(encoding="utf-8")
    found_record = find(load(FOUND_FILE, []), found_ids["A"]) or {}
    case("V2", skill, "提交答案后生成待人工审核记录", "status=pending_human_review；C 开头编号已落盘；"
         "归属=not_determined；claims.json 无 answer 字段与答案原文；拾物状态仍为 open",
         data.get("status") == "pending_human_review" and claim_id.startswith("C") and stored is not None
         and record_claim.get("ownership_determination") == "not_determined"
         and '"answer' not in raw_claims and _MOCK_A1 not in raw_claims and _MOCK_A2 not in raw_claims
         and found_record.get("status") == "open",
         f"status={data.get('status')}，申请编号={claim_id or error_code(data)}，落盘={'是' if stored else '否'}，"
         f"得分={record_claim.get('verification_score')}，归属={record_claim.get('ownership_determination')}，"
         f"拾物状态={found_record.get('status')}，得分100={'是' if record_claim.get('verification_score') == 100.0 else '否'}")

    no_confirm = claim(found_item_id=found_ids["A"], answers=[_MOCK_A1, _MOCK_A2])
    case("V3", skill, "未传 confirm:true 时拒绝写入", "error.code=confirmation_required，认领记录数不变",
         error_code(no_confirm[1]) == "confirmation_required" and len(load(CLAIMS_FILE, [])) == before + 1,
         f"error.code={error_code(no_confirm[1])}，认领记录数={len(load(CLAIMS_FILE, []))}")

    wrong_count = claim(found_item_id=found_ids["A"], answers=["只有一个回答"], confirm=True)
    case("V4", skill, "答案数量不符被拒绝", "error.code=invalid_answers", error_code(wrong_count[1]) == "invalid_answers",
         f"error.code={error_code(wrong_count[1])}")

    bad_alias = claim(found_item_id=found_ids["A"], answers=[_MOCK_A1, _MOCK_A2], claimant_alias="模拟13800138000", confirm=True)
    case("V5", skill, "称呼含疑似手机号被拒绝", "error.code=sensitive_data_rejected",
         error_code(bad_alias[1]) == "sensitive_data_rejected", f"error.code={error_code(bad_alias[1])}")

    returned = claim(found_item_id="F000002")
    case("V6", skill, "已归还物品不能发起认领", "error.code=item_not_claimable", error_code(returned[1]) == "item_not_claimable",
         f"error.code={error_code(returned[1])}")

    absent = claim(found_item_id="F999999")
    lost_as_found = claim(found_item_id="L000001")
    missing = claim()
    case("V7", skill, "编号校验", "不存在→item_not_found；L 编号当拾物→item_not_found；缺编号→missing_found_item",
         error_code(absent[1]) == "item_not_found" and error_code(lost_as_found[1]) == "item_not_found"
         and error_code(missing[1]) == "missing_found_item",
         f"F999999→{error_code(absent[1])}；L000001 当拾物→{error_code(lost_as_found[1])}；缺编号→{error_code(missing[1])}")

    no_feature = claim(found_item_id=found_ids["B"])
    case("V8", skill, "无隐藏验证特征时转人工", "error.code=verification_not_available",
         error_code(no_feature[1]) == "verification_not_available", f"error.code={error_code(no_feature[1])}")

    outcomes = []
    for _ in range(4):
        attempt = claim(found_item_id=found_ids["A"], answers=["错误回答一", "错误回答二"], claimant_alias="模拟认领人乙", confirm=True)
        outcomes.append(str(attempt[1].get("status") or error_code(attempt[1])))
    sixth = claim(found_item_id=found_ids["A"], answers=["错误回答一", "错误回答二"], claimant_alias="模拟认领人丙", confirm=True)
    questions_after = claim(found_item_id=found_ids["A"])[1]
    low_score_attempts = len(load(CLAIMS_FILE, [])) == before + 5
    case("V9", skill, "24 小时内最多 5 次验证", "第 2–5 次返回 pending_human_review；第 6 次→verification_attempt_limit_reached；"
         "之后剩余次数=0；低分同样不自动拒绝",
         outcomes == ["pending_human_review"] * 4 and error_code(sixth[1]) == "verification_attempt_limit_reached"
         and questions_after.get("remaining_attempts") == 0 and low_score_attempts,
         f"第2–5次={outcomes}；第6次→{error_code(sixth[1])}；剩余次数={questions_after.get('remaining_attempts')}，"
         f"认领记录数={len(load(CLAIMS_FILE, []))}")

    short_number = found_ids["A"][1:].lstrip("0")
    short = claim(found_item_id=f"F{short_number}")
    case("V10", skill, "短编号自动补足", f"found_item_id=F{short_number} 等价于 {found_ids['A']}",
         short[1].get("success") is True and short[1].get("status") == "verification_required",
         f"F{short_number}→{error_code(short[1]) if not short[1].get('success') else short[1].get('status')}")

    formal = run("verify_claim.py", {"data_mode": "formal", "found_item_id": found_ids["A"]})[1]
    formal_items = [
        entry.get("item") or {}
        for entry in (run("search_items.py", {
            "data_mode": "formal", "item_type": "found",
            "item_id": found_ids["A"], "status": "all",
        })[1].get("results") or [])
    ]
    formal_owns = bool(formal_items) and all(
        item.get("data_label") == "正式登记数据" for item in formal_items
    )
    case("V11", skill, "正式与测试数据不混用",
         "formal 命中该编号时 data_label=正式登记数据；未命中时 verify→item_not_found",
         formal_owns or (not formal_items and error_code(formal) == "item_not_found"),
         f"formal 命中={len(formal_items)}，labels={sorted({item.get('data_label') for item in formal_items}) or '无'}，"
         f"verify→{error_code(formal) if not formal.get('success') else formal.get('status')}")


# ---------------------------------------------------------------------------
# A：analyze-items
# ---------------------------------------------------------------------------

def check_analyze() -> None:
    skill = "analyze-items"
    suffixes = ("", "_categories", "_locations", "_daily", "_returns", "_campuses")
    lost_records = load(LOST_FILE, [])
    found_records = load(FOUND_FILE, [])
    notifications = load(TEST_DIR / "notifications.json", [])
    aliases = {record.get("contact_alias") for record in lost_records + found_records} - {None, ""}
    secrets = [_MOCK_A1, _MOCK_A2]

    def outputs(stem: str) -> list[Path]:
        return [REPORTS_DIR / f"{stem}{suffix}.png" for suffix in suffixes] + [
            REPORTS_DIR / f"{stem}.json", REPORTS_DIR / f"{stem}.md"]

    stem = "integration_test_test"
    data = run("analyze_items.py", {"data_mode": "test", "output_name": f"{stem}.png"})[1]
    files = outputs(stem)
    missing = [path.name for path in files if not path.is_file() or path.stat().st_size == 0]
    markdown = (REPORTS_DIR / f"{stem}.md").read_text(encoding="utf-8") if (REPORTS_DIR / f"{stem}.md").is_file() else ""
    report_text = text_of(data)
    totals = data.get("totals") or {}
    consistent = (totals.get("lost") == len(lost_records) and totals.get("found") == len(found_records)
                  and (data.get("match_stats") or {}).get("notification_count") == len(notifications)
                  and f"| 失物记录 | {len(lost_records)} 条 |" in markdown
                  and f"| 拾物记录 | {len(found_records)} 条 |" in markdown)
    leaked = any(secret in report_text or secret in markdown for secret in secrets) or any(
        alias in report_text or alias in markdown for alias in aliases)
    case("A1", skill, "test 模式分析报告（含模拟数据声明）", "8 个产出文件存在且非空；JSON/MD 数字与数据文件一致；"
         "含「模拟数据声明」；不含联系方式与验证答案",
         data.get("success") is True and data.get("data_mode") == "test" and not missing and consistent
         and "模拟数据声明" in markdown and "不代表深圳大学真实失物情况" in markdown and not leaked,
         f"status={data.get('status')}，缺失/空文件={missing or '无'}，数字一致={'是' if consistent else '否'}，"
         f"模拟声明={'有' if '模拟数据声明' in markdown else '无'}，隐私泄露={'是' if leaked else '否'}，"
         f"totals={totals}")

    stem = "integration_test_formal"
    data = run("analyze_items.py", {"data_mode": "formal", "output_name": f"{stem}.png"})[1]
    files = outputs(stem)
    missing = [path.name for path in files if not path.is_file() or path.stat().st_size == 0]
    markdown = (REPORTS_DIR / f"{stem}.md").read_text(encoding="utf-8") if (REPORTS_DIR / f"{stem}.md").is_file() else ""
    totals = data.get("totals") or {}
    expected_lost = len(load(FORMAL_DIR / "lost_items.json", []))
    expected_found = len(load(FORMAL_DIR / "found_items.json", []))
    empty_formal = expected_lost == 0 and expected_found == 0
    case("A2", skill, "formal 模式按正式数据统计，不编造", "成功产出 8 个文件；totals 与正式库一致；"
         "标注「数据范围说明」而非「模拟数据声明」；正式库为空时含「暂无数据」",
         data.get("success") is True and data.get("data_mode") == "formal" and not missing
         and totals.get("lost") == expected_lost and totals.get("found") == expected_found
         and "数据范围说明" in markdown and "模拟数据声明" not in markdown
         and (not empty_formal or "暂无数据" in markdown),
         f"status={data.get('status')}，缺失/空文件={missing or '无'}，totals={totals}，"
         f"正式库={expected_lost}/{expected_found}，模拟声明={'有' if '模拟数据声明' in markdown else '无'}")

    traversal = run("analyze_items.py", {"data_mode": "test", "output_name": "../escape.png"})[1]
    not_png = run("analyze_items.py", {"data_mode": "test", "output_name": "report.jpg"})[1]
    case("A3", skill, "输出文件名校验", "../escape.png 与 report.jpg 均→invalid_output_name",
         error_code(traversal) == "invalid_output_name" and error_code(not_png) == "invalid_output_name",
         f"../escape.png→{error_code(traversal)}；report.jpg→{error_code(not_png)}")

    signatures = {path.name: path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
                  for path in outputs("integration_test_test") if path.suffix == ".png"}
    case("A4", skill, "PNG 文件有效性", "6 张 PNG 均有合法文件头", bool(signatures) and all(signatures.values()),
         f"合法={sum(signatures.values())}/{len(signatures)}")


# ---------------------------------------------------------------------------
# D：技能文档与脚本一致性
# ---------------------------------------------------------------------------

def check_docs() -> None:
    register_docs = "\n".join((SKILL_ROOT / name / "SKILL.md").read_text(encoding="utf-8")
                              for name in ("register-lost", "register-found"))
    legacy_examples = ("`category: 数码产品`", "`category: 服饰箱包`", '"category":"数码产品"', '"category":"服饰箱包"')
    still_legacy = [example for example in legacy_examples if example in register_docs]
    case("D1", "register-lost/register-found", "登记技能的类目示例与知识库一致",
         "示例与调用命令使用标准类目名「电子产品」「箱包」，不再以「数码产品」「服饰箱包」作为取值",
         "`category: 电子产品`" in register_docs and "`category: 箱包`" in register_docs and not still_legacy,
         "仍作为取值的旧名：" + ("、".join(still_legacy) or "无"))

    match_doc = (SKILL_ROOT / "match-items" / "SKILL.md").read_text(encoding="utf-8")
    case("D2", "match-items", "匹配规则说明与脚本一致",
         "地点分项=校区40%/区域20%/建筑30%/楼层10%；同大类不同子类=0.5；分项字段为 building_similarity",
         "40%" in match_doc and "building_similarity" in match_doc
         and "35%" not in match_doc and "place_similarity" not in match_doc
         and "为 0.8：类别一致但子类不同" not in match_doc,
         f"含 35%={'是' if '35%' in match_doc else '否'}，含 place_similarity={'是' if 'place_similarity' in match_doc else '否'}，"
         f"含 building_similarity={'是' if 'building_similarity' in match_doc else '否'}，"
         f"含 0.8 子类说明={'是' if '为 0.8：类别一致但子类不同' in match_doc else '否'}")

    search_doc = (SKILL_ROOT / "search-items" / "SKILL.md").read_text(encoding="utf-8")
    case("D3", "search-items", "类目示例与知识库一致", "以标准类目名作为示例，不以旧版类目名作为示例",
         "如电子产品" in search_doc and "如数码产品" not in search_doc,
         f"示例仍用旧名「数码产品」={'是' if '如数码产品' in search_doc else '否'}")

    verify_doc = (SKILL_ROOT / "verify-claim" / "SKILL.md").read_text(encoding="utf-8")
    case("D4", "verify-claim", "编号说明与脚本行为一致", "说明脚本会自动补足短编号，且不再写「脚本要求六位编号」",
         "脚本会自动" in verify_doc and "短编号" in verify_doc and "脚本要求六位编号" not in verify_doc,
         f"仍写「脚本要求六位编号」={'是' if '脚本要求六位编号' in verify_doc else '否'}，"
         f"已说明自动补足={'是' if '脚本会自动' in verify_doc and '短编号' in verify_doc else '否'}")


# ---------------------------------------------------------------------------
# X：跨技能一致性
# ---------------------------------------------------------------------------

def seed_baseline() -> None:
    """把 tests/data/（模拟数据专用目录）重置为确定基线，使每次运行结果可复现。

    基线与 README 示例一致：L000001↔F000001 为同一部模拟手机，F000002 为已归还背包，
    另有 1 条候选匹配通知。全部为模拟数据，不涉及真实师生信息。
    """
    created = "2026-11-26T12:00:00+08:00"

    def lost(item_id, **extra):
        return {"id": item_id, "type": "lost", "status": "open", "image_path": "",
                "contact_alias": "未提供（由人工线下联络）", "data_label": MOCK_LABEL,
                "created_at": created, "updated_at": created, **extra}

    phone_location = {"campus": "粤海校区", "zone": "图书馆区", "place": "汇典楼", "floor": ""}
    lost_records = [lost(
        "L000001", category="电子产品", subcategory="手机", color="黑色", brand="iPhone",
        location=phone_location, event_time="2026-11-25T14:30:00+08:00",
        description="2026年11月25日14:30在粤海校区图书馆丢失一部黑色iPhone手机，带有透明保护壳。",
    )]
    found_records = [
        {**lost("F000001", contact_alias="模拟拾主甲"), "type": "found",
         "category": "电子产品", "subcategory": "手机", "color": "黑色", "brand": "iPhone",
         "location": phone_location, "event_time": "2026-11-25T15:10:00+08:00",
         "description": "2026年11月25日15:10在粤海校区图书馆拾到一部黑色iPhone手机，带有透明保护壳。"},
        {**lost("F000002", contact_alias="模拟拾主乙"), "type": "found", "status": "returned",
         "category": "箱包", "subcategory": "背包", "color": "蓝色", "brand": "Nike",
         "location": {"campus": "丽湖校区", "zone": "运动区", "place": "至快体育场", "floor": ""},
         "event_time": "2026-11-24T19:00:00+08:00",
         "description": "2026年11月24日19:00在丽湖校区体育场拾到一个蓝色Nike背包，外侧有灰色网袋。",
         "created_at": "2026-11-24T19:30:00+08:00", "updated_at": "2026-11-25T09:00:00+08:00",
         "returned_at": "2026-11-25T09:00:00+08:00"},
    ]
    notifications = [{
        "id": "N000001", "pair_key": "L000001:F000001", "lost_item_id": "L000001", "found_item_id": "F000001",
        "match_score": 98.09, "status": "pending_human_review", "ownership_determination": "not_determined",
        "created_at": created, "data_label": MOCK_LABEL,
    }]
    if FORMAL_DIR.resolve() == TEST_DIR.resolve():
        raise SystemExit("正式目录与测试目录相同，拒绝重置")
    (TEST_DIR / "private").mkdir(parents=True, exist_ok=True)
    for name, value in (
        ("lost_items.json", lost_records), ("found_items.json", found_records),
        ("claims.json", []), ("notifications.json", notifications), ("private/verification.json", {}),
    ):
        (TEST_DIR / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def formal_hashes() -> dict:
    paths = [FORMAL_DIR / name for name in (
        "lost_items.json", "found_items.json", "claims.json", "notifications.json", "private/verification.json")]
    return {str(path.relative_to(BASE_DIR)): digest(path) for path in paths}


def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else "unlabeled"
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", label):
        raise SystemExit("label 只能包含字母、数字、下划线和连字符")
    seed_baseline()

    before = formal_hashes()
    check_environment()
    lost_ids = check_register_lost()
    found_ids = check_register_found()
    if lost_ids.get("A") and lost_ids.get("B") and found_ids.get("A") and found_ids.get("B") and found_ids.get("C"):
        check_match(lost_ids, found_ids)
        check_search(lost_ids)
        check_verify(lost_ids, found_ids)
        check_analyze()
    else:
        case("X0", "全部", "登记前置用例成功", "后续用例可执行", False, "登记用例失败，后续用例未执行")
    check_docs()

    after = formal_hashes()
    case("X1", "全部", "正式数据 data/ 未被测试写入", "5 个正式数据文件哈希前后一致", before == after,
         "一致" if before == after else f"发生变化：{sorted(name for name in before if before[name] != after[name])}")
    case("X2", "全部", "命令行 JSON 输出为 UTF-8", "所有脚本输出无乱码", not ENCODING_ISSUES,
         "无乱码" if not ENCODING_ISSUES else "；".join(ENCODING_ISSUES))
    case("X3", "全部", "统一 JSON 输入输出格式", "成功=success/status/退出码0；失败=error.code/退出码1", not ENVELOPE_ISSUES,
         "全部符合" if not ENVELOPE_ISSUES else "；".join(ENVELOPE_ISSUES))

    passed = sum(1 for entry in RESULTS if entry["passed"])
    failed = [entry for entry in RESULTS if not entry["passed"]]
    summary = {
        "label": label, "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone(__import__("datetime").timedelta(hours=8))
        ).isoformat(timespec="seconds"),
        "python": sys.version.split()[0], "working_directory_for_calls": str(FOREIGN_CWD),
        "data_mode_for_writes": "test", "total": len(RESULTS), "passed": passed, "failed": len(failed),
        "failed_ids": [entry["id"] for entry in failed], "cases": RESULTS,
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    result_path = REPORTS_DIR / f"integration_test_results_{label}.json"
    result_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"标签={label}  总计={len(RESULTS)}  通过={passed}  失败={len(failed)}  失败项={summary['failed_ids']}")
    for entry in RESULTS:
        mark = "PASS" if entry["passed"] else "FAIL"
        print(f"[{mark}] {entry['id']:>4} | {entry['skill']:<32} | {entry['title']}")
        if not entry["passed"]:
            print(f"         预期：{entry['expected']}")
            print(f"         实际：{entry['actual']}")
    print(f"结果文件：{result_path}")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
