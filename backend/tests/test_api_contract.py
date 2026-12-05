"""FastAPI BFF 契约与安全红线测试（全部运行在 LIYUAN_DATA_MODE=test 隔离库上）。"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))


@pytest.fixture(autouse=True)
def _isolated_test_env(tmp_path, monkeypatch):
    """强制使用 test 数据模式与临时会话库，绝不污染 data/liyuan.db。"""
    monkeypatch.setenv("LIYUAN_DATA_MODE", "test")
    monkeypatch.delenv("APP_ACCESS_PASSWORD", raising=False)

    import common
    from backend.services import session_store

    previous_db_path = common._default_db_path
    monkeypatch.setattr(
        common, "_default_db_path",
        lambda mode: tmp_path / "business_test.db" if mode == "test" else previous_db_path(mode),
    )
    temp_session_db = tmp_path / "web_sessions_test.db"
    monkeypatch.setattr(session_store, "WEB_SESSION_DB_PATH", temp_session_db)
    # 清理线程局部连接缓存以指向临时会话库
    if hasattr(session_store._local, "conns"):
        for conn in session_store._local.conns.values():
            try:
                conn.close()
            except Exception:
                pass
        session_store._local.conns = {}

    yield


@pytest.fixture()
def client():
    from backend.main import app

    return TestClient(app)


def test_health_and_bootstrap(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.json()["data_mode"] == "test"

    boot = client.get("/api/meta/bootstrap")
    assert boot.status_code == 200
    data = boot.json()
    assert len(data["categories"]) > 0
    assert "粤海校区" in data["campuses"]
    assert "capabilities" in data


def test_access_password_gate(monkeypatch):
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "szu-test-secret")
    from backend.main import app

    c = TestClient(app)
    assert c.get("/api/meta/bootstrap").status_code == 401
    assert c.post("/api/auth/login", json={"password": "wrong"}).status_code == 401

    ok = c.post("/api/auth/login", json={"password": "szu-test-secret"})
    assert ok.status_code == 200
    assert ok.json()["authenticated"] is True
    assert c.get("/api/meta/bootstrap").status_code == 200

    c.post("/api/auth/logout")
    assert c.get("/api/meta/bootstrap").status_code == 401


def test_items_list_never_leaks_private_fields(client: TestClient):
    res = client.get("/api/items?item_type=all&status=all&page=1&page_size=20")
    assert res.status_code == 200
    body = res.json()
    assert "results" in body
    for entry in body["results"]:
        item = entry["item"]
        assert "contact_alias" not in item
        assert "verification_features" not in item
        assert "checks" not in item


def test_register_found_rejects_closed_question(client: TestClient):
    res = client.post(
        "/api/items/found",
        json={
            "text": "2026年11月28日15:00在粤海校区图书馆拾到一条黑色编织数据线。",
            "verification_features": [{"question": "是不是编织线？", "answer": "是"}],
        },
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_verification_feature"


def test_media_upload_thumbnail_and_path_traversal_block(client: TestClient):
    # 1. 合法图片上传与 WebP 缩略图 + ETag 304
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), color=(201, 69, 72)).save(buf, format="PNG")
    upload = client.post(
        "/api/media/upload",
        files={"file": ("test_item.png", buf.getvalue(), "image/png")},
    )
    assert upload.status_code == 200
    thumb_url = upload.json()["thumb_url"]
    img_res = client.get(thumb_url)
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/webp"
    etag = img_res.headers.get("etag")
    assert etag
    cached = client.get(thumb_url, headers={"If-None-Match": etag})
    assert cached.status_code == 304

    # 2. 路径穿越与敏感目录拦截
    assert client.get("/api/media/data/liyuan.db").status_code == 403
    assert client.get("/api/media/scripts/common.py").status_code == 403


def test_agent_action_session_isolation_and_idempotency():
    from backend.main import app
    from backend.services.session_store import save_pending_action

    c1 = TestClient(app)
    c2 = TestClient(app)

    # 先建立两个独立会话 Cookie
    c1.get("/api/agent/session")
    c2.get("/api/agent/session")

    from backend.deps import _verify, SID_COOKIE

    sid1 = _verify(c1.cookies.get(SID_COOKIE))
    assert sid1

    action = {
        "action_id": "act-test-001",
        "action_type": "register_lost",
        "display_payload": {"draft": {"description": "测试黑色耳机"}},
        "internal_payload": {"data_mode": "test"},
    }
    save_pending_action(sid1, action)

    # 会话 2 试图执行会话 1 的 pending_action -> 必须 404 拒绝
    cross = c2.post("/api/agent/actions/act-test-001/execute", json={"contact_alias": "攻击者"})
    assert cross.status_code == 404

    # 会话 1 执行成功，且敏感字段 contact_alias 不进入 model_messages
    fake_exec = {
        "action_type": "register_lost",
        "result": {"status": "registered", "item": {"id": "L999999", "contact_alias": "秘密称呼"}},
    }
    with patch("backend.routers.agent.execute_pending_action", return_value=fake_exec), \
         patch("backend.routers.agent.match_items", return_value={"candidates": [], "source_item": {"id": "L999999"}}):
        ok = c1.post("/api/agent/actions/act-test-001/execute", json={"contact_alias": "秘密称呼"})
        assert ok.status_code == 200
        # 重复提交同一 action_id -> 409 幂等拒绝
        dup = c1.post("/api/agent/actions/act-test-001/execute", json={"contact_alias": "秘密称呼"})
        assert dup.status_code == 409

    from backend.services.session_store import get_agent_session

    state = get_agent_session(sid1)
    assert "秘密称呼" not in str(state["model_messages"])
    assert "秘密称呼" not in str(state["ui_messages"])


def test_spa_static_serving_mode_b(client: TestClient):
    """验证模式 B：frontend/dist 存在时，FastAPI 单入口同域托管 SPA 与深链路由。"""
    dist_index = PROJECT_ROOT / "frontend" / "dist" / "index.html"
    if not dist_index.is_file():
        pytest.skip("frontend/dist 尚未构建")
    root = client.get("/")
    assert root.status_code == 200
    assert "荔园寻物通" in root.text
    deep_link = client.get("/claim?itemId=F000001")
    assert deep_link.status_code == 200
    assert "荔园寻物通" in deep_link.text
    missing_api = client.get("/api/nonexistent")
    assert missing_api.status_code == 404


def test_item_public_translation_and_cache(client: TestClient):
    """验证按需翻译接口：仅翻译公开字段，第二次请求直接命中本地缓存（不污染测试库）。"""
    import uuid
    from common import data_path, load_json, save_json

    nonce = uuid.uuid4().hex[:6]
    reg = client.post(
        "/api/items/found",
        json={
            "text": f"2026-11-29 14:00 粤海校区 汇典楼 拾到 黑色 折叠雨伞，伞柄带蓝色挂绳（批次 {nonce}）。",
            "contact_alias": "不应被翻译的私密联系人",
            "duplicate_acknowledged": True,
            "verification_features": [
                {"question": "伞柄挂绳上有什么图案？", "answer": "小海豚吊坠"},
            ],
        },
    )
    assert reg.status_code == 200
    item_id = reg.json()["item"]["id"]

    calls: list[str] = []

    def fake_translate(text: str, target_lang: str = "en") -> str:
        calls.append(text)
        assert "不应被翻译的私密联系人" not in text
        assert "小海豚吊坠" not in text
        return "Black folding umbrella with a blue wrist strap."

    try:
        with patch("backend.routers.items.llm.translate_public_text", side_effect=fake_translate):
            r1 = client.post(f"/api/items/found/{item_id}/translate?target_lang=en")
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["description"] == "Black folding umbrella with a blue wrist strap."
            assert d1["cached"] is False
            assert len(calls) >= 1

            # 第二次请求命中缓存，不再触发 LLM 调用
            prev_calls = len(calls)
            r2 = client.post(f"/api/items/found/{item_id}/translate?target_lang=en")
            assert r2.status_code == 200
            d2 = r2.json()
            assert d2["description"] == "Black folding umbrella with a blue wrist strap."
            assert d2["cached"] is True
            assert len(calls) == prev_calls
    finally:
        # 清理本条临时测试记录，保持 tests/data/liyuan_test.db 干净
        found_path = data_path("found_items.json", "test")
        cleaned = [i for i in load_json(found_path, []) if i.get("id") != item_id]
        save_json(found_path, cleaned)


