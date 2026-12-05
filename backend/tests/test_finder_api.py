"""Finder API contract and regression coverage for session-local demo reset."""
from __future__ import annotations

import base64
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import finder_providers as providers
from backend.services import finder_store as store


def _endpoint(path: str) -> str:
    return f"/api/finder/{path}"


def test_classroom_lifecycle_and_isolation(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(store, "legacy_candidates", lambda: [])
    database = tmp_path / "finder.sqlite3"
    monkeypatch.setenv("LIYUAN_FINDER_DB", str(database))
    monkeypatch.setenv("LIYUAN_FINDER_DEMO", "true")
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "")
    monkeypatch.setenv("LIYUAN_FINDER_ENABLE_CLOUD", "true")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "unused-test-value")

    def unexpected_call(*args, **kwargs):
        raise AssertionError("Demo may never send content to a cloud provider")

    monkeypatch.setattr(providers, "_json_request", unexpected_call)
    with TestClient(app) as student, TestClient(app) as other_student:
        config = student.get(_endpoint("config")).json()
        assert config["demo_enabled"]
        places = student.get(_endpoint("locations")).json()
        locations = {place["id"]: place for place in places["places"]}
        intake = student.post(_endpoint("extract"), json={
            "kind": "lost", "text": config["demo_text"], "demo": True, "allow_cloud": True,
        })
        assert intake.status_code == 200, intake.json()
        draft = intake.json()["draft"]
        assert draft["spatial_type"] == "route"
        assert [locations[key]["name"] for key in draft["place_ids"]] == ["汇典楼", "凯风餐厅", "西苑宿舍区"]
        request = {"draft": draft, "demo": True, "extract_id": intake.json()["extract_id"], "allow_cloud": True}
        assert other_student.post(_endpoint("tasks"), json=request).status_code == 404
        entered = student.post(_endpoint("tasks"), json=request)
        assert entered.status_code == 200, entered.json()
        task = entered.json()["task"]
        assert task["status"] == "active" and task["candidates"] == []
        publication = student.post(_endpoint("demo/found")).json()
        assert publication["notified"] == 1
        assert student.post(_endpoint("demo/found")).json()["notified"] == 0
        assert other_student.get(_endpoint("notifications"), params={"demo": True}).json() == {"notifications": []}
        notes = student.get(_endpoint("notifications"), params={"demo": True}).json()["notifications"]
        assert len(notes) == 1 and notes[0]["task_id"] == task["id"]
        updated = student.get(_endpoint("tasks"), params={"demo": True}).json()["tasks"][0]
        candidate, = updated["candidates"]
        assert candidate["score"] == 100 and candidate["coverage"] == 1.0 and not candidate["conflicts"]
        assert any("地点一致" in detail and "凯风餐厅" in detail for detail in candidate["evidence"])
        assert "拾取时间与遗失窗口相容。" in candidate["evidence"]
        assert candidate["image"].startswith("data:image/jpeg;base64,")
        assert "蓝色" not in candidate["claim_question"]
        claim = _endpoint(f"tasks/{task['id']}/claim")
        assert student.post(claim, json={"found_id": candidate["found_id"], "answer": "红色月亮", "demo": True}).json()["status"] == "incorrect"
        assert student.post(claim, json={"found_id": candidate["found_id"], "answer": "蓝色星星", "demo": True}).json()["status"] == "needs_review"
        closure = _endpoint(f"tasks/{task['id']}/close")
        assert student.post(closure, json={"demo": True}).json()["task"]["status"] == "closed"
        assert other_student.post(closure, json={"demo": True}).status_code == 404
        assert other_student.post(_endpoint("demo/reset")).json() == {"ok": True}
        assert len(student.get(_endpoint("tasks"), params={"demo": True}).json()["tasks"]) == 1
        formal = student.post(_endpoint("tasks"), json={"draft": draft, "demo": False})
        assert formal.status_code == 200, formal.json()
        assert student.post(_endpoint("demo/reset")).json() == {"ok": True}
        assert student.get(_endpoint("tasks"), params={"demo": True}).json() == {"tasks": []}
        assert student.get(_endpoint("notifications"), params={"demo": True}).json() == {"notifications": []}
        assert len(student.get(_endpoint("tasks")).json()["tasks"]) == 1

    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM finder_claims").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM finder_found WHERE demo=1").fetchone()[0] == 0


def test_live_configuration_requires_user_opt_in_and_keeps_typed_attributes(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("LIYUAN_FINDER_DB", str(tmp_path / "finder.sqlite3"))
    monkeypatch.setenv("LIYUAN_FINDER_ENABLE_CLOUD", "true")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "unused-test-value")
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "")
    invocations = []

    def model(text, image, categories):
        invocations.append(text)
        return {"title": "黑色耳机", "color": "黑色", "brand": "Sony"}

    monkeypatch.setattr(providers, "extract_attributes", model)
    with TestClient(app) as client:
        request = {"text": "我丢了白色 AirPods", "kind": "lost"}
        local = client.post(_endpoint("extract"), json=request).json()
        assert local["draft"]["color"] == "白色"
        assert invocations == []
        assisted = client.post(_endpoint("extract"), json={**request, "allow_cloud": True}).json()
        assert assisted["draft"]["title"] == "AirPods"
        assert assisted["draft"]["color"] == "白色"
        assert assisted["draft"]["brand"] == "Apple"
        assert len(invocations) == 1 and providers.VISION_MODEL in assisted["source"]
        bad_image = "data:image/png;base64," + base64.b64encode(b"not an image").decode("ascii")
        response = client.post(_endpoint("extract"), json={**request, "image": bad_image})
        assert response.status_code == 400
        assert bad_image not in response.text


