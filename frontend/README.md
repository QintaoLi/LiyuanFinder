# 荔园寻物通前端（React 19 + TypeScript + Vite 6 + Tailwind v4）

## 本地开发（双进程热更新）

1. 启动 FastAPI BFF（项目根目录）：
   ```powershell
   $env:LIYUAN_DATA_MODE="test"
   .\.venv\Scripts\uvicorn.exe backend.main:app --reload --port 8000
   ```
2. 启动 Vite 开发服务器（`frontend/` 目录，自动将 `/api` 代理至 `:8000`）：
   ```powershell
   npm install
   npm run dev
   ```
   浏览器访问 <http://127.0.0.1:5173>。

## 生产构建（模式 B：FastAPI 单入口同域托管）

```powershell
npm run build
```

构建产物输出至 `frontend/dist/`。重启 `uvicorn backend.main:app --port 8000` 后，FastAPI 将自动托管 `/assets/*` 与 SPA 路由，无需在服务器运行 Node.js。

## 从后端更新 OpenAPI 类型定义

当 `backend/` 接口契约变化时，启动后端后运行：

```powershell
npm run gen:api
```
