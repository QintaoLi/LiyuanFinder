# 荔园寻物通（LiyuanFinder）前后端重构与双语升级交接文档

> **文档版本**：v3.1  
> **适用仓库**：`https://github.com/QintaoLi/LiyuanFinder`  
> **适用对象**：项目组成员、前端/后端维护者、部署运维人员  

---

## 1. 重构背景与成果总览

项目早期采用单文件 Streamlit 应用（`app.py`，2,383 行）承载全部页面与交互。本次重构在 **100% 保留原有 `scripts/` 业务内核、SQLite WAL 数据层与安全边界** 的前提下，完成了现代前后端分离架构升级与体验打磨：

| 维度 | 重构前（v2 Streamlit） | 重构后（v3 FastAPI BFF + React SPA） |
| :--- | :--- | :--- |
| **架构形态** | 单文件 `app.py` 全量重跑刷新 | 轻量 FastAPI BFF (`backend/`) + React 19 TypeScript SPA (`frontend/`) |
| **核心业务复用** | 直接调用 `scripts/*.py` | `backend/` 仅做 HTTP 适配，100% 复用 `scripts/` 业务函数与 SQLite WAL |
| **首屏与性能** | 全量重载、图表与业务耦合 | Vite 分包 + ECharts 路由级懒加载 + Pillow WebP 缩略图服务（适配 2C2G 3Mbps） |
| **视觉与动效** | 默认组件模板风格 | 冷白瓷釉画廊色系 + 深大勃艮第酒红 `#7A1B33` + Inter 字体 + 物理微动效 |
| **国际化（留学生）** | 仅中文 | 全站中/英一键切换（`ZH / EN`）+ 全量结构化英文字典 + 公开描述按需 AI 翻译缓存 |
| **部署兼容性** | 端口 8501 | **模式 B 单入口同域托管**（FastAPI 直接托管 `frontend/dist`），支持与旧版双跑平滑切换 |

> **零破坏承诺**：原有 `app.py` 未做删改，`scripts/` 目录仅在 `scripts/llm.py` 末尾新增了一个纯公开文本翻译函数 `translate_public_text()`，不影响任何已有脚本、单元测试或旧版 Streamlit 运行。

---

## 2. 目录结构与关键文件

