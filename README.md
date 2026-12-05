# 荔园寻物通（LiyuanFinder）

## 课堂重构版

基于红白主题 React 前端与 FastAPI，同一地址提供演示和 API。Windows 进入项目目录后运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_local.ps1
```

打开 <http://127.0.0.1:8000/>，点击「开始 AirPods 演示」。首次启动安装依赖并构建前端，之后可加 `-SkipBuild` 直接启动。使用 `-Normal` 关闭演示写入。部署和完整实现说明见工作区的 [成果索引](../Deliverables/00_成果索引.md) 与 [项目交接](../Deliverables/PROJECT_HANDOVER.md)。

下文保留原项目的 CLI、Streamlit 及历史算法资料。


面向深圳大学粤海校区、丽湖校区师生的**校园失物招领智能体核心程序**。项目使用确定性自然语言规则、多维加权匹配；业务数据存储在 SQLite，文本语义与图片理解由 DeepSeek API 承担，本地不运行大模型。

> 所有随项目提供的物品、人物别名、验证答案均为模拟数据并明确标注。匹配结果不构成归属认定，实际归还必须由工作人员线下确认。

> **云端部署**：本版本已改造为可脱离 WorkBuddy 独立运行的 Streamlit 应用，支持腾讯云轻量服务器部署。详见 [DEPLOY.md](./DEPLOY.md)。数据已从 JSON 迁移到 SQLite（`data/liyuan.db` 为唯一生产数据源），本地大模型依赖（torch/sentence-transformers/transformers）已移除。

## 1. 功能

- 失物/拾物登记：从中文描述提取类别、颜色、品牌、校区、地点和时间；信息不足时返回追问。
- 图片辅助登记：接受项目 `images/` 内的图片及文字描述；图片经用户确认后关联到记录，可参与 CLIP 相似度匹配；不做云端视觉识别。
- 智能匹配：类别 30%、颜色 15%、地点 20%、时间 15%、品牌与外观描述 20%；双方均有有效图片时附加 CLIP 图片相似度 10%（总权重 1.10 归一化）。缺失维度按有效权重归一化，有效权重低于 60% 时提示信息不足，时间明显倒挂的记录直接排除。描述维度优先使用 Embedding 语义模型（BAAI/bge-small-zh-v1.5），模型不可用时自动回退到字符级相似度并明确标记。支持固定权重与按物品类别自适应权重两种模式（`knowledge/matching_weights.json`）。
- 地点空间距离：建筑名称/简称/别名归一化后在校园加权无向图上用 Dijkstra 求最短路径，按 `exp(-distance/300)` 计算地点相似度并接入匹配的「建筑」维度；跨校区、未知地点、不可达地点分别结构化返回，缺少真实路径时回退原有校区-区域-建筑-楼层层级规则。
- 重复登记检测：登记前按类别/颜色/地点/时间/描述五维扫描同类型记录，≥90 分阻断写入并要求用户确认；合并只做标记并保留全部记录，从不自动删除。
- 防冒领：隐藏特征只经受限验证库读取，开放式提问且禁止答案入题；逐题结果仅工作人员可见；已归还或已有审核通过申请的物品拒绝再次认领；审核与交接必须持线下令牌并写入审计。
- 算法实验与性能评估：独立模拟数据集（100 失物 / 100 拾物 / 70 正确匹配 / 30 无匹配）上对比 A–H 八组匹配策略，输出 Top-1/Top-3/Precision/Recall/F1/MRR/错误推荐率/响应时间，并做五项消融。
- 物品查询：自然语言条件提取、模糊文本查询、类别/校区/日期等组合过滤。
- 认领辅助验证：问题和答案分开保存，公开接口不返回答案，认领记录始终待人工审核。
- 主动匹配：检查新增物品与历史记录，生成去重的内部待核查通知。
- 数据分析：生成类别、地点、每日趋势、归还情况、校区对比 5 张分图、总览 PNG、统计 JSON 与 Markdown 报告。
- 数据安全：显式确认写入、输入校验、UTF-8、项目路径限制、文件锁和原子替换。

## 1.1 可视化网页（荔园寻物通 2.0）

在保留原有 CLI 与 Skills 的基础上，新增基于 **Streamlit** 的可视化网页 `app.py`，以绿色 + 白色主题呈现深圳大学校园特色。网页**复用现有 JSON 数据与 Python 业务脚本**，不重建业务数据库。

### 页面

1. **首页**：项目介绍、最新招领信息、统计数据、模型能力状态。
2. **失物登记**：物品描述（含图片上传）→ 自动提取类别/颜色/地点/时间 → 确认登记。
3. **拾物登记**：图片上传、地点、时间及保管位置。
4. **智能匹配**：候选物品、综合评分及各维度子评分（类别/颜色/地点/时间/品牌/描述/图片）。
5. **物品查询**：校区、类别、时间、地点与关键词组合筛选。
6. **认领中心**：认领申请（开放式验证问题）及待人工审核状态。
7. **数据分析**：失物类别、地点、时间、归还情况图表（复用 `analyze_items.py`）。
8. **算法实验**：展示 `tests/compare_algorithms.py` 实际生成的算法对比结果。

### 启动

网页默认仅在本机（localhost）运行：

```bash
# 使用项目虚拟环境（已含 torch / sentence-transformers / streamlit 等）
source .venv/Scripts/activate        # Windows Git Bash
# 或 .venv\Scripts\activate          # Windows CMD

