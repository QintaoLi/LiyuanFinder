# LiyuanFinder 开发约定

- 以当前本地 React/FastAPI 版本为基线，保留红白主题、品牌素材和旧业务入口。
- Windows 本机运行 `powershell -ExecutionPolicy Bypass -File .\start_local.ps1`，或分别构建前端并启动 `python -m uvicorn backend.main:app`。课后接手先读 [完整交接](../Deliverables/PROJECT_HANDOVER.md)。
- 新寻物界面位于 `frontend/src/features/finder/`。API 契约在 `backend/routers/finder.py`，规则、事务和外部服务在 `backend/services/finder_*.py`。
- 持续任务与模拟数据按签名浏览器会话隔离。用 `LIYUAN_FINDER_DEMO` 控制课堂入口。修改事件时保留通知唯一约束和关闭任务语义。
- 地点与规则复用 `knowledge/` 和 `scripts/`。示意坐标与高德 GCJ-02 分开。模型建议只用于草稿，用户确认后才入档。
- API 密钥仅在本机环境变量和被忽略的配置文件中使用。公开素材和测试使用合成记录。
- 原 `app.py`、CLI、历史报告与课程 PPT 仍可追溯。实验数据引用 [原报告](reports/experiments/report.md)，避免把模拟指标用于真实找回率。
- 关键 UI 改动运行 `npm --prefix frontend run build`；API 回归运行 `python -m pytest backend/tests`。