```text
project/
├── app.py                              # 旧版 Streamlit 前端（完整保留，可随时回滚）
├── liyuan-web.service                  # 新版生产 systemd 服务配置（模式 B）
├── scripts/                            # 原有核心业务脚本（基本零改动）
│   └── llm.py                          # 新增 translate_public_text()（带 PII 脱敏与限流）
├── knowledge/                          # 深大 78 栋楼宇、36 细类、匹配权重知识库
├── backend/                            # 【新增】FastAPI BFF 适配层
│   ├── main.py                         # FastAPI 入口、统一异常处理、模式 B 静态 SPA 托管
│   ├── config.py                       # 环境变量、路径与数据模式解析
│   ├── deps.py                         # 签名 HttpOnly Cookie 鉴权与会话 sid 依赖
│   ├── schemas.py                      # Pydantic 请求/响应模型
│   ├── routers/
│   │   ├── auth.py                     # 访问密码门禁与 /api/meta/bootstrap 能力探测
│   │   ├── items.py                    # 物品查询、登记、详情、按需翻译 (/translate)
│   │   ├── matching.py                 # 多维匹配与多轮智能追问
│   │   ├── claims.py                   # 认领验证问题拉取、认领提交与本会话认领记录
│   │   ├── agent.py                    # 智能助手对话与 HITL 待确认卡片执行
│   │   ├── media.py                    # 安全图片上传与 Pillow WebP 缩略图分发
│   │   └── analytics.py                # 统计分析总览与算法实验对比数据
│   ├── services/
│   │   ├── session_store.py            # 独立会话库 (.cache/web_sessions.db)：Agent 会话 / PendingAction / 翻译缓存
│   │   └── media_service.py            # 路径穿越防护、格式校验与缩略图缓存
│   └── tests/
│       └── test_api_contract.py        # 8 项核心契约与安全边界自动化测试
├── frontend/                           # 【新增】React 19 + Vite 6 + Tailwind v4 SPA
│   ├── index.html                      # 入口 HTML（冷白底色 #F9F9F8、深大酒红 favicon）
│   ├── public/assets/                  # 定制品牌视觉资源（logo-mark.webp/png, favicon.png, og-cover.webp）
│   └── src/
│       ├── main.tsx                    # 挂载 QueryClientProvider + I18nProvider
│       ├── index.css                   # 全局设计 Token、点阵背景、按钮光影与卡片态
│       ├── app/
│       │   ├── App.tsx                 # 路由配置、权限门禁与 ECharts 页面懒加载
│       │   └── Layout.tsx              # 顶栏导航（含 EN/中文 切换）与紧凑深色页脚（含 GitHub / 邮箱）
│       ├── shared/
│       │   ├── api/
│       │   │   ├── client.ts           # 统一 fetch 客户端与 ApiError（支持 AbortSignal）
│       │   │   ├── queries.ts          # 统一查询键 itemsKeys、列表/详情拉取与精准缓存失效
│       │   │   └── types.ts            # 公开物品、匹配依据与引导接口类型定义
│       │   ├── lib/
│       │   │   ├── format.ts           # 时间与样式合并工具
│       │   │   └── validation.ts       # 登记页与智能助手共享的图片与防冒领题答校验
│       │   ├── i18n/
│       │   │   ├── index.tsx           # I18nProvider + 颜色/36细类/78楼宇/楼层词典 + 原文辨认标题策略
│       │   │   └── useItemTranslation.ts # 按 type:id 严格隔离的按需翻译 Hook
│       │   └── components/             # ItemCard, ItemDetailDrawer(无障碍焦点陷阱), CategoryPlaceholder, EChartBox(实例复用), MotionPrimitives
│       └── features/                   # 业务页面模块（home, items, register, matching, claim, agent, analytics, auth）
└── docs/
    ├── asset_generation_prompts.md     # 品牌视觉素材规范
    └── FRONTEND_REFACTOR_HANDOFF.md    # 本文档
```

---

## 3. 后端 FastAPI BFF 架构与安全边界

### 3.1 API 路由总览（统一挂载在 `/api` 前缀下）
- **系统与鉴权**：
  - `GET /api/health`：健康检查与当前 `data_mode`
  - `GET /api/auth/status`、`POST /api/auth/login`、`POST /api/auth/logout`：可选访问密码门禁（HMAC 签名 `HttpOnly` Cookie）
  - `GET /api/meta/bootstrap`：返回校区、类目、DeepSeek/Embedding 可用状态与校园楼宇图谱统计
- **物品与按需翻译**：
  - `GET /api/items/summary`：首页实时台账（在招领、已归还、失物总数等）
  - `GET /api/items`：多条件筛选、关键词检索、排序与分页
  - `GET /api/items/{item_type}/{item_id}`：单条公开详情
  - `POST /api/items/lost`、`POST /api/items/found`：登记失物/拾物（含防冒领封闭式问题服务端校验）
  - `POST /api/items/{item_type}/{item_id}/translate?target_lang=en`：按需翻译公开描述与交接地点，结果写入本地 SQLite 缓存
- **智能匹配与追问**：
  - `POST /api/matching/run`：执行多维加权匹配（支持自适应/固定权重与 7 维评分拆解）
  - `POST /api/matching/questioning/{start|answer|apply}`：候选接近时的多轮智能追问与信息写回
- **认领与媒体**：
  - `GET /api/claims/questions/{found_item_id}`、`POST /api/claims`、`GET /api/claims/mine`
  - `POST /api/media/upload`、`GET /api/media/{path}?w=480`（WebP 缩略图生成与缓存）