streamlit run app.py
```

浏览器访问 <http://127.0.0.1:8501>。

> 首次启动会加载 Embedding 与 CLIP 模型（约 20–40 秒），之后命中本地缓存。

### 数据模式

默认 `formal`（真实登记写入 `data/`）。演示或验证时可切到测试模式（写入 `tests/data/`，不污染正式数据）：

```bash
# Windows Git Bash
LIYUAN_DATA_MODE=test streamlit run app.py
# Windows PowerShell
$env:LIYUAN_DATA_MODE="test"; streamlit run app.py
```

### 能力与降级说明

- **文本语义匹配（Embedding）**：`BAAI/bge-small-zh-v1.5`；模型不可用时自动回退字符级相似度，网页会明确显示降级状态。
- **图片匹配（CLIP）**：`openai/clip-vit-base-patch32`；不可用时图片维度不参与评分，不生成虚假相似度。
- **自适应权重与智能追问**：复用 `match_items.py`（`weight_mode: adaptive`）与 `smart_questioning.py`。
- **隐私**：不公开隐藏验证特征答案、不展示 `contact_alias` 等敏感信息；认领结果始终待人工审核。
- **诚实性**：未配置大模型 API 时，网页**不声称**具备大模型对话或图像理解能力；图片仅供相似度匹配，不做物品识别。

### Agent 智能助手

云端 Streamlit 默认提供“智能助手”入口。助手通过 DeepSeek Function Calling 在白名单内
调用查询、匹配、智能追问、登记准备和认领准备工具，并读取真实工具结果决定下一步。
登记与认领不会由模型直接写库：系统先展示结构化操作卡片，只有用户点击确认后，可信
网页层才向现有业务函数补入 `confirm: true`。认领验证答案不进入模型聊天历史，最终结果
始终等待工作人员审核。助手不可用时，原有登记、查询、匹配和认领页面仍可独立使用。

网页拾物登记可选填一项不公开的验证问题与答案；未设置时，认领人仍可提交人工核验
申请，并按页面显示的线下地点完成核验。主动匹配通知同时要求候选达到分数阈值且证据
充分；证据不足的候选只保留在查询结果中，不生成内部通知。

## 2. 环境与安装

- Python 3.10+（本次初始化使用 Python 3.14.3）
- Matplotlib 3.8+（本次使用 3.11.2）
- Streamlit 1.40+（可视化网页，本次使用 1.67.0）

```bash
python -m pip install -r requirements.txt
```

所有脚本均从项目根目录运行；脚本内部使用 `pathlib` 和 `__file__` 定位项目，因此不依赖终端当前目录。

### 2.1 文本语义匹配（可选）

`match_items.py` 的描述维度在 `torch` 与 `sentence-transformers` 可用时，使用预训练模型 `BAAI/bge-small-zh-v1.5` 计算中文描述之间的语义相似度（余弦相似度，经线性归一化后参与加权匹配）。这两项依赖体积较大，属可选安装：

```bash
# 建议在独立虚拟环境中安装（Python 3.14 需 torch>=2.9）
python -m venv .venv
.venv/Scripts/python -m pip install torch sentence-transformers
```

- 模型首次加载会通过 `HF_ENDPOINT=https://hf-mirror.com` 从国内镜像下载到本地缓存，之后离线命中；已缓存时优先离线加载，避免网络卡顿。
- 未安装依赖或模型下载失败时，`scripts/text_embedding.py` 会自动回退到字符级相似度（Jaccard 二元组 + 最长公共子序列比率），并在结果中通过 `semantic_embedding.method` 明确标记为 `fallback_char_similarity`，绝不使用随机向量冒充模型输出。
- 特征向量按文本 SHA-256 哈希缓存到 `reports/.embedding_cache.json`，避免重复编码。

