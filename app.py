"""荔园寻物通 2.0 —— 基于 Streamlit 的可视化网页。

设计原则：
1. 复用现有 JSON 数据与 Python 业务脚本，绝不重建业务数据库。
2. 所有按钮连接真实业务逻辑（直接 import scripts/ 下的业务函数）。
3. 不公开隐藏验证特征答案、不公开 contact_alias 等敏感信息。
4. 模型（Embedding / CLIP）不可用时明确显示降级状态。
5. 未配置大模型 API 时，不声称具备大模型对话与图像理解能力。
6. 网页默认仅在本机运行（localhost）。

运行方式（见 README.md）：
    streamlit run app.py
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import mimetypes
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

# 使 scripts/ 目录下的业务模块可被直接导入（脚本内部已支持相对/绝对两种导入回退）
BASE_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = BASE_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import streamlit as st


# ---------------------------------------------------------------------------
# 环境变量与访问控制（课堂测试口令）
# ---------------------------------------------------------------------------

def _load_env() -> None:
    """尽力加载 .env（python-dotenv 可选），并读取访问口令。"""
    try:
        from dotenv import load_dotenv

        load_dotenv(BASE_DIR / ".env")
    except Exception:
        pass


_load_env()

# 课堂测试访问口令：从环境变量 APP_ACCESS_PASSWORD 读取，严禁硬编码。
# 未配置（空/占位）时视为本地开发模式，跳过口令验证。
APP_ACCESS_PASSWORD = os.environ.get("APP_ACCESS_PASSWORD", "").strip()
_ACCESS_REQUIRED = bool(APP_ACCESS_PASSWORD) and APP_ACCESS_PASSWORD not in {"change_me", "your_password_here"}


def _access_granted() -> bool:
    """访问控制：口令验证通过前，不渲染页面、不调用大模型、不操作数据库。"""
    if not _ACCESS_REQUIRED:
        return True
    if st.session_state.get("access_granted") is True:
        return True
    access_gate = st.empty()
    with access_gate.container():
        st.markdown("## 🔒 荔园寻物通 · 访问验证")
        st.caption("本系统用于课堂受限测试，请输入共享测试口令后进入。")
        password = st.text_input("测试口令", type="password", key="access_password_input")
        if st.button("验证并进入", type="primary"):
            if password and password == APP_ACCESS_PASSWORD:
                st.session_state["access_granted"] = True
                # 当前点击已经触发了一次脚本运行，直接继续渲染，避免再完整重跑一次。
                access_gate.empty()
                return True
            else:
                st.error("口令错误，请重试。")
    return False

# ---------------------------------------------------------------------------
# 业务脚本封装：直接复用现有脚本（不重建业务数据库）
# ---------------------------------------------------------------------------

from register_lost import register_lost as _register_lost
from register_found import register_found as _register_found
from match_items import match_items as _match_items
from search_items import search_items as _search_items
from analyze_items import analyze_items as _analyze_items
from verify_claim import verify_claim as _verify_claim
from claim_review import handler as _claim_review_handler
from smart_questioning import smart_questioning as _smart_questioning
from auto_match import auto_match as _auto_match
from duplicate_check import scan as _duplicate_scan
from agent import run_agent as _run_agent
from agent_tools import execute_pending_action as _execute_pending_action

from common import (
    BusinessError,
    LOCAL_TZ,
    data_path,
    load_json,
    load_category_knowledge,
    load_campus_knowledge,
    normalize_text,
    now_iso,
)

# 模型状态（Embedding 与 CLIP 图片匹配）
try:
    from text_embedding import embedding_status as _embedding_status
except Exception:  # noqa: BLE001
    _embedding_status = None

try:
    import image_matching as _image_backend

    def _clip_status() -> dict:
        return _image_backend.backend_status()
except Exception:  # noqa: BLE001
    _image_backend = None

    def _clip_status() -> dict:
        return {"available": False, "model": "openai/clip-vit-base-patch32", "error": "图片匹配依赖未安装"}


# 数据模式：默认 formal（真实登记写入 data/）。可通过环境变量 LIYUAN_DATA_MODE=test
# 切换到测试模式（写入 tests/data/，用于演示与验证，不污染正式数据）。
DATA_MODE = os.environ.get("LIYUAN_DATA_MODE", "formal")
if DATA_MODE not in {"formal", "test"}:
    DATA_MODE = "formal"


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------


def _call_business(fn, payload: dict) -> dict:
    """统一调用业务函数并捕获 BusinessError，返回结构化结果。"""
    try:
        result = fn(payload)
        return {"ok": True, "result": result}
    except BusinessError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message}}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": {"code": "internal_error", "message": f"{type(exc).__name__}: {exc}"}}


@st.cache_data(ttl=10)
def _cached_load_json(rel_path: str, default):
    """带缓存的 JSON 读取（用于首页统计数据与查询选项）。"""
    return load_json(BASE_DIR / rel_path, default)


def _records(kind: str) -> list[dict]:
    """读取当前数据模式的公开记录（kind: lost/found）。"""
    filename = "lost_items.json" if kind == "lost" else "found_items.json"
    return _cached_load_json(_data_rel_path(filename), [])


def _claims() -> list[dict]:
    return _cached_load_json(_data_rel_path("claims.json"), [])


def _notifications() -> list[dict]:
    return _cached_load_json(_data_rel_path("notifications.json"), [])


def _data_rel_path(filename: str) -> str:
    """根据 DATA_MODE 返回相对于项目根的数据文件路径。"""
    if DATA_MODE == "test":
        return f"tests/data/{filename}"
    return f"data/{filename}"


def _categories() -> list[str]:
    knowledge = load_category_knowledge()
    return [group["name"] for group in knowledge["categories"]]


def _campuses() -> list[str]:
    return list(load_campus_knowledge()["campus_names"].values())


def _item_id_options(kind: str, status_filter: str | None = None) -> list[str]:
    """列出可用的物品编号（用于匹配/认领下拉选择）。"""
    ids = []
    for record in _records(kind):
        if status_filter and record.get("status") != status_filter:
            continue
        ids.append(record.get("id", ""))
    return ids


def _public_record_display(record: dict) -> str:
    """生成物品记录的公开摘要文本（不含 contact_alias 与隐藏验证信息）。"""
    location = record.get("location") or {}
    parts = [
        record.get("id", ""),
        record.get("category", ""),
        record.get("subcategory", ""),
        record.get("color", ""),
        record.get("brand", ""),
        location.get("campus", ""),
        location.get("zone", ""),
        location.get("place", ""),
        location.get("floor", ""),
        record.get("event_time", ""),
        record.get("status", ""),
    ]
    return " ".join(str(p) for p in parts if p)


def _safe(value, fallback: str = "—") -> str:
    """转义公开字段，避免记录内容进入自定义 HTML 时破坏页面。"""
    text = str(value).strip() if value is not None else ""
    return html.escape(text or fallback)


def _category_emoji(record: dict) -> str:
    text = f"{record.get('category', '')} {record.get('subcategory', '')}".lower()
    mapping = [
        (("耳机", "音频"), "🎧"),
        (("充电", "电源"), "🔋"),
        (("手机", "电子", "数码"), "📱"),
        (("电脑", "平板"), "💻"),
        (("卡", "证件"), "🪪"),
        (("雨伞", "伞"), "☂️"),
        (("眼镜",), "👓"),
        (("水杯", "杯"), "🥤"),
        (("背包", "箱包", "钱包"), "🎒"),
        (("钥匙",), "🔑"),
        (("书", "文具"), "📚"),
        (("衣", "服饰"), "🧥"),
    ]
    for keywords, emoji in mapping:
        if any(keyword in text for keyword in keywords):
            return emoji
    return "📦"


def _file_data_uri(rel_path: str) -> str:
    """将项目目录内的安全图片转为可内嵌的数据 URI。"""
    rel = str(rel_path or "").strip()
    if not rel:
        return ""
    try:
        path = (BASE_DIR / rel).resolve()
        path.relative_to(BASE_DIR.resolve())
        if not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
            return ""
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        if mime not in {"image/jpeg", "image/png", "image/webp"}:
            return ""
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{encoded}"
    except (OSError, ValueError):
        return ""


def _image_data_uri(record: dict) -> str:
    """只展示登记记录实际关联的图片，不使用生成图模拟实物。"""
    return _file_data_uri(str(record.get("image_path") or ""))


def _save_uploaded_image(uploaded) -> str:
    """以内容哈希保存真实上传图片，避免同名文件互相覆盖。"""
    if uploaded is None:
        return ""
    content = bytes(uploaded.getbuffer())
    suffix = Path(uploaded.name).suffix.lower()
    safe_stem = re.sub(r"[^0-9A-Za-z_-]+", "-", Path(uploaded.name).stem).strip("-") or "item"
    digest = hashlib.sha256(content).hexdigest()[:12]
    images_dir = BASE_DIR / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    destination = images_dir / f"{safe_stem[:48]}-{digest}{suffix}"
    if not destination.exists():
        destination.write_bytes(content)
    return destination.relative_to(BASE_DIR).as_posix()


def _status_text(status: str) -> tuple[str, str]:
    labels = {
        "open": ("待认领", ""),
        "returned": ("已归还", "returned"),
        "revoked": ("已撤销", "returned"),
    }
    return labels.get(status, (_safe(status), ""))


def _format_event_time(value) -> str:
    """把数据库 ISO 时间转换为适合页面阅读的北京时间文本。"""
    raw = str(value or "").strip()
    if not raw:
        return "时间未注明"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    if "T" not in raw and " " not in raw:
        return parsed.strftime("%Y年%m月%d日")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(LOCAL_TZ)
    return parsed.strftime("%Y年%m月%d日 %H:%M")


def _item_card_html(record: dict, relevance: float | None = None) -> str:
    """生成信息流物品卡；公开字段均先转义。"""
    location = record.get("location") or {}
    title = record.get("subcategory") or record.get("category") or "未分类物品"
    color = record.get("color") or "颜色未注明"
    type_label = "失物" if record.get("type") == "lost" else "拾物"
    time_label = "丢失时间" if record.get("type") == "lost" else "拾到时间"
    event_time = _format_event_time(record.get("event_time"))
    status_label, status_class = _status_text(str(record.get("status") or "open"))
    image_uri = _image_data_uri(record)
    if image_uri:
        media = f'<img src="{image_uri}" alt="{_safe(title)}">'
    else:
        media = (
            f'<div class="no-item-photo" aria-label="{_safe(title)}暂无实物图">'
            f'<span>{_category_emoji(record)}</span><small>暂无实物图</small></div>'
        )
    relevance_html = ""
    if relevance is not None and relevance < 0.9995:
        relevance_html = f" · 相关度 {relevance:.2f}"
    return f"""
    <article class="item-card">
        <div class="item-media">{media}</div>
        <div class="item-body">
            <div class="item-topline">
                <div class="item-title">{_safe(color)}{_safe(title)}</div>
                <span class="card-arrow">›</span>
            </div>
            <div class="item-meta">
                <span class="meta-pin">⌖</span> {_safe(location.get('campus'))}<br>
                <span>▣</span> {_safe(time_label)}：{_safe(event_time)}{relevance_html}
            </div>
            <div class="item-id">{_safe(type_label)} · {_safe(record.get('id'))} · {status_label}</div>
        </div>
    </article>
    """


def _navigate(page: str, found_id: str | None = None) -> None:
    """供卡片和快捷按钮切换主页面。"""
    st.session_state["active_page"] = page
    st.session_state.pop("top_navigation", None)
    if found_id:
        st.session_state["prefill_claim_found_id"] = found_id


def _render_item_grid(entries: list[dict], *, show_actions: bool = True) -> None:
    """将记录或查询结果渲染为响应式三列信息流。"""
    for start in range(0, len(entries), 3):
        columns = st.columns(3, gap="medium")
        for column, entry in zip(columns, entries[start:start + 3]):
            record = entry.get("item", entry)
            relevance = entry.get("relevance") if "item" in entry else None
            with column:
                card_key = re.sub(r"[^0-9A-Za-z_-]", "_", str(record.get("id") or start))
                with st.container(key=f"item_card_{card_key}"):
                    st.markdown(_item_card_html(record, relevance), unsafe_allow_html=True)
                    if show_actions and record.get("type") == "found" and record.get("status") == "open":
                        st.button(
                            "查看并认领",
                            key=f"claim_{card_key}_{start}",
                            use_container_width=True,
                            on_click=_navigate,
                            args=("认领中心", record.get("id")),
                        )
                    else:
                        st.button(
                            "进入智能匹配",
                            key=f"match_{card_key}_{start}",
                            use_container_width=True,
                            on_click=_navigate,
                            args=("智能匹配",),
                        )


# ---------------------------------------------------------------------------
# 页面配置与主题（绿色 + 白色，体现深圳大学校园特色）
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="荔园寻物通 2.0",
    page_icon="🍃",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# 自定义 CSS：方案 D「失物招领信息流」
st.markdown(
    """
    <style>
    :root {
        --forest: #176B4D;
        --forest-dark: #0E523A;
        --leaf: #E9F4EE;
        --orange: #F28C28;
        --orange-soft: #FFF1E2;
        --ink: #17231D;
        --muted: #68756E;
        --line: #E4EAE6;
        --canvas: #F7F9F7;
    }
    .stApp {
        background:
            radial-gradient(circle at 8% 0%, rgba(23, 107, 77, 0.06), transparent 28rem),
            #F7F9F7;
        color: var(--ink);
    }
    [data-testid="stAppViewContainer"] > .main .block-container {
        max-width: 1320px;
        padding-top: 1.25rem;
        padding-bottom: 4rem;
    }
    [data-testid="stHeader"] {
        background: rgba(247, 249, 247, 0.86);
        backdrop-filter: blur(14px);
    }
    h1, h2, h3, p, label, button, input, textarea {
        font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    }
    h1, h2, h3 { color: var(--ink); }
    .brand-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
        padding: 0.35rem 0 0.85rem;
        border-bottom: 1px solid var(--line);
        margin-bottom: 0.75rem;
    }
    .brand-lockup {
        display: flex;
        align-items: center;
        gap: 0.75rem;
    }
    .brand-mark {
        width: 42px;
        height: 42px;
        display: grid;
        place-items: center;
        border-radius: 13px;
        background: var(--forest);
        color: #fff;
        font-size: 1.35rem;
        box-shadow: 0 8px 20px rgba(23, 107, 77, 0.18);
    }
    .brand-name {
        font-size: 1.35rem;
        font-weight: 800;
        letter-spacing: 0.03em;
        color: var(--forest-dark);
    }
    .brand-note {
        color: var(--muted);
        font-size: 0.88rem;
    }
    .top-kicker {
        color: var(--forest);
        background: var(--leaf);
        border-radius: 999px;
        padding: 0.38rem 0.72rem;
        font-size: 0.78rem;
        font-weight: 700;
    }
    .app-banner {
        background: transparent;
        padding: 1.1rem 0 0.75rem;
        margin-bottom: 0.35rem;
    }
    .app-banner h1 {
        color: var(--ink) !important;
        margin: 0;
        font-size: clamp(1.75rem, 3vw, 2.55rem);
        font-weight: 850;
        letter-spacing: -0.03em;
    }
    .app-banner .subtitle {
        color: var(--muted);
        font-size: 1rem;
        margin-top: 0.42rem;
    }
    .hero-panel {
        background: linear-gradient(125deg, #0E5D41 0%, #1D7957 58%, #2F9069 100%);
        border-radius: 24px;
        color: white;
        padding: clamp(1.4rem, 4vw, 2.5rem);
        margin: 0.8rem 0 1rem;
        position: relative;
        overflow: hidden;
        box-shadow: 0 18px 42px rgba(18, 89, 63, 0.18);
    }
    .hero-panel::after {
        content: "";
        position: absolute;
        width: 300px;
        height: 300px;
        right: -90px;
        top: -140px;
        border-radius: 50%;
        background: rgba(255,255,255,0.08);
    }
    .hero-eyebrow {
        color: #CDE8DA;
        font-size: 0.82rem;
        font-weight: 750;
        letter-spacing: 0.12em;
    }
    .hero-panel h1 {
        color: white !important;
        margin: 0.35rem 0 0.55rem;
        font-size: clamp(1.8rem, 4vw, 3rem);
        letter-spacing: -0.04em;
    }
    .hero-panel p {
        color: rgba(255,255,255,0.82);
        max-width: 42rem;
        margin: 0;
        font-size: 1rem;
    }
    .stat-card {
        background: #fff;
        border: 1px solid var(--line);
        border-radius: 16px;
        padding: 1rem 1.1rem;
        margin-bottom: 0.7rem;
        box-shadow: 0 8px 24px rgba(31, 64, 48, 0.05);
    }
    .stat-card .num {
        font-size: 1.65rem;
        font-weight: 850;
        color: var(--forest-dark);
        line-height: 1.1;
    }
    .stat-card .label {
        color: var(--muted);
        font-size: 0.82rem;
        margin-top: 0.3rem;
    }
    .degrade-box {
        background: var(--orange-soft);
        border: 1px solid #F7D8B7;
        border-radius: 14px;
        padding: 0.85rem 1rem;
        color: #8A4B0F;
        font-size: 0.9rem;
        margin: 0.6rem 0 1rem;
    }
    .ok-box {
        background: var(--leaf);
        border: 1px solid #CBE4D6;
        border-radius: 14px;
        padding: 0.85rem 1rem;
        color: var(--forest-dark);
        font-size: 0.9rem;
        margin: 0.6rem 0 1rem;
    }
    .section-title {
        color: var(--ink);
        font-weight: 850;
        font-size: 1.2rem;
        margin: 1.35rem 0 0.7rem;
        border-left: 5px solid var(--orange);
        padding-left: 0.65rem;
    }
    .item-card {
        background: #fff;
        border: 1px solid var(--line);
        border-radius: 18px;
        overflow: hidden;
        min-height: 385px;
        box-shadow: 0 10px 30px rgba(31, 64, 48, 0.06);
        transition: transform 160ms ease, box-shadow 160ms ease;
    }
    .item-card:hover {
        transform: translateY(-3px);
        box-shadow: 0 16px 36px rgba(31, 64, 48, 0.11);
    }
    .item-media {
        height: 220px;
        width: 100%;
        object-fit: cover;
        display: grid;
        place-items: center;
        background: linear-gradient(145deg, #EAF4EE, #F8FBF9);
        font-size: 4.5rem;
    }
    .item-media img {
        width: 100%; height: 100%; object-fit: cover; display: block;
    }
    .item-body { padding: 1rem 1rem 1.05rem; }
    .item-topline { display:flex; align-items:center; justify-content:space-between; gap:0.7rem; }
    .item-title { color:var(--ink); font-size:1.08rem; font-weight:800; line-height:1.35; }
    .status-badge {
        white-space: nowrap; border-radius:999px; padding:0.28rem 0.58rem;
        background:var(--orange-soft); color:#B85B08; font-size:0.75rem; font-weight:750;
    }
    .status-badge.returned { background:var(--leaf); color:var(--forest-dark); }
    .item-meta { color:var(--muted); font-size:0.82rem; line-height:1.7; margin-top:0.55rem; }
    .item-id { color:#8A958F; font-size:0.75rem; margin-top:0.45rem; }
    .privacy-strip {
        display:flex; gap:0.55rem; align-items:flex-start; padding:0.9rem 1rem;
        background:#fff; border:1px solid var(--line); border-radius:14px; color:var(--muted); font-size:0.88rem;
    }
    div[data-testid="stButton"] > button[kind="primary"] {
        background: var(--forest);
        border-color: var(--forest);
        border-radius: 12px;
        min-height: 2.8rem;
        font-weight: 750;
    }
    div[data-testid="stButton"] > button[kind="secondary"] {
        border-color: #CBD8D0;
        border-radius: 12px;
        min-height: 2.8rem;
        color: var(--forest-dark);
        font-weight: 700;
        background: #fff;
    }
    /* 对话布局：助手靠左，用户靠右。使用 Streamlit 稳定的 chat test-id，
       :has 由当前 Chromium/Safari/Firefox 版本支持。 */
    [data-testid="stChatMessage"] {
        width: fit-content;
        max-width: min(78%, 980px);
        border-radius: 18px;
        padding: 0.35rem 0.7rem;
        margin-bottom: 0.65rem;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
        margin-left: 0;
        margin-right: auto;
        background: #FFF8EE;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
        margin-left: auto;
        margin-right: 0;
        flex-direction: row-reverse;
        background: #F2F4F5;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {
        text-align: right;
    }
    div[data-testid="stForm"], [data-testid="stVerticalBlockBorderWrapper"] {
        border-color: var(--line) !important;
        border-radius: 18px !important;
    }
    div[data-baseweb="input"] > div,
    div[data-baseweb="select"] > div,
    textarea {
        border-radius: 12px !important;
    }
    [data-testid="stPills"] button {
        font-weight: 700;
        border-radius: 999px !important;
    }
    [data-testid="stSidebar"] {
        background-color: #F0F6F2;
    }
    [data-testid="stSidebar"] h3 { color: var(--forest-dark); }
    @media (max-width: 760px) {
        [data-testid="stAppViewContainer"] > .main .block-container { padding-left:1rem; padding-right:1rem; }
        .brand-note, .top-kicker { display:none; }
        .item-card { min-height: 350px; }
        .item-media { height: 190px; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 首页大图只在真正进入首页时加载。智能助手和登录跳转不再传输 1.7 MB 图片。
st.markdown(
    """
    <style>
    :root {
        --lychee-red: #C94548;
        --lychee-red-dark: #AF3438;
        --lychee-green: #176942;
        --lychee-green-dark: #0C5032;
        --warm-white: #FFFCF8;
        --warm-line: #EEE7E0;
        --warm-muted: #686862;
    }
    .stApp {
        background: var(--warm-white);
    }
    [data-testid="stHeader"], [data-testid="stSidebarCollapsedControl"] {
        display: none !important;
    }
    div[data-testid="stElementContainer"]:has(style) {
        display: none !important;
    }
    [data-testid="stAppViewContainer"] > .main .block-container {
        max-width: 1480px;
        padding-top: 0.35rem;
        padding-left: 2rem;
        padding-right: 2rem;
    }
    div[data-testid="stMainBlockContainer"] {
        max-width: 1480px !important;
        padding-top: 0 !important;
        padding-left: 2rem !important;
        padding-right: 2rem !important;
    }
    .brand-bar {
        min-height: 65px;
        height: 65px;
        box-sizing: border-box;
        padding: 0;
        margin: 0;
        border-bottom: 1px solid var(--warm-line);
        display: grid;
        grid-template-columns: minmax(230px, 1fr) auto minmax(230px, 1fr);
        align-items: center;
        gap: 1.25rem;
    }
    .brand-lockup { gap: 0.55rem; }
    .brand-fruit {
        width: 64px;
        height: 50px;
        overflow: hidden;
        flex: 0 0 auto;
    }
    .brand-fruit img {
        width: 230px;
        height: 75px;
        object-fit: cover;
        object-position: left top;
        display: block;
        -webkit-mask-image: radial-gradient(ellipse at 25% 45%, #000 42%, transparent 78%);
        mask-image: radial-gradient(ellipse at 25% 45%, #000 42%, transparent 78%);
    }
    .brand-fruit-lite {
        width: 48px;
        height: 48px;
        border-radius: 50%;
        display: flex !important;
        align-items: center;
        justify-content: center;
        color: #fff;
        background: radial-gradient(circle at 34% 28%, #EF7778 0 12%, #C94548 46%, #A92F34 100%);
        box-shadow: inset -5px -6px 10px rgba(91, 18, 22, 0.18);
        font-size: 1.35rem;
        font-weight: 900;
        font-family: "Noto Serif SC", "Songti SC", serif;
    }
    .brand-name { font-size: 1.34rem; line-height: 1; letter-spacing: 0.01em; }
    .brand-red { color: var(--lychee-red); }
    .brand-green { color: var(--lychee-green); }
    .top-nav {
        display: flex;
        align-items: center;
        justify-content: center;
        height: 65px;
        gap: clamp(1.15rem, 2.8vw, 2.8rem);
    }
    .top-nav a {
        color: #252525;
        text-decoration: none;
        font-size: 0.98rem;
        font-weight: 650;
        height: 65px;
        display: flex;
        align-items: center;
        position: relative;
        white-space: nowrap;
    }
    .top-nav a:hover, .top-nav a.active { color: var(--lychee-red); }
    .top-nav a.active::after {
        content: "";
        position: absolute;
        height: 3px;
        left: 0;
        right: 0;
        bottom: 3px;
        border-radius: 3px;
        background: var(--lychee-red);
    }
    .header-tools {
        min-width: 230px;
        display:flex;
        justify-content:flex-end;
        gap:1rem;
    }
    .header-tools a {
        color:var(--lychee-green);
        text-decoration:none;
        font-size:0.82rem;
        font-weight:700;
    }
    .header-tools a:hover { color:var(--lychee-red); }
    .hero-panel {
        height: 355px;
        box-sizing: border-box;
        border-radius: 0;
        margin: 0 -2rem 1.1rem;
        padding: 4.15rem 2rem 6.6rem;
        background: var(--warm-white) !important;
        background-size: cover;
        background-position: center;
        box-shadow: none;
        text-align: center;
        color: #2D2D2D;
        isolation: isolate;
    }
    .hero-panel::before {
        content:"";
        display:block;
        position:absolute;
        inset:0;
        z-index:-1;
        background:url("__HERO_URI__") center / cover no-repeat;
        opacity:0.88;
        -webkit-mask-image:linear-gradient(to bottom,#000 0%,#000 68%,transparent 100%);
        mask-image:linear-gradient(to bottom,#000 0%,#000 68%,transparent 100%);
    }
    .hero-panel::after {
        content:"";
        display:block;
        position:absolute;
        inset:0;
        z-index:0;
        pointer-events:none;
        background:
            linear-gradient(
                to right,
                var(--warm-white) 0%,
                rgba(255,252,248,0.96) 4%,
                rgba(255,252,248,0.72) 11%,
                rgba(255,252,248,0) 22%,
                rgba(255,252,248,0) 78%,
                rgba(255,252,248,0.72) 89%,
                rgba(255,252,248,0.96) 96%,
                var(--warm-white) 100%
            ),
            linear-gradient(to bottom,rgba(255,252,248,0) 62%,var(--warm-white) 100%);
    }
    .hero-panel h1 {
        position:relative;
        z-index:1;
        margin: 0;
        color: var(--lychee-green) !important;
        font-size: clamp(2.7rem, 5vw, 4.75rem);
        font-weight: 900;
        letter-spacing: 0.01em;
        text-shadow: 0 3px 18px rgba(255,255,255,0.8);
    }
    .hero-panel h1 .hero-red { color: var(--lychee-red); }
    .hero-panel h1 .hero-green { color: var(--lychee-green); }
    .hero-panel p {
        position:relative;
        z-index:1;
        margin: 0.55rem auto 0;
        color: #343434;
        font-size: 1.18rem;
        letter-spacing: 0.22em;
        font-weight: 520;
        text-shadow: 0 2px 12px rgba(255,255,255,0.92);
    }
    .st-key-hero_search {
        position: relative;
        z-index: 5;
        max-width: 780px;
        margin: -105px auto 2.15rem;
    }
    .st-key-hero_search div[data-baseweb="input"] > div {
        min-height: 58px;
        border-radius: 999px !important;
        background: rgba(255,255,255,0.97);
        border: 1px solid #DCD9D5;
        box-shadow: 0 8px 22px rgba(65,55,45,0.10);
        padding-left: 0.75rem;
    }
    .st-key-hero_search div[data-testid="stButton"] button {
        min-height: 58px;
        border-radius: 999px;
        background: var(--lychee-red);
        border-color: var(--lychee-red);
        color: white;
        font-size: 1.05rem;
    }
    .st-key-hero_search div[data-testid="stHorizontalBlock"] { gap: 0 !important; }
    .st-key-hero_search div[data-testid="stColumn"]:last-child { margin-left: -13px; z-index: 2; }
    .st-key-top_header {
        min-height: 65px;
        border-bottom: 1px solid var(--warm-line);
    }
    .st-key-top_header div[data-testid="stHorizontalBlock"] { align-items:center; gap:0.35rem; }
    .inline-brand { display:flex; align-items:center; gap:0.55rem; min-height:65px; }
    .inline-brand .brand-fruit { display:block; }
    .st-key-top_header div[data-testid="stButton"] button {
        height:65px;
        min-height:65px;
        border:0 !important;
        border-radius:0 !important;
        background:transparent !important;
        color:#242424 !important;
        box-shadow:none !important;
        font-size:0.95rem;
        font-weight:700;
        white-space:nowrap;
    }
    .st-key-top_header div[data-testid="stButton"] button:hover { color:var(--lychee-red) !important; }
    .st-key-top_header div[data-testid="stButton"] button[kind="primary"] {
        color:var(--lychee-red) !important;
        border-bottom:3px solid var(--lychee-red) !important;
    }
    .quick-actions {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 1.35rem;
        margin: 0 0 1.8rem;
    }
    .quick-action {
        min-height: 138px;
        border-radius: 22px;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 1.4rem;
        text-decoration: none !important;
        overflow: hidden;
        position: relative;
        border: 1px solid rgba(255,255,255,0.9);
        box-shadow: 0 10px 28px rgba(70,50,40,0.07);
        transition: transform 160ms ease, box-shadow 160ms ease;
    }
    .quick-action:hover { transform: translateY(-3px); box-shadow: 0 16px 32px rgba(70,50,40,0.12); }
    .quick-action.lost { background: linear-gradient(135deg, #FFF1F0, #FDE7E7); color: #BE3E42; }
    .quick-action.found { background: linear-gradient(135deg, #F1FAF2, #E7F4E6); color: #176942; }
    .quick-icon { font-size: 3.8rem; line-height: 1; }
    .quick-copy { font-size: clamp(1.45rem, 3vw, 2.05rem); font-weight: 850; }
    .quick-chevron {
        width: 38px; height: 38px; border-radius: 50%; display:grid; place-items:center;
        background: rgba(255,255,255,0.55); font-size: 1.5rem;
    }
    .st-key-quick_actions div[data-testid="stHorizontalBlock"] { gap:1.35rem; }
    .st-key-quick_actions div[data-testid="stButton"] button {
        min-height:138px;
        border-radius:22px;
        border:1px solid rgba(255,255,255,0.9);
        font-size:clamp(1.45rem,3vw,2.05rem);
        font-weight:850;
        box-shadow:0 10px 28px rgba(70,50,40,0.07);
    }
    .st-key-home_lost_action button {
        background:linear-gradient(135deg,#FFF1F0,#FDE7E7) !important;
        color:#BE3E42 !important;
    }
    .st-key-home_found_action button {
        background:linear-gradient(135deg,#F1FAF2,#E7F4E6) !important;
        color:#176942 !important;
    }
    .st-key-home_lost_action button p,
    .st-key-home_found_action button p {
        font-size:clamp(1.45rem,3vw,2.05rem) !important;
        font-weight:850 !important;
    }
    .section-heading-row { display:flex; align-items:center; justify-content:space-between; gap:1rem; }
    .section-title {
        border-left: 5px solid var(--lychee-red);
        padding-left: 0.72rem;
        margin: 0.55rem 0 0.85rem;
        color: #202020;
        font-size: 1.35rem;
    }
    .item-card {
        min-height: 166px;
        display: grid;
        grid-template-columns: 46% 54%;
        text-decoration: none !important;
        color: inherit !important;
        border-radius: 18px;
        background: #fff;
        border: 1px solid var(--warm-line);
        box-shadow: 0 8px 24px rgba(75,55,40,0.06);
    }
    .item-media { height: 166px; min-width:0; font-size:3.3rem; }
    .item-media img { width:100%; height:100%; object-fit:cover; }
    .no-item-photo {
        width:100%; height:100%; display:flex; flex-direction:column; align-items:center; justify-content:center;
        gap:0.35rem; color:#7B827E; background:linear-gradient(145deg,#F0F4F1,#FAFBFA);
    }
    .no-item-photo span { font-size:2.7rem; filter:grayscale(0.25); }
    .no-item-photo small { font-size:0.72rem; font-weight:650; }
    .item-body { padding: 1rem 0.85rem; align-self:center; }
    .item-title { font-size: 1.02rem; color:#222; }
    .card-arrow {
        width: 27px; height: 27px; border-radius:50%; display:grid; place-items:center;
        background:#FFF1F1; color:var(--lychee-red); font-size:1.15rem; flex:0 0 auto;
    }
    .item-meta { font-size:0.8rem; line-height:1.9; color:#63635F; margin-top:0.38rem; }
    .meta-pin { color:var(--lychee-red); }
    .item-id { font-size:0.67rem; color:#A09B95; margin-top:0.28rem; }
    [class*="st-key-item_card_"] div[data-testid="stButton"] button {
        min-height:34px;
        border:0;
        border-top:1px solid var(--warm-line);
        border-radius:0 0 16px 16px;
        background:#fff;
        color:var(--lychee-red);
        font-size:0.78rem;
        font-weight:750;
    }
    .impact-strip {
        margin: 1.25rem 0 1.1rem;
        padding: 1.05rem 1.2rem;
        border-radius: 17px;
        background:#fff;
        border:1px solid var(--warm-line);
        display:grid;
        grid-template-columns: repeat(3, 1fr);
        box-shadow:0 8px 24px rgba(75,55,40,0.05);
    }
    .impact-item { display:flex; justify-content:center; align-items:center; gap:0.85rem; }
    .impact-item + .impact-item { border-left:1px solid var(--warm-line); }
    .impact-icon { font-size:2rem; color:var(--lychee-red); }
    .impact-item.green .impact-icon, .impact-item.green .impact-num { color:var(--lychee-green); }
    .impact-num { color:var(--lychee-red); font-weight:850; font-size:1.42rem; line-height:1; }
    .impact-label { color:#4F4D49; font-size:0.78rem; margin-top:0.22rem; }
    .privacy-strip { margin-top:0.85rem; background:#FFFCF8; border-color:var(--warm-line); }
    div[data-testid="stButton"] > button[kind="primary"] {
        background: var(--lychee-red);
        border-color: var(--lychee-red);
    }
    @media (max-width: 900px) {
        .brand-bar { grid-template-columns:1fr; padding:0.55rem 0; }
        .brand-lockup { justify-content:center; }
        .top-nav { height:auto; gap:1.15rem; flex-wrap:wrap; padding-bottom:0.65rem; }
        .top-nav a { height:36px; }
        .header-tools { justify-content:center; min-width:0; padding-bottom:0.45rem; }
        .hero-panel { height:320px; margin-left:-1rem; margin-right:-1rem; padding-top:4.1rem; }
        .quick-actions { grid-template-columns:1fr; }
        .item-card { grid-template-columns:42% 58%; }
    }
    @media (max-width: 600px) {
        [data-testid="stAppViewContainer"] > .main .block-container,
        div[data-testid="stMainBlockContainer"] { padding-left:1rem !important; padding-right:1rem !important; }
        .hero-panel { height:300px; }
        .hero-panel h1 { font-size:2.45rem; }
        .hero-panel p { font-size:0.92rem; }
        .st-key-hero_search { margin-top:-98px; }
        .quick-action { min-height:112px; }
        .impact-strip { grid-template-columns:1fr; gap:0.8rem; }
        .impact-item + .impact-item { border-left:0; border-top:1px solid var(--warm-line); padding-top:0.8rem; }
    }
    </style>
    """.replace("__HERO_URI__", ""),
    unsafe_allow_html=True,
)


def _banner(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="app-banner">
            <h1>{title}</h1>
            <div class="subtitle">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _model_status_line() -> None:
    """展示 DeepSeek 大模型 / 图片理解与本地语义匹配的可用状态。"""
    emb_info = _embedding_status() if _embedding_status else None
    clip_info = _clip_status()

    # DeepSeek 大模型接入状态（承担信息提取与图片理解）
    try:
        import llm as _llm
    except Exception:  # noqa: BLE001
        _llm = None
    llm_ready = bool(_llm and _llm.llm_available())
    llm_model = (_llm._model() if _llm else "") or "未配置"

    cols = st.columns(2)
    with cols[0]:
        if llm_ready:
            st.markdown(
                f'<div class="ok-box">✅ 大模型（DeepSeek）可用：{llm_model}'
                f'　承担自然语言提取与图片理解</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="degrade-box">⚠️ DeepSeek 未配置或不可用，信息提取回退本地确定性规则；'
                f'图片理解不可用（需填写文字描述）。</div>',
                unsafe_allow_html=True,
            )
    with cols[1]:
        if emb_info and emb_info.get("embedding_available"):
            st.markdown(
                f'<div class="ok-box">✅ 文本语义匹配（Embedding）可用：'
                f'{emb_info.get("model")}</div>',
                unsafe_allow_html=True,
            )
        else:
            method = (emb_info or {}).get("method", "fallback_char_similarity")
            st.markdown(
                f'<div class="degrade-box">⚠️ 本地语义模型未安装，描述维度采用字符级相似度'
                f'（method={method}）；不影响确定性匹配。</div>',
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------------------
# 页面 1：首页
# ---------------------------------------------------------------------------

def page_home() -> None:
    hero_uri = _file_data_uri("assets/hero-lychee-campus.png")
    if hero_uri:
        st.markdown(
            f'<style>.hero-panel::before {{ background-image:url("{hero_uri}"); }}</style>',
            unsafe_allow_html=True,
        )
    st.markdown(
        """
        <section class="hero-panel">
            <h1><span class="hero-red">荔园</span><span class="hero-green">寻物通</span></h1>
            <p>在荔园，让遗失都有回音</p>
        </section>
        """,
        unsafe_allow_html=True,
    )

    with st.container(key="hero_search"):
        search_col, search_button_col = st.columns([5, 1.05], gap="small")
        with search_col:
            home_query = st.text_input(
                "搜索物品",
                placeholder="描述物品、地点或编号",
                label_visibility="collapsed",
                key="home_query",
            )
        with search_button_col:
            run_search = st.button("搜索", type="primary", use_container_width=True, key="home_search_button")

    with st.container(key="quick_actions"):
        lost_action, found_action = st.columns(2, gap="medium")
        with lost_action:
            st.button(
                "🎒　我丢了东西　›",
                key="home_lost_action",
                use_container_width=True,
                on_click=_navigate,
                args=("失物登记",),
            )
        with found_action:
            st.button(
                "📦　我捡到东西　›",
                key="home_found_action",
                use_container_width=True,
                on_click=_navigate,
                args=("拾物登记",),
            )

    lost = _records("lost")
    found = _records("found")
    claims = _claims()
    returned = [r for r in found if r.get("status") == "returned"]

    campuses = _campuses()
    heading_col, campus_col = st.columns([3, 1.2], vertical_alignment="center")
    with campus_col:
        campus = st.pills(
            "校区筛选",
            campuses,
            default=campuses[0] if campuses else None,
            key="home_campus_pills",
            label_visibility="collapsed",
        )

    entries: list[dict]
    is_filtered = run_search or bool(home_query.strip())
    if is_filtered:
        payload = {"data_mode": DATA_MODE, "item_type": "all", "status": "open", "limit": 30}
        if home_query.strip():
            payload["query"] = home_query.strip()
        if campus:
            payload["campus"] = campus
        outcome = _call_business(_search_items, payload)
        if not outcome["ok"]:
            st.error(f"搜索失败：{outcome['error']['message']}")
            entries = []
        else:
            entries = outcome["result"].get("results", [])
        title = f"搜索结果 · {len(entries)} 件"
    else:
        latest = sorted(
            [
                record for record in found
                if record.get("status") == "open"
                and (not campus or (record.get("location") or {}).get("campus") == campus)
            ],
            key=lambda record: record.get("created_at", ""),
            reverse=True,
        )[:6]
        entries = latest
        title = "最新招领"

    with heading_col:
        st.markdown(f'<div class="section-title">{_safe(title)}</div>', unsafe_allow_html=True)
    if entries:
        _render_item_grid(entries)
    else:
        st.info("暂时没有符合条件的开放记录。可以调整筛选条件，或发布一条失物信息。")

    open_count = len([record for record in found if record.get("status") == "open"])
    helped_count = len(lost) + len(found) + len(claims)
    st.markdown(
        f"""
        <div class="impact-strip">
            <div class="impact-item">
                <span class="impact-icon">◇</span>
                <div><div class="impact-num">{open_count}</div><div class="impact-label">在招领物品</div></div>
            </div>
            <div class="impact-item green">
                <span class="impact-icon">✓</span>
                <div><div class="impact-num">{len(returned)}</div><div class="impact-label">已成功找回</div></div>
            </div>
            <div class="impact-item">
                <span class="impact-icon">♧</span>
                <div><div class="impact-num">{helped_count}</div><div class="impact-label">累计服务记录</div></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="privacy-strip">🔒 <span>公开信息不包含联系方式与隐藏验证答案；'
        '匹配结果仅供人工核查，实际归还须由工作人员线下确认。</span></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# 页面 2：失物登记
# ---------------------------------------------------------------------------

def _render_duplicate_resolution(kind: str) -> None:
    state_key = f"{kind}_duplicate_pending"
    pending = st.session_state.get(state_key)
    if not pending:
        return
    label = "失物" if kind == "lost" else "拾物"
    duplicate = pending.get("duplicate_check") or {}
    candidate_ids = duplicate.get("candidate_ids") or [
        entry.get("item_id") for entry in duplicate.get("candidates", []) if entry.get("item_id")
    ]
    st.warning(f"检测到疑似重复{label}记录，系统尚未写入。请选择下一步：")
    col1, col2 = st.columns(2)
    if col1.button("查看已有记录", key=f"{kind}_duplicate_view", use_container_width=True):
        st.session_state[f"{kind}_duplicate_show"] = True
    if col2.button(
        "确认为另一件，继续登记", key=f"{kind}_duplicate_continue",
        type="primary", use_container_width=True,
    ):
        payload = {**pending["payload"], "duplicate_acknowledged": True, "confirm": True}
        handler = _register_lost if kind == "lost" else _register_found
        outcome = _call_business(handler, payload)
        if not outcome["ok"]:
            st.error(f"登记失败：{outcome['error']['message']}")
        elif outcome["result"].get("status") == "registered":
            item = outcome["result"].get("item") or {}
            st.session_state.pop(state_key, None)
            st.session_state.pop(f"{kind}_duplicate_show", None)
            _cached_load_json.clear()
            st.success(f"✅ 已确认为另一件{label}并登记，编号 {item.get('id')}。")
        else:
            st.error("登记未完成，请检查信息后重试。")
    if st.session_state.get(f"{kind}_duplicate_show"):
        records = {record.get("id"): record for record in _records(kind)}
        if not candidate_ids:
            st.info("没有可展示的已有记录编号。")
        for candidate_id in candidate_ids:
            record = records.get(candidate_id)
            if record:
                st.markdown(f"- {_safe(_public_record_display(record))}")


def page_register_lost() -> None:
    _banner("失物登记", "描述你丢失的物品，系统自动提取类别、颜色、地点、时间等信息")

    with st.form("lost_form"):
        text = st.text_area(
            "物品描述 *",
            placeholder="例：2026年11月26日14:30在粤海校区图书馆丢失一部黑色iPhone手机，带透明保护壳。",
            height=120,
            help="请尽量包含：物品类别、颜色、品牌、丢失时间、丢失地点等信息。",
        )
        contact_alias = st.text_input("联系人称呼（可选，不对外公开）", placeholder="如：王同学")
        st.caption("联系人称呼仅用于工作人员线下联络，不会出现在公开查询结果中。")
        uploaded = st.file_uploader(
            "上传物品真实图片（可选，JPG/PNG/WebP，≤10MB）",
            type=["jpg", "jpeg", "png", "webp"],
            key="lost_item_image",
        )
        st.caption("请仅上传该物品的真实照片；图片将在最新招领与查询卡片中展示。")
        submitted = st.form_submit_button("登记失物", type="primary")

    if submitted:
        if not text.strip():
            st.warning("请填写物品描述。")
            return
        image_path = _save_uploaded_image(uploaded)
        payload = {
            "data_mode": DATA_MODE,
            "confirm": True,
            "text": text,
            "contact_alias": contact_alias,
            "image_path": image_path,
        }
        outcome = _call_business(_register_lost, payload)
        if not outcome["ok"]:
            st.error(f"登记失败：{outcome['error']['message']}（错误码 {outcome['error']['code']}）")
            return
        result = outcome["result"]
        status = result.get("status")

        if status == "needs_more_info":
            st.warning("信息不足，尚未登记。请补充以下信息后重新提交：")
            for question in result.get("questions", []):
                st.markdown(f"- {question}")
        elif status == "duplicate_suspected":
            st.session_state["lost_duplicate_pending"] = {
                "payload": payload, "duplicate_check": result.get("duplicate_check", {}),
            }
        elif status == "registered":
            st.session_state.pop("lost_duplicate_pending", None)
            item = result.get("item", {})
            st.success(f"✅ 失物登记成功，编号 {item.get('id')}。")
            st.json(item)
            _cached_load_json.clear()
    _render_duplicate_resolution("lost")


# ---------------------------------------------------------------------------
# 页面 3：拾物登记
# ---------------------------------------------------------------------------

def page_register_found() -> None:
    _banner("拾物登记", "登记你捡到的物品，记录地点、时间与保管位置")

    st.markdown(
        '<div class="degrade-box">📷 上传图片后，若已配置 DeepSeek 且未填写文字描述，'
        '系统会尝试通过视觉理解自动生成物品描述；仍建议手动填写文字描述以提升准确率。</div>',
        unsafe_allow_html=True,
    )

    with st.form("found_form"):
        text = st.text_area(
            "物品文字描述 *",
            placeholder="例：2026年11月27日15:10在粤海校区图书馆拾到一副白色无线耳机，含充电盒。当前保管位置：图书馆服务台。",
            height=140,
            help="请包含：物品类别、颜色、品牌、拾到地点、拾到时间、当前保管位置。",
        )
        contact_alias = st.text_input("联系人称呼（可选，不对外公开）", placeholder="如：李同学")
        uploaded = st.file_uploader(
            "上传物品图片（可选，JPG/PNG/WebP，≤10MB）",
            type=["jpg", "jpeg", "png", "webp"],
        )
        st.caption("图片仅在本机读取与推理，不上传第三方服务。")
        st.markdown("**认领验证特征（可选）**")
        st.info(
            "请填写只有物主容易知道、且未出现在公开描述中的具体细节。"
            "不要使用“是不是/有没有”或答案仅为“是/否”的问题；没有合适特征时两项都留空，"
            "后续认领将转人工审批和线下交接。"
        )
        verification_question = st.text_input(
            "不公开的问题", placeholder="例如：杯底刻着什么字？",
            help="问题会展示给认领人，但答案不会公开。",
        )
        verification_answer = st.text_input(
            "不公开的答案",
            help="答案输入时可见，但提交后仅保存在服务端受限库中，不会公开或发送给大模型。",
        )
        st.caption("如果不设置验证特征，认领人仍可提交人工核验申请，并在线下完成交接。")
        submitted = st.form_submit_button("登记拾物", type="primary")

    if submitted:
        if not text.strip():
            st.warning("请填写物品文字描述（图片不能替代文字描述）。")
            return
        if bool(verification_question.strip()) != bool(verification_answer.strip()):
            st.warning("验证问题和答案必须同时填写，或同时留空。")
            return
        if verification_question.strip() and verification_answer.strip():
            problems = _verification_input_problems(
                verification_question, verification_answer, text,
            )
            if problems:
                st.warning(
                    "隐藏验证信息需要修改：\n\n- " + "\n- ".join(problems)
                    + "。\n\n也可以清空问题和答案，改走人工审批。"
                )
                return

        image_path = _save_uploaded_image(uploaded)

        payload = {
            "data_mode": DATA_MODE,
            "confirm": True,
            "text": text,
            "contact_alias": contact_alias,
            "image_path": image_path,
        }
        if verification_question.strip() and verification_answer.strip():
            payload["verification_features"] = [{
                "question": verification_question.strip(),
                "answer": verification_answer.strip(),
            }]
        outcome = _call_business(_register_found, payload)
        if not outcome["ok"]:
            st.error(f"登记失败：{outcome['error']['message']}（错误码 {outcome['error']['code']}）")
            return
        result = outcome["result"]
        status = result.get("status")

        if status == "needs_more_info":
            st.warning("信息不足，尚未登记。请补充以下信息后重新提交：")
            for question in result.get("questions", []):
                st.markdown(f"- {question}")
        elif status == "duplicate_suspected":
            st.session_state["found_duplicate_pending"] = {
                "payload": payload, "duplicate_check": result.get("duplicate_check", {}),
            }
        elif status == "registered":
            st.session_state.pop("found_duplicate_pending", None)
            item = result.get("item", {})
            st.success(f"✅ 拾物登记成功，编号 {item.get('id')}。")
            st.json(item)
            _cached_load_json.clear()
    _render_duplicate_resolution("found")


# ---------------------------------------------------------------------------
# 页面 4：智能匹配
# ---------------------------------------------------------------------------

def page_match() -> None:
    _banner("智能匹配", "输入失物/拾物编号，展示候选物品、综合评分与各维度子评分")

    _model_status_line()

    item_type = st.radio("匹配方向", ["lost", "found"], format_func=lambda x: "失物 → 找拾物" if x == "lost" else "拾物 → 找失物", horizontal=True)
    open_ids = _item_id_options(item_type, status_filter="open")
    if not open_ids:
        st.info("当前没有可匹配的开放记录。")
        return

    col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
    with col1:
        item_id = st.selectbox("选择物品编号", open_ids)
    with col2:
        min_score = st.slider("最低分数", 0, 100, 45, 5)
    with col3:
        top_n = st.slider("候选数量", 1, 20, 5)
    with col4:
        weight_mode = st.selectbox("权重模式", ["fixed", "adaptive"], format_func=lambda x: "固定权重" if x == "fixed" else "自适应权重")

    run = st.button("开始匹配", type="primary")
    if not run:
        return

    payload = {
        "data_mode": DATA_MODE,
        "item_type": item_type,
        "item_id": item_id,
        "min_score": min_score,
        "top_n": top_n,
        "weight_mode": weight_mode,
        "algorithm": "weighted",
    }
    outcome = _call_business(_match_items, payload)
    if not outcome["ok"]:
        st.error(f"匹配失败：{outcome['error']['message']}（错误码 {outcome['error']['code']}）")
        return

    result = outcome["result"]
    source = result.get("source_item", {})
    st.markdown(f"**匹配对象**：{source.get('id')} · {source.get('category', '—')} {source.get('subcategory', '—')} · {source.get('color', '—')}")

    # 语义方法与权重说明
    semantic = result.get("semantic_embedding", {})
    st.caption(
        f"语义方法：{semantic.get('method', '—')}"
        f"｜权重模式：{weight_mode}"
        f"｜排除（时间冲突/状态）：{result.get('excluded_count', 0)} 条"
    )

    candidates = result.get("candidates", [])
    if not candidates:
        st.info("没有达到最低分数的候选物品。")
        return

    st.markdown('<div class="section-title">候选物品与评分</div>', unsafe_allow_html=True)
    for entry in candidates:
        item = entry.get("item", {})
        score = entry.get("score", 0)
        level = entry.get("match_level_label", "")
        loc = item.get("location") or {}
        with st.container(border=True):
            head = st.columns([1, 3, 1])
            head[0].markdown(f"**{item.get('id')}**")
            head[1].markdown(
                f"{item.get('category', '—')} / {item.get('subcategory', '—')} · "
                f"{item.get('color', '—')} · {item.get('brand', '—')} · "
                f"{loc.get('campus', '—')} {loc.get('place', '—')} · {item.get('event_time', '—')}"
            )
            head[2].markdown(f"### {score:.1f} 分\n*{level}*")

            with st.expander("查看各维度子评分"):
                breakdown = entry.get("breakdown", {})
                dim_label = {
                    "category": "类别", "color": "颜色", "location": "地点", "time": "时间",
                    "brand": "品牌", "description": "描述", "image": "图片",
                }
                rows = []
                for dim, info in breakdown.items():
                    similarity = info.get("similarity")
                    similarity_text = "—" if similarity is None else f"{similarity:.3f}"
                    weight = info.get("original_weight", 0)
                    contrib = info.get("weighted_contribution", 0)
                    reason = info.get("reason", "")
                    rows.append({
                        "维度": dim_label.get(dim, dim),
                        "相似度": similarity_text,
                        "权重": f"{weight:.2f}",
                        "加权贡献": f"{contrib:.4f}",
                        "说明": reason,
                    })
                if rows:
                    st.table(rows)
                st.caption(f"有效权重：{entry.get('effective_weight_percent', 0):.0f}%"
                           f"｜信息是否充足：{'是' if entry.get('information_sufficient') else '否'}")
                if entry.get("excluded"):
                    st.warning(f"该候选被排除：{entry.get('exclusion_reason')}")

    st.caption("匹配分数仅供人工核查，不构成物品归属认定。")


# ---------------------------------------------------------------------------
# 页面 5：物品查询
# ---------------------------------------------------------------------------

def page_search() -> None:
    _banner("物品大厅", "按校区、类别、时间与关键词浏览校园失物招领信息")

    col1, col2, col3 = st.columns(3)
    with col1:
        item_type = st.selectbox("记录类型", ["all", "lost", "found"], format_func=lambda x: {"all": "全部", "lost": "失物", "found": "拾物"}[x])
    with col2:
        category = st.selectbox("类别", ["全部"] + _categories())
    with col3:
        campus = st.selectbox("校区", ["全部"] + _campuses())

    col4, col5, col6 = st.columns(3)
    with col4:
        status = st.selectbox("状态", ["open", "all", "returned", "revoked"], format_func=lambda x: {"open": "开放中", "all": "全部状态", "returned": "已归还", "revoked": "已撤销"}[x])
    with col5:
        date_from = st.date_input("起始日期", value=None)
    with col6:
        date_to = st.date_input("结束日期", value=None)

    keyword = st.text_input("关键词（自然语言或物品特征）", placeholder="如：白色耳机 / 图书馆 / F001")

    run = st.button("查询", type="primary")
    if not run:
        return

    payload = {
        "data_mode": DATA_MODE,
        "item_type": item_type,
        "status": status,
        "limit": 50,
    }
    if category != "全部":
        payload["category"] = category
    if campus != "全部":
        payload["campus"] = campus
    if date_from is not None:
        payload["date_from"] = date_from.isoformat() + "T00:00:00+08:00"
    if date_to is not None:
        payload["date_to"] = date_to.isoformat() + "T23:59:59+08:00"
    if keyword.strip():
        payload["query"] = keyword.strip()

    outcome = _call_business(_search_items, payload)
    if not outcome["ok"]:
        st.error(f"查询失败：{outcome['error']['message']}（错误码 {outcome['error']['code']}）")
        return

    result = outcome["result"]
    st.markdown(
        f'<div class="section-title">查询结果 · {result.get("result_count", 0)} 件</div>',
        unsafe_allow_html=True,
    )
    results = result.get("results", [])
    if not results:
        st.info("没有符合条件的记录。")
        return

    _render_item_grid(results)

    st.caption("公开结果不含联系方式、验证问题答案或内部私有字段。")


# ---------------------------------------------------------------------------
# 页面 6：认领中心
# ---------------------------------------------------------------------------

def _clear_claim_question_state() -> None:
    for key in (
        "claim_found_id", "claim_questions", "claim_attempts_used", "claim_attempt_limit",
        "claim_manual_review", "claim_handover_location",
    ):
        st.session_state.pop(key, None)
    for key in list(st.session_state.keys()):
        if key.startswith("claim_answer_") or key.startswith("claim_alias_"):
            st.session_state.pop(key, None)


def page_claim() -> None:
    _banner("认领中心", "发起认领申请，回答验证问题；结果始终待人工审核")

    st.markdown(
        '<div class="degrade-box">🔒 认领验证采用<b>开放式提问</b>，答案仅用于内部比对，'
        '不会回显、不会写入认领记录。无论分数高低，系统<b>不认定归属</b>，均须工作人员线下审核。</div>',
        unsafe_allow_html=True,
    )

    # 1. 选择拾物编号，获取验证问题
    found_ids = _item_id_options("found", status_filter="open")
    if not found_ids:
        st.info("当前没有可认领的拾物记录。")
        return

    preferred_id = st.session_state.pop("prefill_claim_found_id", None)
    if preferred_id in found_ids:
        st.session_state["claim_selected_found_id"] = preferred_id
    if st.session_state.get("claim_selected_found_id") not in found_ids:
        st.session_state["claim_selected_found_id"] = found_ids[0]
    found_id = st.selectbox(
        "选择要认领的拾物编号", found_ids, key="claim_selected_found_id",
    )
    if st.session_state.get("claim_selection_seen") != found_id:
        _clear_claim_question_state()
        st.session_state["claim_selection_seen"] = found_id
    if st.session_state.pop("claim_clear_next_run", False):
        _clear_claim_question_state()
    success_message = st.session_state.pop("claim_success_message", "")
    if success_message:
        st.success(success_message)

    get_q = st.button("获取验证问题")
    if get_q:
        _clear_claim_question_state()
        outcome = _call_business(_verify_claim, {"data_mode": DATA_MODE, "found_item_id": found_id})
        if not outcome["ok"]:
            st.error(f"获取验证问题失败：{outcome['error']['message']}")
        else:
            result = outcome["result"]
            st.session_state["claim_found_id"] = found_id
            st.session_state["claim_questions"] = result.get("questions", [])
            st.session_state["claim_attempts_used"] = result.get("attempts_used", 0)
            st.session_state["claim_attempt_limit"] = result.get("attempt_limit", 5)
            st.session_state["claim_manual_review"] = result.get("status") == "manual_verification_required"
            st.session_state["claim_handover_location"] = result.get("handover_location", "")

    # 2. 回答并提交
    state_matches_selection = st.session_state.get("claim_found_id") == found_id
    questions = st.session_state.get("claim_questions", []) if state_matches_selection else []
    manual_review = bool(st.session_state.get("claim_manual_review")) if state_matches_selection else False
    if questions or manual_review:
        st.markdown('<div class="section-title">验证与提交</div>', unsafe_allow_html=True)
        st.markdown(f"当前认领物品：**{_safe(found_id)}**。提交前请再次核对编号。")
        st.markdown(
            f"剩余验证次数：{st.session_state.get('claim_attempt_limit', 5) - st.session_state.get('claim_attempts_used', 0)}"
        )
        if manual_review:
            st.info(
                "该拾物未设置私有验证特征，可直接提交人工核验申请。线下交接地点："
                + str(st.session_state.get("claim_handover_location") or "由工作人员确认")
            )
        with st.form(f"claim_submit_{found_id}"):
            answers = [
                st.text_input(
                    f"问题 {index + 1}：{question}",
                    key=f"claim_answer_{found_id}_{index}",
                    help="答案仅用于服务端核验，不会公开。",
                )
                for index, question in enumerate(questions)
            ]
            alias = st.text_input(
                "认领人称呼", placeholder="如：赵同学", key=f"claim_alias_{found_id}",
            )
            submit = st.form_submit_button(
                "提交人工核验申请" if manual_review else "提交认领申请",
                type="primary", use_container_width=True,
            )
        if submit:
            if st.session_state.get("claim_found_id") != found_id:
                _clear_claim_question_state()
                st.error("物品编号已变化，旧验证问题已清空，请重新获取。")
                return
            if not manual_review and any(not answer.strip() for answer in answers):
                st.warning("请回答所有验证问题。")
                return
            payload = {
                "data_mode": DATA_MODE,
                "found_item_id": found_id,
                "claimant_alias": alias or "线下认领人",
                "confirm": True,
            }
            if manual_review:
                payload["manual_review_requested"] = True
            else:
                payload["answers"] = answers
            outcome = _call_business(_verify_claim, payload)
            if not outcome["ok"]:
                st.error(f"提交失败：{outcome['error']['message']}")
            else:
                result = outcome["result"]
                claim_id = (result.get("claim") or {}).get("id")
                if claim_id:
                    st.session_state.setdefault("my_claim_ids", [])
                    if claim_id not in st.session_state["my_claim_ids"]:
                        st.session_state["my_claim_ids"].append(claim_id)
                st.session_state["claim_success_message"] = (
                    f"✅ 认领申请已提交，编号 {claim_id or '—'}。状态：待人工审核。"
                    + (
                        " 线下交接地点："
                        + str(result.get("handover_location") or "由工作人员确认")
                        if manual_review else ""
                    )
                )
                st.session_state["claim_clear_next_run"] = True
                _cached_load_json.clear()
                st.rerun()

    # 3. 当前浏览器会话提交的认领申请。未登录时绝不展示其他人的申请。
    st.markdown('<div class="section-title">我的认领申请状态</div>', unsafe_allow_html=True)
    claims = _claims()
    my_claim_ids = set(st.session_state.get("my_claim_ids", []))
    mine = [claim for claim in claims if claim.get("id") in my_claim_ids]
    if mine:
        for claim in mine:
            st.markdown(
                f"- 申请 {claim.get('id')} · 拾物 {claim.get('found_item_id')} · "
                f"状态：**{_safe(claim.get('status'))}** · 提交于 {claim.get('created_at', '—')}"
            )
    else:
        st.info("当前浏览器会话还没有提交认领申请。登录功能接入后可按账号查询历史申请。")


# ---------------------------------------------------------------------------
# 页面 7：数据分析
# ---------------------------------------------------------------------------

def page_analysis() -> None:
    _banner("数据分析", "失物类别、地点、时间与归还情况图表")

    _model_status_line()

    run = st.button("生成/刷新分析报告", type="primary")
    if run:
        outcome = _call_business(
            _analyze_items,
            {"data_mode": DATA_MODE, "output_name": "web_analysis.png"},
        )
        if not outcome["ok"]:
            st.error(f"分析失败：{outcome['error']['message']}")
            return
        result = outcome["result"]
        st.success("分析报告已生成。")

    # 展示关键统计与图表
    stats_json_path = BASE_DIR / "reports" / "web_analysis.json"
    if stats_json_path.exists():
        stats = json.loads(stats_json_path.read_text(encoding="utf-8"))
        totals = stats.get("totals", {})
        ret = stats.get("return_stats", {})

        c1, c2, c3, c4 = st.columns(4)
        c1.markdown(f'<div class="stat-card"><div class="num">{totals.get("lost", 0)}</div><div class="label">失物总数</div></div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="stat-card"><div class="num">{totals.get("found", 0)}</div><div class="label">拾物总数</div></div>', unsafe_allow_html=True)
        rate = ret.get("return_rate_percent")
        c3.markdown(f'<div class="stat-card"><div class="num">{f"{rate:.1f}%" if rate is not None else "—"}</div><div class="label">归还率</div></div>', unsafe_allow_html=True)
        c4.markdown(f'<div class="stat-card"><div class="num">{stats.get("match_stats", {}).get("notification_count", 0)}</div><div class="label">匹配通知</div></div>', unsafe_allow_html=True)

        # 展示总览图与分图
        overview = BASE_DIR / "reports" / "web_analysis.png"
        if overview.exists():
            st.image(str(overview), caption="统计分析总览", width="stretch")

        chart_paths = stats.get("chart_paths", {})
        if chart_paths:
            st.markdown('<div class="section-title">分项图表</div>', unsafe_allow_html=True)
            for key in ["categories", "locations", "daily", "returns", "campuses"]:
                rel = chart_paths.get(key)
                if rel:
                    path = BASE_DIR / rel
                    if path.exists():
                        st.image(str(path), caption=key, width="stretch")
    else:
        st.info("点击上方按钮生成分析报告（将复用现有 analyze_items.py 脚本）。")

    # 管理建议与数据局限
    if stats_json_path.exists():
        stats = json.loads(stats_json_path.read_text(encoding="utf-8"))
        with st.expander("管理建议"):
            for s in stats.get("suggestions", []):
                st.markdown(f"- {s}")
        with st.expander("数据局限"):
            for s in stats.get("limitations", []):
                st.markdown(f"- {s}")


# ---------------------------------------------------------------------------
# 页面 8：算法实验
# ---------------------------------------------------------------------------

def page_experiment() -> None:
    _banner("算法实验", "展示实际生成的算法对比实验结果")

    st.markdown(
        """
        本页面展示由 `tests/compare_algorithms.py` **实际运行生成**的算法对比实验结果，
        数据为固定随机种子生成的模拟数据，不代表深圳大学真实失物情况。
        """
    )

    experiment_json = BASE_DIR / "reports" / "experiment_results.json"
    if not experiment_json.exists():
        st.info("未找到实验结果文件 reports/experiment_results.json。"
                "可运行 `python tests/compare_algorithms.py` 重新生成。")
        return

    data = json.loads(experiment_json.read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    algorithms = data.get("algorithms", {})

    st.markdown(
        f"实验数据：模拟失物 {meta.get('n_lost')} 条、模拟拾物 {meta.get('n_found')} 条、"
        f"正确对应 {meta.get('n_matched')} 对、无对应 {meta.get('n_unmatched')} 条；"
        f"随机种子 {meta.get('seed')}，重复 {meta.get('repeats')} 次。"
    )

    # 结果表格
    st.markdown('<div class="section-title">实验结果</div>', unsafe_allow_html=True)
    rows = []
    for key in ["A", "B", "C", "D"]:
        r = algorithms.get(key, {})
        rows.append({
            "算法": f"{key} {r.get('label', '')}",
            "Top-1 准确率": f"{r.get('top1_accuracy', 0) * 100:.1f}%",
            "Top-3 准确率": f"{r.get('top3_accuracy', 0) * 100:.1f}%",
            "无匹配误推荐率": f"{r.get('false_positive_rate', 0) * 100:.1f}%",
            "平均响应时间(ms)": f"{r.get('avg_response_time_ms', 0):.3f}",
        })
    st.table(rows)

    # 图表
    acc_img = BASE_DIR / "reports" / "accuracy_comparison.png"
    rt_img = BASE_DIR / "reports" / "response_time.png"
    if acc_img.exists():
        st.image(str(acc_img), caption="准确率对比", width="stretch")
    if rt_img.exists():
        st.image(str(rt_img), caption="响应时间对比", width="stretch")

    # 结论
    st.markdown('<div class="section-title">结论</div>', unsafe_allow_html=True)
    d = algorithms.get("D", {})
    a = algorithms.get("A", {})
    if d and a:
        st.markdown(
            f"- 完整多维度加权算法（D）Top-1 准确率 **{d.get('top1_accuracy', 0) * 100:.1f}%**、"
            f"Top-3 **{d.get('top3_accuracy', 0) * 100:.1f}%**。"
        )
        st.markdown(
            f"- 传统关键词匹配（A）Top-1 准确率 **{a.get('top1_accuracy', 0) * 100:.1f}%**、"
            f"Top-3 **{a.get('top3_accuracy', 0) * 100:.1f}%**。"
        )
        if d.get("top1_accuracy", 0) > a.get("top1_accuracy", 0) and d.get("top3_accuracy", 0) > a.get("top3_accuracy", 0):
            st.success("结论：完整多维度加权算法在 Top-1 与 Top-3 准确率上均优于传统关键词匹配。")
        else:
            st.info("结论：需结合具体维度分析。")

    st.markdown('<div class="section-title">实验局限性</div>', unsafe_allow_html=True)
    for line in [
        "模拟数据：固定随机种子程序生成，规模有限，不代表真实分布。",
        "算法 D 的描述/品牌维度为字符级相似度，并非真实 Embedding 语义模型（实验运行于语义模型接入前）。",
        "单一时间窗口：时间衰减参数区分度受限。",
        "未做统计显著性检验，样本量不足以支持强结论。",
    ]:
        st.markdown(f"- {line}")

    st.caption("匹配评分仅用于候选排序，不代表真实归属概率；候选需人工核查。")


# ---------------------------------------------------------------------------
# 页面 0：智能助手（Agent）
# ---------------------------------------------------------------------------

def _agent_state() -> None:
    defaults = {
        "agent_ui_messages": [{
            "role": "assistant",
            "content": "你好，我可以帮你登记、查询、匹配失物，并准备认领申请。请直接描述你要办理的事情。",
        }],
        "agent_model_messages": [],
        "agent_cards": [],
        "agent_pending_actions": {},
        "agent_completed_actions": [],
        "agent_handled_cards": [],
        "agent_tool_trace": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    # 清理旧版本会话中曾永久累积的查询卡片；每个浏览器会话只迁移一次。
    if st.session_state.get("agent_card_state_version") != 2:
        st.session_state["agent_cards"] = []
        st.session_state["agent_card_state_version"] = 2


def _agent_accept_turn(turn) -> None:
    st.session_state["agent_model_messages"] = turn.messages
    if turn.assistant_message:
        st.session_state["agent_ui_messages"].append({
            "role": "assistant", "content": turn.assistant_message,
        })
    # 结果卡是当前回合的临时视图，不作为聊天历史永久堆叠。
    latest_cards = []
    for card in turn.cards:
        stored = dict(card)
        stored["card_id"] = uuid.uuid4().hex[:12]
        latest_cards.append(stored)
    st.session_state["agent_cards"] = latest_cards[-10:]
    for action in turn.pending_actions:
        if action.get("action_type") == "submit_claim":
            # 同一会话只保留最新一件物品的认领表单，避免旧题目提交到上一件物品。
            st.session_state["agent_pending_actions"] = {
                key: value for key, value in st.session_state["agent_pending_actions"].items()
                if value.get("action_type") != "submit_claim"
            }
        st.session_state["agent_pending_actions"][action["action_id"]] = action
    st.session_state["agent_tool_trace"].extend(turn.tool_trace)
    st.session_state["agent_tool_trace"] = st.session_state["agent_tool_trace"][-30:]


def _agent_run(context: dict | None = None) -> None:
    with st.spinner("智能助手正在处理并调用业务工具……"):
        turn = _run_agent(
            st.session_state["agent_model_messages"],
            {"data_mode": DATA_MODE, **(context or {})},
        )
    _agent_accept_turn(turn)


def _agent_event_result(executed: dict) -> dict:
    """只把写操作的公开结果送回 Agent，不包含认领答案或联系人称呼。"""
    result = executed.get("result") or {}
    action_type = executed.get("action_type")
    if action_type in {"register_lost", "register_found"}:
        item = dict(result.get("item") or {})
        for key in ("contact_alias", "verification_features", "checks"):
            item.pop(key, None)
        return {
            "status": result.get("status"),
            "item": item,
            "message": result.get("message"),
        }
    claim = result.get("claim") or {}
    return {
        "status": result.get("status"),
        "claim": {
            key: claim.get(key) for key in
            ("id", "found_item_id", "lost_item_id", "status", "review_required", "created_at")
            if claim.get(key) is not None
        },
        "review_required": result.get("review_required", True),
        "message": result.get("message"),
    }


def _verification_input_problems(question: str, answer: str, public_text: str) -> list[str]:
    """在写库前给出可操作的隐藏验证提示，后端安全策略仍是最终边界。"""
    question_text = str(question or "").strip()
    answer_text = str(answer or "").strip()
    problems = []
    normalized_question = normalize_text(question_text)
    normalized_answer = normalize_text(answer_text)
    if any(marker in normalized_question for marker in ("是不是", "是否", "有没有", "有无")) or question_text.rstrip("？?").endswith("吗"):
        problems.append("问题不能是只能回答“是/否”的问法，请询问具体且未公开的细节")
    if normalized_answer in {"是", "否", "有", "没有", "无", "对", "错", "yes", "no"}:
        problems.append("答案不能只是“是/否/有/没有”，这类答案无法区分认领人")
    if len(normalized_answer) >= 2 and normalized_answer in normalize_text(public_text):
        problems.append("答案已经出现在上方公开描述中，任何人都能看到，请更换未公开特征")
    return problems


def _agent_match_registered_lost(item_id: str) -> None:
    """失物确认写库后立即做一次确定性匹配；拾物登记不调用。"""
    outcome = _call_business(_match_items, {
        "data_mode": DATA_MODE,
        "item_type": "lost",
        "item_id": item_id,
        "min_score": 45,
        "top_n": 5,
        "weight_mode": "adaptive",
        "algorithm": "weighted",
    })
    if not outcome["ok"]:
        st.session_state["agent_ui_messages"].append({
            "role": "assistant",
            "content": "登记已经保存，但本次候选匹配暂时无法完成。您可以稍后在智能助手中再次查询。",
        })
        return
    result = outcome["result"]
    candidates = list(result.get("candidates") or [])[:5]
    if candidates:
        st.session_state["agent_cards"] = [{
            "type": "match_results",
            "card_id": uuid.uuid4().hex[:12],
            "source_item": result.get("source_item"),
            "candidates": candidates,
            "excluded_count": result.get("excluded_count", 0),
        }]
        st.session_state["agent_ui_messages"].append({
            "role": "assistant",
            "content": "已发现可能相似的拾物记录，请查看下方候选信息。匹配分数仅用于辅助筛选，认领仍需验证和人工审核。",
        })
    else:
        st.session_state["agent_ui_messages"].append({
            "role": "assistant",
            "content": "暂未发现与该失物相似的拾物记录。登记信息已保存，您可以稍后回到智能助手再次查询；若发现疑似物品，请通过认领流程核验。",
        })


def _agent_execute_action(action: dict, secure_fields: dict) -> None:
    try:
        executed = _execute_pending_action(
            action,
            secure_fields,
            set(st.session_state["agent_completed_actions"]),
        )
    except BusinessError as exc:
        st.error(f"操作失败：{exc.message}（{exc.code}）")
        return
    action_id = action["action_id"]
    st.session_state["agent_completed_actions"].append(action_id)
    st.session_state["agent_pending_actions"].pop(action_id, None)
    st.session_state["agent_cards"] = []
    _cached_load_json.clear()
    public_result = _agent_event_result(executed)
    if executed["action_type"] in {"register_lost", "register_found"}:
        item_id = (public_result.get("item") or {}).get("id", "")
        deterministic_message = f"操作已确认并完成登记，编号 {item_id}。" if item_id else "操作已确认并完成登记。"
    else:
        claim_id = (public_result.get("claim") or {}).get("id", "")
        deterministic_message = (
            f"认领申请 {claim_id} 已提交，正在等待工作人员审核。"
            if claim_id else "认领申请已提交，正在等待工作人员审核。"
        )
    st.session_state["agent_ui_messages"].append({"role": "assistant", "content": deterministic_message})
    if executed["action_type"] in {"register_lost", "register_found"}:
        # 登记完成后不再交给模型自由查询。只有失物登记执行一次确定性候选匹配。
        st.session_state["agent_model_messages"].append({
            "role": "assistant", "content": deterministic_message,
        })
        if executed["action_type"] == "register_lost" and item_id:
            _agent_match_registered_lost(item_id)
        st.rerun()
    claim_id = (public_result.get("claim") or {}).get("id")
    if claim_id:
        st.session_state.setdefault("my_claim_ids", [])
        if claim_id not in st.session_state["my_claim_ids"]:
            st.session_state["my_claim_ids"].append(claim_id)
    _agent_run({
        "event": {
            "type": "confirmed_action_result",
            "action_type": executed["action_type"],
            "result": public_result,
        }
    })
    st.rerun()


def _agent_record_text(record: dict) -> str:
    location = record.get("location") or {}
    return " · ".join(str(value) for value in (
        record.get("id"), record.get("color"), record.get("subcategory") or record.get("category"),
        record.get("brand"), location.get("campus"), location.get("place"), record.get("event_time"),
    ) if value)


def _render_agent_cards() -> None:
    for card in st.session_state["agent_cards"]:
        card_id = card["card_id"]
        if card.get("type") == "search_results":
            with st.container(border=True):
                st.markdown("**查询结果**")
                results = card.get("results") or []
                if not results:
                    st.caption("没有符合条件的公开记录。")
                for entry in results[:10]:
                    item = entry.get("item", entry)
                    relevance = entry.get("relevance")
                    suffix = f" · 相关度 {relevance:.2f}" if isinstance(relevance, (int, float)) else ""
                    st.markdown(f"- {_safe(_agent_record_text(item))}{suffix}")
        elif card.get("type") == "match_results":
            with st.container(border=True):
                st.markdown("**候选匹配结果**")
                for entry in (card.get("candidates") or [])[:10]:
                    item = entry.get("item") or {}
                    score = float(entry.get("score") or 0)
                    label = entry.get("match_level_label") or "候选"
                    st.markdown(f"- **{score:.1f} 分 · {_safe(label)}**　{_safe(_agent_record_text(item))}")
                    if item.get("type") == "found" and item.get("status") == "open" and item.get("id"):
                        if st.button(
                            f"准备认领 {item['id']}", key=f"agent_claim_candidate_{card_id}_{item['id']}",
                        ):
                            user_text = f"我想发起认领拾物 {item['id']}，请准备安全认领表单。"
                            st.session_state["agent_ui_messages"].append({"role": "user", "content": user_text})
                            st.session_state["agent_model_messages"].append({"role": "user", "content": user_text})
                            _agent_run()
                            st.rerun()
                st.caption("分数仅用于候选排序，不构成物品归属认定。")
        elif card.get("type") == "smart_question" and card_id not in st.session_state["agent_handled_cards"]:
            question = card.get("question") or {}
            with st.container(border=True):
                st.markdown("**智能追问**")
                st.write(question.get("text") or "请补充一项可公开特征。")
                options = question.get("options") or []
                if options:
                    st.caption("可选：" + " / ".join(str(option) for option in options))
                with st.form(f"agent_question_{card_id}"):
                    answer = st.text_input("你的回答", key=f"agent_answer_{card_id}")
                    col1, col2 = st.columns(2)
                    answered = col1.form_submit_button("提交回答", type="primary", use_container_width=True)
                    uncertain = col2.form_submit_button("不确定", use_container_width=True)
                if answered or uncertain:
                    final_answer = "不确定" if uncertain else answer.strip()
                    if not final_answer:
                        st.warning("请填写回答。")
                    else:
                        user_text = f"对刚才的智能追问，我的回答是：{final_answer}"
                        st.session_state["agent_ui_messages"].append({"role": "user", "content": user_text})
                        st.session_state["agent_model_messages"].append({"role": "user", "content": user_text})
                        st.session_state["agent_handled_cards"].append(card_id)
                        _agent_run()
                        st.rerun()


def _render_agent_pending_actions() -> None:
    for action_id, action in list(st.session_state["agent_pending_actions"].items()):
        display = action.get("display_payload") or {}
        action_type = action.get("action_type")
        with st.container(border=True):
            if action_type in {"register_lost", "register_found"}:
                label = "失物" if action_type == "register_lost" else "拾物"
                draft = display.get("draft") or {}
                location = draft.get("location") or {}
                st.markdown(f"### {label}登记确认")
                st.markdown(
                    f"**物品**：{_safe(draft.get('color'))} {_safe(draft.get('brand'))} "
                    f"{_safe(draft.get('subcategory') or draft.get('category'))}  \n"
                    f"**地点**：{_safe(location.get('campus'))} {_safe(location.get('place'))} {_safe(location.get('floor'))}  \n"
                    f"**时间**：{_safe(draft.get('event_time'))}  \n"
                    f"**描述**：{_safe(draft.get('description'))}"
                )
                if display.get("duplicate_warning"):
                    ids = "、".join(display.get("duplicate_candidates") or [])
                    st.warning(f"检测到高度相似记录 {ids}。确认后仍会保留为独立记录，不会自动合并。")
                with st.form(f"agent_action_{action_id}"):
                    alias = st.text_input("联系人称呼（可选，不发送给模型）", key=f"agent_alias_{action_id}")
                    uploaded = st.file_uploader(
                        "真实物品图片（可选）", type=["jpg", "jpeg", "png", "webp"],
                        key=f"agent_image_{action_id}",
                    )
                    verification_features = []
                    verify_question = ""
                    verify_answer = ""
                    if action_type == "register_found":
                        st.info(
                            "隐藏验证为可选项。请询问只有物主容易知道、且未写在公开描述中的具体细节。"
                            "不要使用“是不是/有没有”或答案仅为“是/否”的问题。没有合适特征时将两项都留空，"
                            "后续认领会转人工审批和线下交接。"
                        )
                        verify_question = st.text_input(
                            "隐藏验证问题（可选）", placeholder="例如：保护套内侧有什么图案？",
                            key=f"agent_verify_q_{action_id}",
                        )
                        verify_answer = st.text_input(
                            "隐藏验证答案（可选）",
                            key=f"agent_verify_a_{action_id}",
                            help="输入时可见；提交后不公开，也不会发送给大模型。",
                        )
                        if verify_question.strip() and verify_answer.strip():
                            verification_features.append({
                                "question": verify_question.strip(), "answer": verify_answer.strip(),
                            })
                    col1, col2, col3 = st.columns(3)
                    confirm = col1.form_submit_button("确认登记", type="primary", use_container_width=True)
                    modify = col2.form_submit_button("修改", use_container_width=True)
                    cancel = col3.form_submit_button("取消", use_container_width=True)
                if cancel:
                    st.session_state["agent_pending_actions"].pop(action_id, None)
                    st.rerun()
                if modify:
                    st.session_state["agent_pending_actions"].pop(action_id, None)
                    st.session_state["agent_ui_messages"].append({
                        "role": "assistant", "content": "这份草稿已取消。请在聊天框中说明需要修改的字段和值。",
                    })
                    st.rerun()
                if confirm:
                    if action_type == "register_found" and bool(verify_question.strip()) != bool(verify_answer.strip()):
                        st.warning("隐藏验证问题和答案需要同时填写；如果没有明显特征，请将两项都留空。")
                    else:
                        problems = _verification_input_problems(
                            verify_question, verify_answer, draft.get("description", ""),
                        ) if verification_features else []
                        if problems:
                            st.warning("隐藏验证信息需要修改：\n\n- " + "\n- ".join(problems) + "。\n\n也可以清空问题和答案，改走人工审批。")
                        else:
                            image_path = _save_uploaded_image(uploaded) if uploaded else ""
                            secure = {"contact_alias": alias, "image_path": image_path}
                            if verification_features:
                                secure["verification_features"] = verification_features
                            _agent_execute_action(action, secure)
            elif action_type == "submit_claim":
                questions = display.get("questions") or []
                manual_only = display.get("manual_review_only") is True
                st.markdown("### 认领申请确认")
                st.write(f"拾物编号：**{_safe(display.get('found_item_id'))}**")
                if manual_only:
                    st.info(
                        "该物品没有线上验证问题，将直接提交人工核验。线下地点："
                        + str(display.get("handover_location") or "由工作人员确认")
                    )
                else:
                    st.caption("答案只在服务端受限库中比对，不会发送给大模型；结果仍须工作人员审核。")
                with st.form(f"agent_action_{action_id}"):
                    alias = st.text_input("认领人称呼", key=f"agent_claim_alias_{action_id}")
                    answers = [
                        st.text_input(
                            question,
                            key=f"agent_claim_{action_id}_{index}",
                            help="答案仅用于服务端核验，不会发送给大模型。",
                        )
                        for index, question in enumerate(questions)
                    ]
                    col1, col2 = st.columns(2)
                    confirm = col1.form_submit_button("提交认领申请", type="primary", use_container_width=True)
                    cancel = col2.form_submit_button("取消", use_container_width=True)
                if cancel:
                    st.session_state["agent_pending_actions"].pop(action_id, None)
                    st.rerun()
                if confirm:
                    if not manual_only and (not questions or any(not answer.strip() for answer in answers)):
                        st.warning("请完整回答全部验证问题。")
                    else:
                        secure = {"claimant_alias": alias}
                        if not manual_only:
                            secure["answers"] = answers
                        _agent_execute_action(action, secure)


def page_agent() -> None:
    _banner("智能助手", "用自然语言完成登记、查询、匹配与认领准备；写操作均需你确认")
    _agent_state()
    try:
        import llm as _agent_llm
        # 页面打开只做轻量配置检查；SDK 与 HTTP 客户端在首次发送消息时再创建。
        available = _agent_llm.llm_configured()
    except Exception:  # noqa: BLE001
        available = False
    if not available:
        st.error("智能助手暂不可用：DeepSeek 未配置或客户端初始化失败。原有业务页面仍可正常使用。")
        col1, col2, col3 = st.columns(3)
        col1.button("前往失物登记", use_container_width=True, on_click=_navigate, args=("失物登记",))
        col2.button("前往物品查询", use_container_width=True, on_click=_navigate, args=("物品大厅",))
        col3.button("前往拾物登记", use_container_width=True, on_click=_navigate, args=("拾物登记",))
        return

    for message in st.session_state["agent_ui_messages"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    _render_agent_cards()
    _render_agent_pending_actions()

    prompt = st.chat_input("例如：昨天下午在粤海图书馆丢了一个黑色耳机")
    if prompt:
        st.session_state["agent_cards"] = []
        st.session_state["agent_ui_messages"].append({"role": "user", "content": prompt})
        st.session_state["agent_model_messages"].append({"role": "user", "content": prompt})
        _agent_run()
        st.rerun()


# ---------------------------------------------------------------------------
# 路由与主入口
# ---------------------------------------------------------------------------

PAGES = {
    "智能助手": page_agent,
    "首页": page_home,
    "物品大厅": page_search,
    "失物登记": page_register_lost,
    "拾物登记": page_register_found,
    "智能匹配": page_match,
    "认领中心": page_claim,
    "数据分析": page_analysis,
    "算法实验": page_experiment,
}


def main() -> None:
    # 访问控制：口令验证通过前不渲染任何业务页面、不调用大模型、不操作数据库。
    if not _access_granted():
        return

    active_page = st.session_state.get("active_page", "智能助手")
    if active_page not in PAGES:
        active_page = "智能助手"

    nav_items = [
        ("智能助手", "智能助手", "nav_agent"),
        ("首页", "首页", "nav_home"),
        ("失物登记", "失物发布", "nav_lost"),
        ("拾物登记", "招领发布", "nav_found"),
        ("物品大厅", "物品查询", "nav_search"),
        ("认领中心", "认领中心", "nav_claim"),
    ]
    with st.container(key="top_header"):
        header_columns = st.columns([2.2, 1, 0.82, 0.9, 0.9, 0.9, 0.9], gap="small", vertical_alignment="center")
        with header_columns[0]:
            st.markdown(
                f"""
                <div class="inline-brand">
                    <div class="brand-fruit brand-fruit-lite" aria-hidden="true">荔</div>
                    <div class="brand-name"><span class="brand-red">荔园</span><span class="brand-green">寻物通</span></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        for column, (page, label, key) in zip(header_columns[1:], nav_items):
            with column:
                st.button(
                    label,
                    key=key,
                    type="primary" if page == active_page else "tertiary",
                    use_container_width=True,
                    on_click=_navigate,
                    args=(page,),
                )

    st.sidebar.markdown("### 荔园寻物通")
    st.sidebar.caption("校园失物招领 · 辅助工具")
    st.sidebar.button(
        "数据分析",
        use_container_width=True,
        on_click=_navigate,
        args=("数据分析",),
    )
    st.sidebar.button(
        "算法实验",
        use_container_width=True,
        on_click=_navigate,
        args=("算法实验",),
    )
    st.sidebar.markdown("---")
    st.sidebar.caption("匹配结果仅供人工核查，不构成归属认定。")

    st.sidebar.info("匹配能力由智能助手按需调用；模型状态将在相关功能运行时检测。")

    PAGES[active_page]()


if __name__ == "__main__":
    main()
