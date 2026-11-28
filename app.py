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
    with st.container():
        st.markdown("## 🔒 荔园寻物通 · 访问验证")
        st.caption("本系统用于课堂受限测试，请输入共享测试口令后进入。")
        password = st.text_input("测试口令", type="password", key="access_password_input")
        if st.button("验证并进入", type="primary"):
            if password and password == APP_ACCESS_PASSWORD:
                st.session_state["access_granted"] = True
                st.rerun()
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

from common import (
    BusinessError,
    data_path,
    load_json,
    load_category_knowledge,
    load_campus_knowledge,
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


def _item_card_html(record: dict, relevance: float | None = None) -> str:
    """生成信息流物品卡；公开字段均先转义。"""
    location = record.get("location") or {}
    title = record.get("subcategory") or record.get("category") or "未分类物品"
    color = record.get("color") or "颜色未注明"
    type_label = "失物" if record.get("type") == "lost" else "拾物"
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
                <span>▣</span> {_safe(record.get('event_time'))}{relevance_html}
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

# 参考图复刻层：以生成的荔枝/校园摄影素材作为真实首页主视觉。
_HERO_BACKGROUND_URI = _file_data_uri("assets/hero-lychee-campus.png")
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
    """.replace("__HERO_URI__", _HERO_BACKGROUND_URI),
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
            st.warning("⚠️ 检测到高度相似的失物登记，为避免重复发布，系统未直接写入。")
            st.json(result.get("duplicate_check", {}))
            st.info(
                "如需确认是同一件事且仍要登记，请在下方勾选确认后再次提交；"
                "系统不会自动合并或删除任何记录。"
            )
        elif status == "registered":
            item = result.get("item", {})
            st.success(f"✅ 失物登记成功，编号 {item.get('id')}。")
            st.json(item)
            _cached_load_json.clear()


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
        submitted = st.form_submit_button("登记拾物", type="primary")

    if submitted:
        if not text.strip():
            st.warning("请填写物品文字描述（图片不能替代文字描述）。")
            return

        image_path = _save_uploaded_image(uploaded)

        payload = {
            "data_mode": DATA_MODE,
            "confirm": True,
            "text": text,
            "contact_alias": contact_alias,
            "image_path": image_path,
        }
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
            st.warning("⚠️ 检测到高度相似的拾物登记，为避免重复发布，系统未直接写入。")
            st.json(result.get("duplicate_check", {}))
        elif status == "registered":
            item = result.get("item", {})
            st.success(f"✅ 拾物登记成功，编号 {item.get('id')}。")
            st.json(item)
            _cached_load_json.clear()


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
    preferred_index = found_ids.index(preferred_id) if preferred_id in found_ids else 0
    found_id = st.selectbox("选择要认领的拾物编号", found_ids, index=preferred_index)

    get_q = st.button("获取验证问题")
    if get_q:
        outcome = _call_business(_verify_claim, {"data_mode": DATA_MODE, "found_item_id": found_id})
        if not outcome["ok"]:
            st.error(f"获取验证问题失败：{outcome['error']['message']}")
        else:
            result = outcome["result"]
            st.session_state["claim_found_id"] = found_id
            st.session_state["claim_questions"] = result.get("questions", [])
            st.session_state["claim_attempts_used"] = result.get("attempts_used", 0)
            st.session_state["claim_attempt_limit"] = result.get("attempt_limit", 5)

    # 2. 回答并提交
    questions = st.session_state.get("claim_questions", [])
    if questions:
        st.markdown('<div class="section-title">验证问题</div>', unsafe_allow_html=True)
        st.markdown(
            f"剩余验证次数：{st.session_state.get('claim_attempt_limit', 5) - st.session_state.get('claim_attempts_used', 0)}"
        )
        answers = []
        for i, q in enumerate(questions):
            answers.append(st.text_input(f"问题 {i + 1}：{q}", key=f"claim_q_{i}"))

        alias = st.text_input("认领人称呼", placeholder="如：赵同学")
        submit = st.button("提交认领申请", type="primary")
        if submit:
            if any(not a.strip() for a in answers):
                st.warning("请回答所有验证问题。")
                return
            payload = {
                "data_mode": DATA_MODE,
                "found_item_id": st.session_state.get("claim_found_id"),
                "answers": answers,
                "claimant_alias": alias or "线下认领人",
                "confirm": True,
            }
            outcome = _call_business(_verify_claim, payload)
            if not outcome["ok"]:
                st.error(f"提交失败：{outcome['error']['message']}")
            else:
                result = outcome["result"]
                st.success(
                    f"✅ 认领申请已提交，编号 {result.get('claim', {}).get('id', '—')}。"
                    f"状态：待人工审核。"
                )
                st.info(result.get("message", ""))
                _cached_load_json.clear()

    # 3. 我的认领申请状态（公开字段）
    st.markdown('<div class="section-title">认领申请状态（待人工审核）</div>', unsafe_allow_html=True)
    claims = _claims()
    pending = [c for c in claims if c.get("status") == "pending_human_review"]
    if pending:
        for claim in pending:
            st.markdown(
                f"- 申请 {claim.get('id')} · 拾物 {claim.get('found_item_id')} · "
                f"状态：**待人工审核** · 提交于 {claim.get('created_at', '—')}"
            )
    else:
        st.info("当前没有待审核的认领申请。")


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
# 路由与主入口
# ---------------------------------------------------------------------------

PAGES = {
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

    active_page = st.session_state.get("active_page", "首页")
    if active_page not in PAGES:
        active_page = "首页"

    nav_items = [
        ("首页", "首页", "nav_home"),
        ("失物登记", "失物发布", "nav_lost"),
        ("拾物登记", "招领发布", "nav_found"),
        ("物品大厅", "物品查询", "nav_search"),
        ("智能匹配", "智能匹配", "nav_match"),
        ("认领中心", "认领中心", "nav_claim"),
    ]
    with st.container(key="top_header"):
        header_columns = st.columns([2.45, 1, 1, 1, 1, 0.86, 0.86], gap="small", vertical_alignment="center")
        with header_columns[0]:
            st.markdown(
                f"""
                <div class="inline-brand">
                    <div class="brand-fruit"><img src="{_HERO_BACKGROUND_URI}" alt=""></div>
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

    st.sidebar.info("模型能力状态将在进入智能匹配或数据分析页面时检测。")

    PAGES[active_page]()


if __name__ == "__main__":
    main()