### 2.2 图片相似度（CLIP）

`image_matching.py` 使用 `openai/clip-vit-base-patch32` 的 512 维图像特征与余弦相似度。依赖 `torch`、`transformers`、`Pillow`：

```bash
python -m pip install torch transformers Pillow
python scripts/image_matching.py --input '{"action":"status"}'
```

- 首次使用会下载 CLIP 模型到 Hugging Face 本地缓存，之后可离线加载；加载失败会返回 `model_load_failed`，不会生成假向量。
- 有兼容 CUDA 时自动使用 GPU，否则使用 CPU；可通过 `"device":"cpu"` 强制 CPU。
- 图片特征缓存在 `.cache/image_features/`，按模型、路径、修改时间与大小生成缓存键；图片变化后自动失效。
- 图片只在本地读取与推理，不上传任何第三方服务；缓存不保存图片副本。

## 3. 项目结构

```text
LiyuanFinder/
├── data/                       # 正式数据（初始为空）
│   ├── lost_items.json         # L 开头失物记录
│   ├── found_items.json        # F 开头拾物记录
│   ├── claims.json             # C 开头、待人工审核的认领记录
│   ├── notifications.json      # N 开头、去重的内部匹配通知
│   └── private/
│       ├── verification.json   # 隐藏验证特征，仅 verification_vault.py 可读
│       ├── security_audit.json # 安全事件审计（异常尝试、审核、交接）
│       └── staff_tokens.json   # 员工令牌的加盐哈希（不含明文）
├── knowledge/
│   ├── campus_locations.json   # 两校区地点、别名与空间配置
│   ├── campus_graph.json       # 校园建筑加权无向图（节点真实，距离以估算为主并逐边标注）
│   ├── item_categories.json    # 类别与关键词
│   ├── matching_weights.json   # 按物品类别的自适应匹配权重
│   ├── security_rules.json     # 重复登记阈值、验证问题规范、审核要求
│   └── lost_found_rules.md     # 隐私和人工确认规则
├── scripts/
│   ├── common.py               # 安全存储、CLI、提取与通用工具
│   ├── register_lost.py
│   ├── register_found.py
│   ├── match_items.py
│   ├── smart_questioning.py    # 候选接近时的信息增益追问与二次匹配
│   ├── image_matching.py        # CLIP 图片特征、缓存与余弦相似度
│   ├── campus_location.py      # 地点归一化、Dijkstra 最短路径与 exp(-d/λ) 相似度
│   ├── duplicate_check.py      # 重复登记检测 + 确认后的合并/更新（从不自动合并）
│   ├── verification_vault.py   # 受限验证库：唯一可读隐藏特征，只对外给聚合结果
│   ├── security_policy.py      # 策略加载、问题规范校验、安全审计写入
│   ├── claim_review.py         # 员工令牌校验、人工审核与实际交接登记
│   ├── text_embedding.py        # 中文文本 Embedding 语义相似度（BAAI/bge-small-zh-v1.5）
│   ├── generate_embedding_report.py  # 生成文本语义相似度测试报告
│   ├── generate_adaptive_report.py   # 生成自适应权重测试报告
│   ├── search_items.py
│   ├── verify_claim.py
│   ├── auto_match.py
│   └── analyze_items.py
├── images/                     # 人工放入的非敏感图片
├── reports/                    # PNG、统计 JSON、初始化报告
├── tests/
│   ├── data/                   # 独立模拟业务数据，绝不写入 data/
│   ├── data/campus_graph_mock.json  # 明确标注的模拟空间图，仅用于算法数值测试
│   ├── fixtures/mock_records.json
│   ├── fixtures/images/        # 本地合成测试图片
│   ├── test_liyuanfinder.py
│   ├── test_match_items.py
│   ├── test_adaptive_weights.py
│   ├── test_image_matching.py
│   ├── test_smart_questioning.py
│   ├── test_security.py        # 重复登记与防冒领 20 项
│   ├── evaluate_matching.py    # 匹配算法实验：数据集、八组对比、消融、图表与报告
│   ├── test_evaluate_matching.py  # 实验脚手架自检（数据集不变量、指标函数）
│   └── build_security_report.py
├── app.py                      # 荔园寻物通 2.0 可视化网页（Streamlit）
├── requirements.txt
└── README.md
```

