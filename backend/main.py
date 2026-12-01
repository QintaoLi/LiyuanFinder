"""荔园寻物通 FastAPI BFF 主入口（支持模式 B 单入口同域托管 React SPA）。"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import FRONTEND_DIST_DIR, get_data_mode
from common import BusinessError
from .routers import agent, analytics, auth, claims, items, matching, media

app = FastAPI(
    title="荔园寻物通 API",
    version="3.0.0",
    description="深圳大学校园失物招领系统 BFF 适配层（复用 scripts/ 业务内核与 SQLite WAL）",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _http_status_for(code: str) -> int:
    if code in {"not_found", "item_not_found", "media_not_found"}:
        return 404
    if code in {"unauthorized", "forbidden_media_path", "path_outside_project"}:
        return 403
    if code in {"verification_attempt_limit_reached"}:
        return 429
    if code in {"item_not_claimable", "duplicate_suspected"}:
        return 409
    return 400


@app.exception_handler(BusinessError)
async def business_error_handler(_request: Request, exc: BusinessError) -> JSONResponse:
    return JSONResponse(
        status_code=_http_status_for(exc.code),
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.get("/api/health", tags=["system"])
def health() -> dict:
    return {"status": "ok", "data_mode": get_data_mode()}


for r in (auth.router, media.router, items.router, matching.router, claims.router, agent.router, analytics.router):
    app.include_router(r, prefix="/api")


# 模式 B：单入口同域托管前端静态构建产物（frontend/dist）
if FRONTEND_DIST_DIR.is_dir():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="spa-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"error": {"code": "not_found", "message": "接口不存在"}})
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        try:
            candidate.relative_to(FRONTEND_DIST_DIR.resolve())
            if candidate.is_file():
                return FileResponse(candidate)
        except ValueError:
            pass
        index_html = FRONTEND_DIST_DIR / "index.html"
        if index_html.is_file():
            return FileResponse(index_html)
        return JSONResponse(status_code=404, content={"error": {"code": "frontend_not_built", "message": "前端尚未构建"}})