- **智能助手与数据分析**：
  - `GET /api/agent/session`、`POST /api/agent/messages`、`POST /api/agent/session/reset`
  - `POST /api/agent/actions/{action_id}/execute`、`DELETE /api/agent/actions/{action_id}`
  - `GET /api/analytics/overview`、`POST /api/analytics/refresh`、`GET /api/analytics/experiments`

### 3.2 严格坚守的安全与隐私红线
1. **公开脱敏**：所有物品列表/详情/翻译接口均强制经过 `common.public_item()`，**严禁泄露** `contact_alias`、隐藏验证答案、内部核验记录。
2. **HITL（人机确认）写库**：智能助手不能直接写库，所有登记/认领均生成带 `sid` 归属校验、TTL 和原子幂等锁的 `PendingAction` 卡片，由用户在前端显式确认执行；敏感补充信息（称呼、验证答案）直交服务端，绝不进入 LLM 上下文。
3. **会话与业务库物理隔离**：Web 会话上下文、`PendingAction`、翻译缓存统一存放在 `.cache/web_sessions.db`，不污染正式业务库 `data/liyuan.db`。
4. **路径穿越防护**：`/api/media/*` 严格限制在 `images/` 目录内，拒绝 `../` 与任意非白名单路径。

---

## 4. 前端设计系统与双语方案

### 4.1 技术栈
- **核心框架**：React 19 + TypeScript 5.7 + Vite 6 + Tailwind CSS v4
- **状态与请求**：TanStack Query v5 + React Router v7
- **视觉与动效**：`@fontsource-variable/inter`、`@phosphor-icons/react`（`duotone` 双色类目图标）、`lucide-react`（线性 UI 图标）、`motion`（`LazyMotion` + `MotionConfig reducedMotion="user"`）、`echarts`（路由级 `React.lazy` 按需加载）

### 4.2 视觉色板与质感规范
- **冷白瓷釉画廊底色**：主画布 `#F9F9F8`、纯白卡片 `#FFFFFF`、浅灰分层 `#F2F2F1`、中性边框 `#E6E6E4`
- **品牌色（深大勃艮第酒红）**：主色 `#7A1B33`、悬停 `#611428`、淡酒红底 `#FBF4F6`
- **辅助主色（曜石黑）**：主墨色 `#18181B`、次级文字 `#52525B`、弱化文字 `#71717A`
- **页脚**：紧凑深色双行结构（约 `108px` 高），含 4 个精简导航入口 + GitHub 仓库链接 + 联系邮箱