运行后出现的 `*.lock` 是并发保护文件，`__pycache__/` 是 Python 缓存，均不属于业务记录。

## 4. 统一调用方式

每个脚本接受以下任一种输入，并输出 UTF-8 结构化 JSON：

```bash
python scripts/search_items.py --input '{"data_mode":"test","query":"黑色手机"}'
python scripts/search_items.py --input-file tests/fixtures/search_input.json
```

也可以通过标准输入传入 JSON。业务写操作必须带 `"confirm": true`；`data_mode` 只能是 `formal` 或 `test`。以下示例全部使用 `test`，不会修改正式数据。

### 4.1 失物登记与多轮追问

信息不足时不会写入：

```bash
python scripts/register_lost.py --input '{"data_mode":"test","confirm":true,"text":"在图书馆丢了手机"}'
```

返回 `status: needs_more_info`、缺失字段和追问。补充完整后登记：

```bash
python scripts/register_lost.py --input '{"data_mode":"test","confirm":true,"text":"2026年11月25日14:30在粤海校区图书馆丢失一部黑色iPhone手机，带透明保护壳。","contact_alias":"模拟失主","verification_features":[{"question":"保护壳内侧有什么模拟标记？","answer":"LY"}]}'
```

也支持显式字段 `category`、`subcategory`、`color`、`brand`、`campus`、`location`、`event_time`、`description`。类别与子类会按 `knowledge/item_categories.json` 归一为标准类目名（旧版类目名如「数码产品」会自动纠正）。隐藏特征不要写进公开描述。

### 4.2 拾物登记（文字或图片）

```bash
python scripts/register_found.py --input '{"data_mode":"test","confirm":true,"text":"2026年11月25日15:10在粤海校区图书馆拾到一部黑色iPhone手机，带透明保护壳。","verification_features":[{"question":"保护壳内侧有什么模拟标记？","answer":"LY"}]}'
```

图片须先人工放入 `images/`，再增加 `"image_path":"images/mock_item.png"` 和 `"image_description":"物品文字描述"`。仅支持 JPG、JPEG、PNG、WebP，最大 10 MiB；禁止证件等敏感图片。图片不能替代文字描述。

### 4.3 智能匹配

```bash
python scripts/match_items.py --input '{"data_mode":"test","item_type":"lost","item_id":"L000001","min_score":45,"top_n":5}'
```

返回 0–100 分、各维度相似度与权重贡献。分数只用于人工排查；时间维度会惩罚明显早于丢失时间的拾物记录。仅含日期的事件时间（如 `2026-11-25`）按当天整天处理：只有落在前一日或更早的拾取记录才判为时间冲突，不会因未提供钟点而被误排除。`item_id` 传入 `L1`、`F001` 这类短编号会自动补足为六位。

描述维度默认优先使用 Embedding 语义相似度；结果中的 `semantic_embedding.method` 会标记实际采用的方法（`embedding` 或 `fallback_char_similarity`）。`algorithm` 支持 `weighted`（默认）、`baseline`（关键词字面命中率基准，用于对比实验）、`both`。单独的文本语义相似度测试：

```bash
python scripts/text_embedding.py --input '{"pairs":[["苹果无线耳机","AirPods蓝牙耳机"],["校园卡","学生一卡通"]]}'
python scripts/generate_embedding_report.py   # 生成 reports/text_embedding_test.md
```

`weight_mode` 支持 `fixed`（默认，固定权重，用于对比实验）与 `adaptive`（按目标物品类别从 `knowledge/matching_weights.json` 选择差异化权重）。自适应模式下结果含 `weight_config`（选用的配置与原因）、`conflicts`（类别/型号/时间冲突）与 `image_similarity_available`（CLIP 后端可用时为 `true`）。图片维度仅在双方都有有效图片时参与，缺图时返回 `similarity: null`，不按 0 计算，也不降低其他维度的有效权重：

```bash
python scripts/match_items.py --input '{"data_mode":"test","item_type":"lost","item_id":"L000001","min_score":0,"top_n":3,"weight_mode":"adaptive"}'
python scripts/generate_adaptive_report.py   # 生成 reports/adaptive_weights_test.md
```

