# 荔园寻物通 2.0 升级前检查报告

- **检查时间**：2026-11-27 11:18 ~ 11:30（GMT+8）
- **检查对象**：`D:\LiyuanFinder`（既有项目，未重新创建）
- **检查方式**：只读检查 + 测试实跑 + 增量创建（备份、基线、报告），**未修改任何业务脚本、未删除任何业务记录**
- **数据完整性**：检查前后对 `data/` 下 5 个数据文件做 SHA256 比对，**全部未变化**（见 §6.3）

---

## 1. 结论摘要

| 维度 | 现状 | 判断 |
|---|---|---|
| 项目结构 | 9 个业务脚本、3 类 JSON 数据、3 份知识库、8 个测试脚本 | 完整可用，无需重建 |
| 六个技能 | 目录与 `SKILL.md` 齐全，6 个分发 zip 与已安装文档**逐字节一致** | 文档层完好 |
| 运行环境 | Python 3.14.3 + matplotlib 3.11.2，`pip check` 无冲突 | 可用 |
| 单元测试 | **65 个，64 通过 / 1 失败** | 唯一失败源于「正式库应为空」的旧假设 |
| 集成测试 | **62 个用例，58 通过 / 4 失败** | 4 个失败同源，均为数据状态假设 |
| 备份 | `backups\20261127_112208_pre_upgrade\`，47 文件 / 901,664 字节，哈希全部校验通过 | 已完成 |
| 基线算法 | `baseline\matcher_v1\` 冻结快照 + 15 条黄金用例，回归校验通过 | 已完成 |
| 核心缺口 | 归还/审核状态流转、认领状态查询接口、语义匹配能力、测试与真实数据解耦、版本管理 | 2.0 主要工作面 |

**最重要的一条**：4 个测试失败的根因不是代码坏了，而是**正式库 `data/` 里已经有 5 条真实业务记录（2 失物 / 3 拾物）**，而测试仍假设「正式库为空」。2.0 必须**改造测试使其适配非空正式库**，绝不能用清空 `data/` 的方式让测试变绿。

---

## 2. 项目现状

### 2.1 目录与代码规模

```text
D:\LiyuanFinder\
├── scripts\            9 个既有业务/工具脚本（2,941 行）+ 本次新增 backup_project.py（235 行）
├── tests\              8 个测试与实验脚本（2,896 行）
├── data\               正式业务数据（非空，见 §2.3）
├── knowledge\          类别、校区地点知识库与规则文档
├── reports\            历史报告与图表（派生，未纳入备份）
├── images\             图片资源（mock_item.png 为 1×1 测试图）
├── backups\            ★本次新增：升级前备份
├── baseline\           ★本次新增：v1 匹配算法基线
├── *.zip               1 个专家包 + 6 个技能分发包
└── README.md / requirements.txt
```

| 脚本 | 行数 | 职责 |
|---|---:|---|
| `common.py` | 755 | 安全存储（文件锁/原子替换）、路径限制、自然语言提取、知识库加载、CLI 框架 |
| `analyze_items.py` | 719 | 六类统计 + 6 张图 + JSON/Markdown 报告 |
| `match_items.py` | 682 | 五维加权匹配 + 关键词基准算法 |
| `match_report.py` | 318 | 匹配算法说明与测试结果报告 |
| `search_items.py` | 156 | 自然语言/模糊/组合查询 |
| `verify_claim.py` | 145 | 认领辅助验证（待人工审核） |
| `auto_match.py` | 75 | 主动匹配 + 去重通知 |
| `register_lost.py` / `register_found.py` | 44 / 47 | 失物/拾物登记（薄封装） |
| `backup_project.py` | 235 | ★本次新增：项目快照备份工具 |

### 2.2 知识库

| 文件 | 规模 |
|---|---|
| `knowledge/item_categories.json` | 8 个标准类目 / 41 个子类 / 226 个关键词 |
| `knowledge/campus_locations.json` | 2 个校区 / 15 个区域 / 63 栋建筑（含别名字典） |
| `knowledge/lost_found_rules.md` | 隐私与人工确认规则（9,455 字节） |

### 2.3 正式业务数据（**必须保留**）

| 文件 | 记录数 | 说明 |
|---|---:|---|
| `data/lost_items.json` | 2（L000001、L000002） | 均为 open |
| `data/found_items.json` | 3（F000001~F000003） | 均为 open |
| `data/claims.json` | 1（C000001） | pending_human_review |
| `data/notifications.json` | 2（N000001、N000002） | pending_human_review |
| `data/private/verification.json` | 1（F000003） | **私密**：隐藏验证特征 |

### 2.4 既有报告资产

- `reports/experiment_report.md`：四算法对比（A 关键词 / B 类别+颜色 / C +时间地点 / D 完整加权），D 的 Top-1 100%、Top-3 100%、误推荐率 45%、0.156 ms。
- `reports/match_algorithm_report.md`、`reports/knowledge_base_report.md`、`reports/initialization_report.md`、多份 `integration_test*.md`。
- `reports/daily_auto_match_2026-11-27.md`：说明已存在「每日自动主动匹配」的自动化任务产物。

---

## 3. 六个自定义技能检查

| 技能 | `SKILL.md` | 分发 zip | zip 与已安装文档一致 | 依赖脚本 | 状态 |
|---|---:|---|---|---|---|
| `register-lost` | 11,265 B | `register-lost.zip` | ✅ | `register_lost.py`、`auto_match.py` | 正常 |
| `register-found` | 15,458 B | `register-found.zip` | ✅ | `register_found.py`、`auto_match.py` | 正常 |
| `match-items` | 12,751 B | `match-items.zip` | ✅ | `match_items.py` | 正常 |
| `search-items` | 12,582 B | `search-items.zip` | ✅ | `search_items.py` | 正常 |
| `verify-claim` | 10,186 B | `verify-claim.zip` | ✅ | `verify_claim.py` | 正常 |
| `analyze-items` | 8,707 B | `analyze-items.zip` | ✅ | `analyze_items.py` | 正常 |

- 安装位置：`C:\Users\luoyang\.workbuddy\skills\<name>\SKILL.md`（**只有文档，无脚本副本**，全部通过绝对路径调用项目脚本）。
- 另有 `liyuanfinder.zip`（专家包 v1.0.0，Agent 型，`agents/liyuanfinder.md` 预加载上述 6 个技能）。
- **文档→脚本一致性**：集成测试 D1~D4 校验「技能文档类目示例、匹配规则、编号说明与脚本行为一致」，4 项全部通过。

**发现的文档/实现偏差**：`verify-claim` 的 description 声明支持「查询认领审核状态」，但脚本**没有对应只读接口**，只能由模型直接读 `claims.json`（违反技能文档「只读对应字段」的受控调用原则）。2.0 应补 `verify_claim.py --action status` 或独立 `claim_status.py`。

---

## 4. 运行环境与依赖

| 项 | 值 |
|---|---|
| Python | 3.14.3（`C:\Users\luoyang\.workbuddy\binaries\python\versions\3.14.3\python.exe`） |
| pip | 26.0 |
| 编码 | `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8` |
| `requirements.txt` | 仅 `matplotlib>=3.8,<4.0` |
| 实际已安装 | matplotlib 3.11.2、numpy 2.4.4、pandas 3.0.2、pillow 13.0.0 |
| 依赖健康度 | `pip check` → **No broken requirements found** |
| 版本管理 | **非 Git 仓库**（无 `.git`）→ 备份是唯一回滚手段 |
| 外部服务 | 无（无网络调用、无模型 API、无数据库） |

> numpy / pandas / pillow 已安装但当前代码未使用；若 2.0 引入向量检索（如 sentence-transformers、jieba），需新增依赖并固定版本。

---

## 5. 升级前测试基线（实跑记录）

### 5.1 单元测试

```bash
python -m unittest discover -s tests -v
# Ran 65 tests in 9.401s
# FAILED (failures=1)
```

| 结果 | 数量 | 用例 |
|---|---:|---|
| 通过 | 64 | 登记/追问、编号、匹配维度与等级、时间冲突、查询、隐私、认领限制、通知去重、分析图表、并发、路径穿越… |
| 失败 | 1 | `test_liyuanfinder.test_14_mock_image_registration_and_formal_data_isolation` |

**失败原因**：断言 `load_json(data_path("lost_items.json","formal"), []) == []`，而正式库已有 L000001、L000002 两条真实记录。**属测试假设过期，非功能回归**。

### 5.2 集成测试（技能 CLI 级）

```bash
python tests/integration_cli_check.py pre_upgrade
# 结果文件：reports/integration_test_results_pre_upgrade.json
# total 62 / passed 58 / failed 4
```

| 用例 | 技能 | 断言 | 实际 | 根因 |
|---|---|---|---|---|
| M6 | match-items | formal 模式查不到 test 记录 | `L000001` 无 error | 同编号在正式库真实存在 |
| S4 | search-items | formal 库为空 → 0 条 | 返回 5 条 | 正式库非空 |
| V11 | verify-claim | formal 查不到 `F000003` | `F000003` 存在 | 同编号在正式库真实存在 |
| A2 | analyze-items | formal 统计全 0、含「暂无数据」 | lost 2 / found 3 | 正式库非空 |

**四个失败同源**：都是「正式库为空」这一历史假设。集成测试 X1（正式数据未被测试写入）**通过**，说明测试并未污染正式库，只是断言与现实不符。

### 5.3 基线登记（供 2.0 回归对照）

| 指标 | 升级前基线 |
|---|---|
| 单元测试 | 65 个 / 通过 64 / 失败 1 |
| 集成测试 | 62 个 / 通过 58 / 失败 4（M6、S4、V11、A2） |
| 合法业务记录 | 失物 2、拾物 3、认领 1、通知 2、私密验证 1 |
| 匹配精度（模拟数据 50 对） | Top-1 100%、Top-3 100%、误推荐 45% |

**2.0 验收底线**：上述失败必须通过「改造测试」清零，且失败数不得高于 4 个以外的任何新增回归。

---

## 6. 备份结果

### 6.1 备份产物

```text
backups\20261127_112208_pre_upgrade\
├── MANIFEST.json        47 条记录的路径/大小/SHA256（不含任何业务内容）
├── README.md            范围、排除项、恢复步骤、隐私提示
├── source\              42 个源文件：scripts / tests / knowledge / images / requirements / README / 7 个 zip
└── restricted\data\     5 个正式数据文件（含私密验证特征，权限收紧）
```

- **文件数**：47（源码/配置/测试 42 + 业务数据 5）
- **总大小**：901,664 字节
- **哈希校验**：`verified: true`，47 个文件 SHA256 与源文件**逐一相同**

### 6.2 备份约束的落实

| 约束 | 落实方式 |
|---|---|
| 不得递归包含 `backups/` | `backups`、`.workbuddy`、`__pycache__`、`.git`、`reports`、`baseline` 全部列入目录级排除，实测备份内无嵌套备份 |
| 不得公开私密数据 | `data/` 整体移入 `restricted/`（权限 0700/0600）；`MANIFEST.json` 只存哈希与大小，实测不含联系人别名、验证答案等字样 |
| 缓存/锁文件不入库 | 排除 `*.lock`、`*.pyc`、`*.tmp` |
| 不修改原文件 | 仅 `copy2` 读取，检查前后 `data/` 哈希一致 |

### 6.3 数据未被改动的证据

检查结束后重新计算 `data/` 五个文件哈希，与备份时记录的源哈希比较：`lost_items.json`、`found_items.json`、`claims.json`、`notifications.json`、`private/verification.json` **全部 `unchanged=True`**。

### 6.4 恢复方式

```bash
cd backups/20261127_112208_pre_upgrade
cp -r source/. ../..          # 恢复代码、知识库、测试、配置
cp -r restricted/data/. ../../data/   # 恢复正式业务数据（仅限本机）
```

> `reports/` 与 `baseline/` 未纳入备份：前者可由脚本与实验脚本重新生成，后者是本次新建的基线（其快照源文件本身已在 `source/scripts/` 中）。

---

## 7. 基线算法固化（对比实验基准）

### 7.1 产物

| 路径 | 内容 |
|---|---|
| `baseline/matcher_v1/match_items.py` | v1 匹配算法**逐字节冻结**（与 `scripts/match_items.py` 哈希一致） |
| `baseline/matcher_v1/common.py` | v1 依赖的公共工具冻结副本（与源文件哈希一致） |
| `baseline/golden_cases.json` | 15 条黄金用例 + v1 期望分数/等级/有效权重/各维相似度 |
| `baseline/baseline_manifest.json` | 权重、子权重、阈值、衰减参数、类目打分口径、文件哈希 |
| `baseline/run_baseline.py` | 加载快照、批量打分、`--verify` 回归校验 |
| `baseline/build_baseline.py` | 重建快照与黄金用例（仅在需要重置基线时使用） |
| `baseline/README.md` | 用法、冻结口径、v1 已知缺陷 |

### 7.2 一致性验证

```bash
python baseline/run_baseline.py --verify
# success: true / status: verified / 15 cases / hash_issues: []
```

用**真实业务记录**（2 失物 × 3 拾物 = 6 对）交叉比对线上函数与冻结快照：

| 组合 | 线上 | 基线 | 一致 |
|---|---:|---:|---|
| L000001×F000001 | 91.96 | 91.96 | ✅ |
| L000001×F000002 | 69.00 | 69.00 | ✅ |
| L000001×F000003 | 41.04 | 41.04 | ✅ |
| L000002×F000001 | 45.53 | 45.53 | ✅ |
| L000002×F000002 | 48.31 | 48.31 | ✅ |
| L000002×F000003 | 91.12 | 91.12 | ✅ |

### 7.3 v1 算法口径（冻结参数）

- 权重：类别 0.30 / 颜色 0.15 / 地点 0.20 / 时间 0.15 / 品牌 0.10 / 描述 0.10
- 地点子权重：校区 0.40 / 区域 0.20 / 建筑 0.30 / 楼层 0.10，跨校区记 0
- 时间：`exp(-Δt/72)`；拾取早于丢失 > 2 小时判冲突并排除；仅日期按整天区间
- 等级：≥85 high / ≥65 possible / ≥40 low；有效权重 < 0.60 记 `insufficient_information`
- 描述相似度：字符级（Jaccard 二元组 + SequenceMatcher），**非 Embedding**

### 7.4 v1 自身缺陷（黄金用例实测，2.0 改进靶点）

| 用例 | 现象 | 影响 |
|---|---|---|
| G05 黑 vs 白 | 颜色维度 0 分，总分仍 **77.91（possible）** | 颜色冲突缺少否决机制 |
| G09 缺颜色/品牌/描述 | 有效权重 0.65，总分 **99.79（high）** | 缺失维度归一化导致分数虚高 |
| G06/G08 时间冲突 | score=0 但 `match_level` 仍为 `possible` | 排除项等级不自洽（候选列表已过滤，直调函数可见） |
| 词表外同义 | 钱包 vs 钱夹、相机 vs 单反 → 类别相似度 **0.0** | 同义泛化依赖硬编码词表 |
| 颜色词表缺口 | 香槟金 vs 金色 → **0.0**；藏青/乳白未收录 | 相近色判断失效 |

---

## 8. 功能台账

### 8.1 已实现（可运行、有测试覆盖）

| 模块 | 能力 |
|---|---|
| 登记 | 中文自然语言/结构化输入；类别、颜色、品牌、校区、区域、建筑、楼层、时间提取；缺字段返回 `needs_more_info` + 追问；类目归一（兼容旧名）；编号六位补足 |
| 数据安全 | `confirm:true` 强制确认；UTF-8；文件锁 + 原子替换；路径穿越拦截；手机号/身份证拦截；`data_mode` 隔离 formal/test |
| 图片 | 路径限定 `images/`、格式与 10 MiB 限制、随记录存 `image_path` |
| 匹配 | 五维加权、缺失维度归一化、有效权重下限、时间冲突排除、仅日期整天区间、模糊区间、可解释 breakdown、top_n/min_score |
| 主动匹配 | 新增记录扫描历史、`pair_key` 去重、内部通知（不站外发送）；已有每日自动化产物 |
| 查询 | 编号/名称/类别/颜色/品牌/校区/地点/状态/时间范围；自然语言推断；模糊文本；`limit`；隐私字段过滤 |
| 认领 | 问题与答案分离；公开接口不返回答案；答案不入 `claims.json`；同一物品 24h 限 5 次；状态校验（已归还不能认领）；始终 `pending_human_review` |
| 分析 | 类别/校区/地点/时段/每日趋势/归还率/平均找回时间；5 分图 + 总览图 + JSON + MD；模拟数据声明；样本不足说明局限 |
| 工程 | 统一 CLI JSON；统一错误码；65 单元测试 + 62 集成用例；技能文档与脚本一致性校验；四算法对比实验 |

### 8.2 部分实现（有骨架，能力不足）

| 项 | 现状 | 缺口 |
|---|---|---|
| 多轮追问 | 单次返回缺失字段与 draft | 无会话状态，需调用方整包重传，不支持逐步补齐 |
| 图片理解 | 仅校验路径 + 依赖人工写描述 | 无 OCR/视觉特征提取，「多模态」名不副实 |
| 语义匹配 | 字符级相似度 + 硬编码同义词表 | 无向量/Embedding，词表外同义判 0 |
| 主动匹配 | 单条记录触发 + 每日自动化 | 无全量批量重扫、无分数变化追踪 |
| 认领流程 | 生成待审核记录 | 无审核动作（通过/驳回），无认领状态查询接口 |
| 测试 | 用例充分 | 4 个用例硬编码「正式库为空」，与真实数据冲突 |

### 8.3 未实现

| 项 | 说明 | 2.0 优先级 |
|---|---|---|
| 物品状态流转 | 无脚本把 `open` 改为 `returned`/`revoked`，`returned_at` 只能手改 JSON | P0 |
| 认领审核 | 无 approve/reject 接口，`claims.json` 永远停在 pending | P0 |
| 认领状态查询 | 技能文档声称支持，实际无接口 | P1 |
| 归还闭环 | 归还后自动关闭拾物/关联失物、关闭通知 | P0 |
| 账号与权限 | 无用户身份、无角色（学生/工作人员/管理员） | P1 |
| 审核工作台 | 无 UI/API，仅 CLI | P1 |
| 站外通知 | 明确不发送（README 已知边界） | P2 |
| 批量导入/导出 | 无 CSV/Excel 导入导出、无归档 | P2 |
| 数据备份自动化 | 本次已提供 `backup_project.py`，尚未接入定时任务 | P2 |
| 版本管理 | 非 Git 仓库，改动无历史 | P0（工程底线） |
| 统计显著性/AB 实验框架 | 有对比实验，无显著性检验与线上 AB | P2 |

---

## 9. 2.0 升级建议

### P0（不修则 2.0 无法验收）

1. **测试与真实数据解耦**：把「正式库为空」的断言改为**状态无关**写法（例如断言「测试写入的记录不出现在 formal」「formal 统计等于实际记录数」），而不是依赖库为空。涉及 `test_liyuanfinder.py::test_14`、`integration_cli_check.py` 的 M6/S4/V11/A2。
2. **建立版本管理**：`git init` + `.gitignore`（排除 `data/`、`backups/`、`reports/*.png`、`__pycache__`、`*.lock`），打 `v1.0-baseline` 标签。
3. **补齐状态流转接口**：新增 `scripts/update_status.py`（`returned`/`revoked`，写 `returned_at`，联动关闭通知），保留人工确认与审计字段。
4. **补齐认领审核接口**：新增 `scripts/review_claim.py`（approve/reject + 审核人 + 时间 + 备注），审核通过才允许状态流转。

### P1（2.0 核心体验）

5. **匹配算法增强**（以 `baseline/matcher_v1` 为对照，`--verify` 必须持续通过）：
   - 颜色/类别**冲突否决或强惩罚**（G05 应从 77.91 降到「不推荐」）；
   - 缺失维度改「惩罚系数」而非纯归一化（G09 不应为 high）；
   - 修正 `excluded` 时 `match_level` 不自洽；
   - 颜色词表补 `藏青/香槟金/乳白/米白`，同义词补 `钱包/钱夹`、`相机/单反`。
6. **认领状态查询**：`verify-claim` 增加只读 `status` 动作，返回 `claim_id`、`status`、`attempt_number`，不泄露他人信息。
7. **多轮会话状态**：以 `draft_id` 暂存草稿（建议 `data/private/drafts.json`），支持逐步补字段。
8. **技能文档同步**：脚本接口变更后更新 6 个 `SKILL.md` 并重建项目根目录同名 zip（项目约定，当前 6 个 zip 与文档一致）。

### P2（增强）

9. 引入轻量语义能力（jieba 分词 + 同义词/向量召回），保留纯规则降级路径。
10. 批量导入导出（CSV）、归档与保留策略。
11. `backup_project.py` 接入定时自动化（每日/每次升级前）。
12. 对比实验扩展到 v2，复用 `tests/compare_algorithms.py` 框架与 `baseline/` 基准。

---

## 10. 风险与红线

| 风险 | 说明 | 处置 |
|---|---|---|
| 删除正式数据 | `data/` 有 5 条真实记录 + 1 条私密验证 | **禁止清库**；已备份至 `restricted/` |
| 用 `tests/data` 覆盖正式库 | 现有测试均用 `data_mode: test`，X1 已校验 | 保持该约定 |
| 误改正式库让测试变绿 | 最危险的偷懒做法 | 改为改造测试，不改数据 |
| 私密数据外泄 | `contact_alias`、验证答案 | 备份隔离 + 清单只存哈希 + 报告不引用原文 |
| 基线被改动 | 对比实验失去意义 | `run_baseline.py --verify` 纳入 CI/每次实验前置 |
| 无 Git | 无历史、无法回滚 | P0 建议初始化仓库 |

---

## 11. 本次新增产物清单

| 路径 | 类型 | 说明 |
|---|---|---|
| `backups/20261127_112208_pre_upgrade/` | 备份 | 47 文件 / 901,664 字节，哈希校验通过 |
| `baseline/matcher_v1/{match_items.py,common.py,__init__.py}` | 基线快照 | 逐字节冻结，哈希与源文件一致 |
| `baseline/golden_cases.json` | 基线 | 15 条黄金用例与期望值 |
| `baseline/baseline_manifest.json` | 基线 | 参数、阈值、哈希清单 |
| `baseline/run_baseline.py`、`baseline/build_baseline.py`、`baseline/README.md` | 工具/文档 | 校验、重建、使用说明 |
| `scripts/backup_project.py` | 工具 | 可复用的升级前/定期备份 |
| `reports/upgrade_check.md` | 报告 | 本文件 |
| `reports/integration_test_results_pre_upgrade.json` | 基线结果 | 集成测试 62 用例原始结果 |

> 本次未修改任何既有业务脚本、未改动 `knowledge/`、未写入 `data/`、未删除任何文件；所有新增均为独立目录或新文件。