### 4.3 中英双语架构（两层方案）
1. **第一层（零延迟静态精准词典）**：[src/shared/i18n/index.tsx](file:///c:/01Works/LiyuanFinder/project/frontend/src/shared/i18n/index.tsx)
   - 覆盖全部 UI 文案、校区、状态、**常见颜色词表**、**36 个标准物品细类**、**78 栋深大两校区楼宇**及楼层转换规则（`一楼` → `1F`、`负一楼` → `B1`）。
   - 统一通过 `itemTitle(item)` 和 `itemLocation(loc)` 渲染（如 `黑色手机` → `Black Phone`、`丽湖校区 启明楼 一楼` → `Lihu Campus · Qiming Bldg (Central Library) · 1F`）。
   - 发送给后端 API 的筛选参数仍保持中文枚举值，后端 100% 无需改造。
2. **第二层（用户自由描述按需 AI 翻译）**：[useItemTranslation.ts](file:///c:/01Works/LiyuanFinder/project/frontend/src/shared/i18n/useItemTranslation.ts)
   - 英文模式下，若物品描述含中文且服务端已配置 `DEEPSEEK_API_KEY`，卡片与详情抽屉自动展示 `Translate / Show original` 按钮。
   - 点击后调用 `POST /api/items/{type}/{id}/translate?target_lang=en`，翻译结果同时写入服务端 SQLite 缓存与前端 Query 缓存，再次点击 0 延迟、0 额外费用。

---

## 5. 本地开发与运行指南

### 5.1 前置环境
- **Python**：3.11+（本项目本地验证环境为 `.venv` Python 3.14），需安装 `requirements.txt` 与 FastAPI 依赖（`fastapi`, `uvicorn[standard]`, `python-multipart`, `pillow`, `httpx`, `pytest`）
- **Node.js**：20+（本地验证为 Node 26 + npm 11）

### 5.2 环境变量说明（`.env`，切勿提交）
| 变量名 | 说明 | 本地推荐值 |
| :--- | :--- | :--- |
| `LIYUAN_DATA_MODE` | 数据隔离模式：`test`（测试库）或 `formal`（正式库） | `test` |
| `APP_ACCESS_PASSWORD` | 网站访问密码；留空则免密直接进入 | `""`（生产按需设置） |
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥（用于智能助手、AI 登记解析与按需翻译） | 留空可降级运行 |
| `SESSION_SECRET` | Cookie 签名密钥（生产环境务必设为随机长字符串） | 生产必填 |

### 5.3 启动方式

#### 方式 A：前后端热更新联调（日常开发推荐）
```powershell
# 终端 1：启动 FastAPI 后端（监听 8000）
cd project
$env:LIYUAN_DATA_MODE="test"
$env:APP_ACCESS_PASSWORD=""
.\.venv\Scripts\uvicorn.exe backend.main:app --reload --host 127.0.0.1 --port 8000

# 终端 2：启动 Vite 前端（监听 5173，/api 自动代理到 8000）
cd project\frontend
npm install
npm run dev
```
访问：`http://127.0.0.1:5173`

#### 方式 B：单入口生产模式（本地预览 / 服务器部署同款）
```powershell
# 1. 构建前端静态包到 frontend/dist
cd project\frontend
npm install
npm run build

# 2. 启动 FastAPI 单入口托管（自动提供 /api 与 SPA 页面）
cd ..
$env:LIYUAN_DATA_MODE="test"
$env:APP_ACCESS_PASSWORD=""
.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000
```
访问：`http://127.0.0.1:8000`

---

## 6. 测试与验证清单

在每次合并 PR 或上线前，建议执行以下 3 组检查：

```powershell
# 1. 后端 FastAPI BFF 契约与安全边界测试（8/8 通过）
cd project
.\.venv\Scripts\python.exe -m pytest backend/tests/test_api_contract.py -v

# 2. 原有 scripts/ 核心业务单元测试（65/65 通过）
.\.venv\Scripts\python.exe -m unittest tests/test_security.py tests/test_agent.py tests/test_match_items.py tests/test_smart_questioning.py -v

# 3. 前端 TypeScript 严格检查与生产打包（0 错误）
cd frontend
npm run build
```

---

## 7. 生产部署指南（腾讯云轻量 2C2G / Ubuntu 22.04）

推荐采用 **模式 B（FastAPI 单入口同域托管 `frontend/dist`）**，仅需单个 `uvicorn --workers 1` 进程，内存占用低且与 SQLite WAL 单写者模型完美契合：

1. 在本地或构建机执行 `npm run build`，将代码拉取至服务器 `/home/ubuntu/liyuan-finder`（若服务器内存仅 2GB，建议本地 build 后同步 `frontend/dist`，或服务器开启 2GB Swap 再 build）。
2. 检查 `/home/ubuntu/liyuan-finder/.env`，确认 `LIYUAN_DATA_MODE=formal`、`SESSION_SECRET` 已配置随机强密钥。
3. 安装并启动 systemd 服务（配置文件位于 [liyuan-web.service](file:///c:/01Works/LiyuanFinder/project/liyuan-web.service)）：
   ```bash
   sudo cp /home/ubuntu/liyuan-finder/liyuan-web.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now liyuan-web.service
   sudo systemctl status liyuan-web.service
   ```
4. **双跑与一键回滚**：
   - 迁移期新版监听 `8000`、旧版 Streamlit 继续运行在 `8501`，互不干扰。
   - 确认稳定后，将 `liyuan-web.service` 中的 `--port 8000` 改为 `8501`（或通过 Nginx 反代切流），停用旧 `liyuan-finder.service` 即可。
   - 若遇异常，直接 `stop liyuan-web.service` 并重新 `start liyuan-finder.service` 即可秒级回滚。

---

## 8. Git 协作提交规范

- **严禁提交**（已写入 `.gitignore`，但提交前仍请 `git status` 二次核对）：
  - `.env`、`.venv/`、`.cache/`、`*.db`、`data/*.json`、`data/private/`、`frontend/node_modules/`、`frontend/dist/`
  - 本地临时测试图片（如 `images/test_item-*.png`）与弃用的草稿素材目录（`icon/`）
- **推荐协作流**：基于 `main` 切出功能分支（如 `feat/react-web-frontend`）推送至 `origin`，在 GitHub 发起 Pull Request 经团队确认后合并。

---

## 9. v3.1 重点体验与工程升级（2026-12-01）

1. **记录辨认与状态分流**：卡片优先展示登记人原文简短首句，系统自动归类存在差异时显式标出「识别类别」并提醒人工核对；开放失物标为「寻找中」、开放拾物标为「待认领」；普通浏览隐藏无意义的 `相关度 1`。
2. **证据优先的智能匹配与并发安全**：URL 作为目标物品与方向的唯一真相源（修复切目标弹回问题），深链超前 50 条或已关闭记录直接走详情接口核验；候选默认展示人眼可核对理由、同楼宇说明与缺失照片说明，展开可看真实权重与 `+分` 贡献。
3. **认领链路连续性**：从匹配页进入认领自动透传 `lostItemId` 并在提交时携带 `lost_item_id`；无参进入引导手动选择不静默代选；提交后展示可保留的结构化申请回执卡。
4. **双端导航与无障碍**：桌面顶栏收敛为「物品大厅 / 登记物品（双入口）/ 智能匹配 / 认领中心 + 课程展示（统计快照·算法实验）」；移动端 390px 底栏「登记」弹出失物/拾物二选一 Action Sheet，助手离线时第 5 格给「认领」；详情抽屉补全焦点陷阱与 `Esc` 焦点归还。
5. **工程与性能收口**：`AgentPage` / `MatchingPage` / `AnalyticsPage` / `ExperimentsPage` 全部路由级懒加载；`EChartBox` 复用图表实例零重建；按需翻译按 `type:id` 严格隔离防串译；`App.tsx` 区分网络错误与口令门禁。

---

## 10. 已知事项与后续可迭代方向

1. **工作人员管理后台前端化**：当前前端已完整覆盖面向师生的全部公开业务流（首页、物品大厅、失物/拾物登记、智能匹配、认领中心、智能助手、统计分析、算法实验）；工作人员审核认领与线下交接目前仍通过旧版/CLI 工具执行，后续可在 `backend/routers/claims.py` 与 `frontend/src/features/admin/` 扩展独立的管理员审核页。
2. **大数据量完整后端分页（P2-2）**：当前 `backend/routers/items.py` 先取最多 100 条结果再排序分页，在课程 Demo 阶段完全够用；当实际记录接近 100 条时，可改造 `search_items` 在同一完整过滤集上执行计数、稳定次排序键（`created_at DESC, id DESC`）与 SQLite 分页。
3. **前端包体积进一步优化**：当前 ECharts、Agent、Matching 已独立拆包懒加载；后续可通过 `manualChunks` 将 `motion` 与 `@phosphor-icons/react` 拆分为独立 vendor chunk 以提升二次访问缓存命中率。