### 4.4 自然语言、模糊和组合查询

```bash
python scripts/search_items.py --input '{"data_mode":"test","query":"找粤海校区图书馆的黑色手机","item_type":"found"}'
python scripts/search_items.py --input '{"data_mode":"test","query":"透明保护壳","infer_filters":false,"fuzzy":true}'
python scripts/search_items.py --input '{"data_mode":"test","item_type":"found","category":"数码产品","campus":"粤海校区","date_from":"2026-11-25T00:00:00+08:00","date_to":"2026-11-25T23:59:59+08:00"}'
```

也支持编号与名称条件：`item_id` 接受 `F000001` 或短写 `F001`，`item_name` 匹配子类、类别和公开描述。只按结构化条件查询时可传 `"structured_only":true`；`status` 支持 `open`、`returned`、`revoked` 或 `all`。仅含日期的事件时间按当天整天处理，与查询时间范围有交集即命中（例如“下午”范围的查询会包含当天未提供钟点的记录）。

公开结果不含 `contact_alias`、验证问题答案或私有文件内容。

### 4.5 认领辅助验证

先获取问题（不写数据）：

```bash
python scripts/verify_claim.py --input '{"data_mode":"test","found_item_id":"F000001","lost_item_id":"L000001"}'
```

再提交答案并确认创建待审核记录：

```bash
python scripts/verify_claim.py --input '{"data_mode":"test","found_item_id":"F000001","lost_item_id":"L000001","answers":["LY"],"claimant_alias":"模拟认领人","confirm":true}'
```

无论得分高低，结果都为 `pending_human_review` 和 `ownership_determination: not_determined`。答案原文不会写入 `claims.json`。已归还或已撤销的物品会返回 `item_not_claimable`；同一物品 24 小时内最多提交 5 次验证，超限返回 `verification_attempt_limit_reached`。系统不会自动更新归还状态，实际交接需由拾取者或校园管理人员确认。

### 4.6 主动匹配

```bash
python scripts/auto_match.py --input '{"data_mode":"test","item_type":"lost","item_id":"L000001","min_score":45,"confirm":true}'
```

同一失物—拾物组合只生成一次通知。通知仅为本地内部记录，不发送站外消息。

### 4.7 数据分析

```bash
python scripts/analyze_items.py --input '{"data_mode":"test","output_name":"mock_analysis_report.png"}'
```

在 `reports/` 生成：

- 5 张分图：`_categories.png`、`_locations.png`、`_daily.png`、`_returns.png`、`_campuses.png`
- 1 张五合一总览图：同名 `.png`
- 统计 JSON：同名 `.json`
- Markdown 报告：同名 `.md`

统计内容包括失物类别、校区、高发地点、时段、每日数量、拾物归还率、失物找回率、平均找回时间以及候选匹配通知。归还率口径为“已归还拾物数 ÷ 拾物记录总数”；平均找回时间优先使用 `returned_at`，其次使用晚于 `created_at` 的 `updated_at`，缺失时不估算。

测试模式会在报告顶部标注“模拟数据声明”，不得引用为深圳大学真实统计。样本不足或缺少归还时间时，报告会说明局限，不编造结果。

### 4.8 图片相似度匹配

使用 `openai/clip-vit-base-patch32` 图像编码器提取 512 维特征，按余弦相似度比较目标图片与多个候选图片，支持 CPU 运行与兼容 CUDA 环境自动加速：

```bash
python scripts/image_matching.py --input '{"action":"status"}'
python scripts/image_matching.py --input '{"action":"compare","image_path":"images/target.png","candidates":[{"candidate_id":"F000001","image_path":"images/f000001.png"}]}'
```

- 特征缓存：内存 + `.cache/image_features/`，缓存键包含模型、图片路径、修改时间与大小；图片变化后自动失效。
- 状态区分：`ok`、`unavailable`（缺图）、`invalid`（损坏）、`model_unavailable`；缺图与损坏均返回 `similarity: null`，不按 0 计算。
- 登记关联：`register-lost`/`register-found` 将用户确认的图片写入 `image_path`，并返回 `image_linked`；损坏图片在登记阶段即被拒绝。
- 匹配接入：`match_items.py` 的 `breakdown.image` 给出图片相似度、权重与设备；缺图不进入有效权重分母。
- 隐私：图片只在本机读取与推理，不上传第三方服务；缓存不保存图片副本。