def test_formal_found_is_an_event_across_sessions_and_cloud_embedding_contract(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(store, "legacy_candidates", lambda: [])
    monkeypatch.setenv("LIYUAN_FINDER_DB", str(tmp_path / "finder.sqlite3"))
    monkeypatch.setenv("LIYUAN_FINDER_ENABLE_CLOUD", "true")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "unused-test-value")
    monkeypatch.setenv("APP_ACCESS_PASSWORD", "")
    vectors = [1.] + [0.] * (providers.VECTOR_DIMENSIONS - 1)
    provider_inputs = []

    def reply(request, **kwargs):
        import json
        assert request.full_url.endswith(providers.EMBEDDING)
        body = json.loads(request.data)
        provider_inputs.append(body)
        entries = [{"index": index, "embedding": vectors} for index, _ in enumerate(body["input"]["contents"])]
        return {"output": {"embeddings": list(reversed(entries))}}

    monkeypatch.setattr(providers, "_json_request", reply)
    with TestClient(app) as owner, TestClient(app) as finder:
        found_place = next(place for place in owner.get(_endpoint("locations")).json()["places"] if place["name"] == "汇典楼")
        draft = {
            "title": "AirPods", "category": "电子产品", "brand": "Apple", "color": "白色",
            "description": "透明套白色 AirPods。", "start": "2026-12-04T12:30",
            "end": "2026-12-04T13:00", "place_ids": [found_place["id"]],
        }
        task = owner.post(_endpoint("tasks"), json={"draft": draft, "allow_cloud": True}).json()["task"]
        assert task["candidates"] == []
        from backend.services.finder_domain import demo_photo
        received = finder.post(_endpoint("found"), json={
            "draft": {**draft, "start": "2026-12-04T13:00"},
            "image": demo_photo(), "allow_cloud": True,
        }).json()
        assert received["notified"] == 1
        own, = finder.get(_endpoint("found")).json()["records"]
        assert own["id"] == received["found_id"] and own["title"] == draft["title"]
        assert owner.get(_endpoint("found")).json()["records"] == []
        assert len(provider_inputs) == 2
        assert [list(entry) for entry in provider_inputs[1]["input"]["contents"]] == [["text"], ["image"]]
        updated = owner.get(_endpoint("tasks")).json()["tasks"][0]
        candidate, = updated["candidates"]
        assert any("文字→图片" in reason for reason in candidate["evidence"])
        result = owner.post(_endpoint(f"tasks/{task['id']}/claim"), json={
            "found_id": candidate["found_id"], "answer": "保护壳内侧有折痕。",
        })
        assert result.json()["status"] == "needs_review"
        assert "折痕" not in owner.get(_endpoint("tasks")).text
        assert finder.get(_endpoint("tasks")).json() == {"tasks": []}
        assert owner.post(_endpoint(f"tasks/{task['id']}/close"), json={}).status_code == 200
        later = finder.post(_endpoint("found"), json={"draft": draft}).json()
        assert later["notified"] == 0


def test_gcj02_geometries_keep_real_location_separate():
    from backend.services.finder_domain import Draft, score_candidate
    from backend.services.finder_geo import CENTRES, distance_evidence

    lng, lat = CENTRES["粤海校区"]

    def point(x, y):
        return {
            "name": "校内地图标点", "campus": "粤海校区",
            "lng": lng + x, "lat": lat + y, "source": "amap_click", "crs": "GCJ-02",
        }

    found = Draft(title="白色耳机", category="电子产品", color="白色",
                  geo_points=[point(.00029, 0)]).model_dump()
    lost = Draft(title="白色耳机", category="电子产品", color="白色",
                 geo_points=[point(0, 0)]).model_dump()
    candidate = score_candidate({"draft": lost}, {"id": "sample", "draft": found})
    assert candidate
    assert any("约 30 米" in line and "GCJ-02" in line for line in candidate["evidence"])
    assert candidate["coverage"] == .75
    route = {**lost, "spatial_type": "route", "geo_points": [point(0, 0), point(.00058, 0)]}
    area = {**lost, "spatial_type": "area", "geo_points": [
        point(0, -.001), point(.00058, -.001), point(.00058, .001), point(0, .001),
    ]}
    assert distance_evidence(route, found)[0] == 1.0
    assert distance_evidence(area, found)[0] == 1.0
    assert distance_evidence(lost, {**found, "geo_points": []}) is None