测试报告：`reports/image_matching_test.md`，测试脚本：`python -m tests.build_image_matching_report`。

### 4.9 智能追问与二次匹配

当匹配前两名分差小于 5 分、有效权重低于 60%，或存在多个 85 分以上候选时，按公开特征差异与信息熵选择问题，最多追问三轮：

```bash
python scripts/smart_questioning.py --input '{"action":"start","data_mode":"test","item_type":"lost","item_id":"L900001"}'
python scripts/smart_questioning.py --input '{"action":"answer","data_mode":"test","session_id":"<session_id>","answer":"黑色"}'
python scripts/smart_questioning.py --input '{"action":"apply","data_mode":"test","session_id":"<session_id>","confirm":true}'
```

- 问题选择：对候选公开字段分组，按 `gain = log2(n) - Σ(n_i/n)·log2(n_i)` 计算信息增益；同增益优先权重更高的维度。
- 每轮只问一个问题；已提供的字段、已问过的维度或特征不会重复询问；回答“不确定”立即结束。
- 回答只更新 `.cache/smart_questioning/` 会话内的临时描述并重新调用 `match_items.py`，不写业务数据。
- `apply` 必须显式 `confirm: true`；默认只补充空字段，描述以“；补充确认：特征”追加，已有值保留。
- 报告输出调整前后的分数、排名与分差变化；追问不改变归属结论，仍须人工确认。

测试报告：`reports/smart_questioning_test.md`，测试脚本：`python -m tests.build_smart_questioning_report`。

### 4.10 校园空间距离与地点相似度

把「在哪里丢的/捡的」从字符串比对升级为空间距离比较：地点先归一为图节点，再用 Dijkstra 求最短路径，按 `exp(-distance / lambda)` 得到 0–1 的地点相似度（默认 `lambda = 300` 米）。

```bash
python scripts/campus_location.py --input '{"action":"graph_info"}'
python scripts/campus_location.py --input '{"action":"resolve","name":"北馆","campus":"粤海校区"}'
python scripts/campus_location.py --input '{"action":"path","from":"四方楼","to":"启明楼","campus":"丽湖校区"}'
python scripts/campus_location.py --input '{"action":"similarity","place_a":"汇文楼","place_b":"汇典楼","campus":"粤海校区"}'
```

- 归一化：去「深圳大学/深大/粤海校区/丽湖校区」等前缀 → 校区内别名精确匹配 → 去「楼/馆/餐厅」通名后缀 → 包含式最长匹配（长短比 ≥ 0.6）。同一简称跨校区指不同建筑（「图书馆」在粤海指汇典楼、在丽湖指启明楼），未给校区时返回 `ambiguous` 而不猜测；「食堂/餐厅」等通用指称不解析到具体餐厅。
- 匹配接入：地点维度权重仍为校区 40%/区域 20%/建筑 30%/楼层 10%，仅替换「建筑」维度取值——同一节点 1.0，不同节点 `exp(-d/300)`；`breakdown.location` 新增 `spatial_similarity`、`spatial_distance_m`、`spatial_status`、`spatial_estimated`、`building_similarity_source`。无可达路径、未知地点、多义或空间图缺失时回退层级规则，不按 0 计算；跨校区仍直接记 0。
- 诚实性开关：传 `require_verified_distance: true` 时只采信经核实的距离，含估算边的区间返回 `unverified_distance` 并回退层级规则。
- **数据口径**：图含 78 个真实建筑节点、110 条无向边，其中**仅 1 条边（四方楼—启明楼，520m）的距离经地图路径规划核实**，其余为按公开资料相对方位与校园尺度推算的估算值（误差约 ±40%）。估算距离只用于相对远近比较，不得表述为实测或学校官方数据；`tests/data/campus_graph_mock.json` 是明确标注的模拟图，仅用于算法数值测试。

测试报告：`reports/campus_location_test.md`，测试脚本：`python tests/build_campus_location_report.py`。

### 4.11 重复登记检测与防冒领

登记前先查重，认领后必须人工审核——两条链路都用脚本兜底，不依赖提示词自觉。

```bash
# 查重（只读）：同类型记录五维打分
python scripts/duplicate_check.py --input '{"action":"check","data_mode":"formal","item_type":"found","category":"电子产品","subcategory":"手机","color":"黑色","campus":"粤海校区","place":"图书馆","event_time":"2026-11-25T15:10:00+08:00","description":"黑色iPhone手机"}'

# 用户确认后合并/更新/保留分开（必须 confirm: true）
python scripts/duplicate_check.py --input '{"action":"resolve","data_mode":"formal","item_type":"found","decision":"merge","source_id":"F000002","target_id":"F000001","confirm":true,"reason":"用户确认是同一件物品"}'

# 受限验证库：只返回问题，不返回答案
python scripts/verification_vault.py --input '{"action":"questions","data_mode":"formal","found_item_id":"F000001"}'

# 工作人员审核与交接（需线下发放的 staff_token）
python scripts/claim_review.py --input '{"action":"list","data_mode":"formal","staff_token":"<线下令牌>"}'
python scripts/claim_review.py --input '{"action":"review","data_mode":"formal","claim_id":"C000001","decision":"approve","reason":"当面核对无误","staff_token":"<线下令牌>","confirm":true}'
python scripts/claim_review.py --input '{"action":"handover","data_mode":"formal","claim_id":"C000001","handover_at":"2026-11-28T09:00:00+08:00","staff_token":"<线下令牌>","confirm":true}'
```

- 五维权重与阈值在 `knowledge/security_rules.json`：类别 0.35、颜色 0.15、地点 0.25、时间 0.15、描述 0.10；≥90 高度相似（阻断登记，需 `duplicate_acknowledged: true`），≥75 部分相似（提示核对）。缺项维度不进分母。
- 合并语义：源记录 `status` 改为 `merged` 并写 `merged_into`，目标记录追加 `merged_from`，两条记录都保留；`update` 只允许 `category/subcategory/color/brand/event_time/description/location`，不允许改 `status`。
- 验证问题规范在写入时校验：不得含答案、不得是非题、答案不得是「是/否」、答案不得出现在公开描述中；不合规直接拒绝登记。
- 认领记录的 `checks` 只存题号与相似度，不存答案；对外响应不含 `checks`，`detail_visibility=staff_only`。
- 物品状态流转：`open` →（人工审核通过，状态不变）→（登记交接）`returned`；`returned`、`revoked`、`merged` 以及已有 `approved`/`handed_over` 申请的物品一律拒绝新的认领。
- 权限：`claim_review.py` 拒绝参数中的 `role`/`is_admin`/`admin`/`permissions` 自我声明，只认线下发放的令牌（文件只存加盐 SHA-256）；审计写入 `data/private/security_audit.json`。

测试报告：`reports/security_test.md`，测试脚本：`python tests/build_security_report.py`。

### 4.12 智能匹配算法实验与性能评估

在同一份独立数据集上跑八组算法，量化每个模块到底有没有用。

```bash
python tests/evaluate_matching.py                 # 完整实验（约 2 分钟，CPU）
python tests/evaluate_matching.py --limit 16      # 缩小规模的快速自检
python tests/evaluate_matching.py --render-only   # 复用已有结果重绘报告
```

- **数据集独立**：`reports/experiments/dataset/`，固定种子；100 条模拟失物（70 有正解 + 30 无对应拾物）、100 条拾物（70 正确 + 30 条同款干扰），含时间偏差、地点偏差、同义词、缺字段噪声；图片子集用 `images/experiment/` 下 16 张合成商品照片（8 物品 × 2 角度，含 2 件同款不同个体）。
- **验证集分离**：`V` 前缀编号，30 对 + 15 条无对应拾物，只用于选阈值与权重方案；测试集不参与调参。
- **指标**：Top-1/Top-3、Precision/Recall/F1（阈值来自验证集 F1 平台的**中位阈值**）、MRR、无匹配物品错误推荐率、平均响应时间、平均追问次数。
- **本轮结果（实测，见 `reports/experiments/report.md`）**：Top-1 最高 F 组 90.0%，D 组 88.6%，A 组 84.3% 但错误推荐率 26.7%；E 组因缺 `sentence_transformers` **未启用**（复用 D，标记 `not_available`）。消融中地点维度贡献最大（-4.3 个百分点），时间维度反而 +1.4，自适应权重不如固定权重（+5.7）。
- **统计噪声**：70 条有正解查询下 1 条查询 ≈ 1.4 个百分点，1–2 个百分点的差距不构成算法优劣。

测试报告：`reports/experiments/report.md`，原始数据 `reports/experiments/raw/`，图表 `reports/experiments/figures/`。

## 5. 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖：多轮追问、唯一编号、写入确认、匹配与时间顺序、匹配等级与有效权重不足提示、时间冲突排除、编号/名称/状态及自然语言查询、三类查询、隐私防泄露、人工审核状态、认领状态与次数限制、通知去重、分析图表与 Markdown 报告、CLIP 图片相似度与缓存、图片登记关联、地点归一化与别名、模拟图 Dijkstra 数值、exp(-d/λ) 衰减与 lambda 单调性、跨校区/未知地点/不可达/多义地点、空间相似度接入与层级回退、智能追问触发与信息增益、追问最多三轮与确认写回、实验数据集不变量（70 对标签 / 30 条无匹配 / 验证集独立 / 回答不含候选编号）、指标函数与阈值选择、分组评分与生产评分的复算一致性、重复登记五维查重与只读校验、合并/更新的确认与字段白名单、验证问题规范、尝试上限与异常审计、员工令牌与自我声明管理员拦截、审核不改变状态、交接时间记录、损坏 JSON 防覆盖、路径穿越和敏感信息拦截、6 线程并发登记、JSON CLI、图片登记及正式数据隔离。

测试每次会重置 `tests/data/`，不会清空或修改 `data/`。`tests/fixtures/mock_records.json` 是明确标注的模拟样本；`images/mock_item.png` 是 1×1 像素格式测试图，不是真实物品照片。

技能集成测试（CLI 级，按各技能文档规定的 `python scripts/xxx.py --input '{...}'` 方式逐个调用）：

```bash
python tests/integration_cli_check.py <label>
```

脚本会先把 `tests/data/` 重置为确定基线，所有写操作只用 `data_mode: test`，并在结束时校验正式目录 `data/` 的哈希未变化；结果写入 `reports/integration_test_results_<label>.json`，有失败项时退出码为 1。

## 6. 已知边界

- 自然语言提取基于本地关键词与日期规则，不等同于通用大模型；复杂表达可改用结构化字段。
- 描述维度的 Embedding 语义相似度依赖 `torch`/`sentence-transformers` 与模型本地缓存；未安装或模型不可用时回退到字符级相似度（会在结果中明确标记），语义泛化能力相应减弱。极短文本（如单个物品名）的语义区分度弱于完整描述句。
- 自适应权重为手工设定的启发式配置，非机器学习优化结果；图片权重在每个类别中固定为 10%，从描述权重中划出。
- 图片相似度使用本地 CLIP 模型，仅用于候选排序，不进行物品识别，也不能替代人工核验；合成测试图的相似度数值不代表真实照片准确率。
- 校园空间图只保证「建筑是否存在、是否相邻」有公开资料依据；除四方楼—启明楼外，边距离均为估算（±40%），相似度仅可作相对比较，不能换算步行时间或对外展示为精确距离。
- 空间图未覆盖通用指称（食堂/餐厅）与部分待核建筑（致腾楼、紫罗兰、青冈栎等），这些地点一律回退层级规则；桥位与粤海跨白石路南区的连边误差最大。
- 文件锁适用于同一文件系统上的本地进程，不适用于跨机器网络文件系统。
- 安全机制是本地原型：员工令牌由 `claim_review.py provision` 线下发放、文件只存加盐哈希，但拥有 shell 权限的智能体理论上仍可自行发放令牌；`is_admin` 自我声明会被直接拒绝，真实权限应接入校园统一身份认证。
- 重复登记判定基于文字与结构化字段，换写法可能低于阈值、字段缺失也可能虚高，只作提示，从不自动合并或删除；`merged` 记录仍保留在库中，会出现在统计的 `status` 分布里。
- 隐藏验证特征以明文存于本地 JSON，仅靠文件权限隔离，未做加密与访问审计。
- 算法实验的数据集是规则生成的模拟数据，物品目录与噪声比例由人为设定，不能代表深圳大学真实失物分布；70 条有正解查询下 1 条查询约等于 1.4 个百分点，小幅差距不可当作算法优劣证据。
- Embedding 语义通道在本机不可用（缺 `sentence_transformers`），实验 E 组因此标记为未启用；图片子集仅 6 条查询，CLIP 对“同款不同个体”（0.79–0.81）与“同物不同角度”（0.84–0.97）的相似度存在重叠，单靠图片无法判定个体。
- 未实现站外通知、完整审核工作台与电子签交接凭证；不得直接用于生产。
