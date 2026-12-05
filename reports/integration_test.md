# 荔园寻物通 · 技能运行环境集成测试报告

- 测试日期：2026-11-26（GMT+8）；修复后测试完成时间：2026-11-26T23:13:57+08:00；修复前基线完成时间：2026-11-26T23:12:16+08:00
- 测试对象：「荔园寻物通」专家的 6 个技能、它们调用的 Python 脚本、数据目录、技能文档与专家提示词
- 用例规模：CLI 级集成用例 **62 项**（同一套用例分别跑在“修复前副本”和“修复后项目”上）；项目单元测试 **65 个**
- 修复前：**52 项通过、10 项不通过**（R4、M2、M3、M7、S10、V10、D1、D2、D3、D4）
- 修复后：**62 项通过、0 项不通过**；单元测试 **65 个全部通过**（原有 50 个 + 新增 15 个回归用例）
- 数据边界：**所有写操作均使用 `data_mode: test`（只写 `tests/data/`）；正式目录 `data/` 未被写入，5 个正式数据文件的 SHA-256 测试前后一致**

## 一、总体结论

六个技能均已安装、能被 Skill 工具加载、能真实调用对应脚本，Python 依赖完整，路径全部指向 `D:/LiyuanFinder`。修复前有 **10 项检查不通过**，其中 6 项是脚本功能缺陷或行为不一致、4 项是技能文档与脚本实际行为不符；另有 2 处隐私加固点通过人工审查发现并已加固（见第四、五节）。**修复后 62/62 项全部通过。**

### 1.1 各技能结论

| 技能 | 已安装 | SKILL.md 配置 | Skill 工具加载 | 对应脚本 | 用例数 | 修复前不通过 | 修复后 |
|---|---|---|---|---|---:|---|---|
| register-lost | 是 | 已修正 | 成功 | `register_lost.py` | 10 | R4 | **10/10 通过** |
| register-found | 是 | 已修正 | 成功 | `register_found.py` | 6 | 0 项 | **6/6 通过** |
| match-items | 是 | 已修正 | 成功 | `match_items.py` | 9 | M2、M3、M7、D2 | **9/9 通过** |
| search-items | 是 | 已修正 | 成功 | `search_items.py` | 11 | S10、D3 | **11/11 通过** |
| verify-claim | 是 | 已修正 | 成功 | `verify_claim.py` | 12 | V10、D4 | **12/12 通过** |
| analyze-items | 是 | 正确 | 成功 | `analyze_items.py` | 4 | 0 项 | **4/4 通过** |
| 环境检查、文档一致性、跨技能一致性（E/D/X 类） | — | 已修正 | — | — | 10 | D1 | **10/10 通过** |

说明：用例数含该技能对应的 D 类文档一致性用例（D2→match-items、D3→search-items、D4→verify-claim）；D1 同时涉及 register-lost 与 register-found，计入“E/D/X 类”。

## 二、逐项测试记录

每个用例都以技能文档规定的方式真实执行：`python D:/LiyuanFinder/scripts/<脚本>.py --input '<JSON>'`，工作目录设在项目之外的临时目录。“修复前”列取自原始脚本与原始技能文档副本上的同一条用例。

### 2.1 环境与配置（全部技能）（6 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| E1 | 六个技能目录与 SKILL.md 是否存在 | 检查 C:/Users/luoyang/.workbuddy/skills/<技能>/SKILL.md 是否存在 | 六个 SKILL.md 均存在 | 通过 | 缺失：无 | ✅ 通过 |
| E2 | SKILL.md frontmatter（name 与目录一致、含 description） | 解析每个 SKILL.md 的 frontmatter，比对 name 与目录名、是否含 description | 六个 frontmatter 均正确 | 通过 | 异常：无 | ✅ 通过 |
| E3 | 技能引用的 Python 脚本是否存在 | 检查 scripts/ 下 6 个脚本文件是否存在 | 六个脚本均存在于 scripts/ | 通过 | 缺失：无 | ✅ 通过 |
| E4 | Python 依赖（matplotlib、msvcrt） | 子进程执行 `import matplotlib, msvcrt` 并读取版本 | matplotlib 可导入 | 通过 | Python 3.14.3，matplotlib 3.11.2 | ✅ 通过 |
| E5 | 所有技能是否只引用同一项目目录 D:/LiyuanFinder | 正则提取 6 份 SKILL.md 中的全部盘符路径，检查是否都以 D:/LiyuanFinder 开头 | 无项目外路径 | 通过 | 项目外引用：无 | ✅ 通过 |
| E6 | 专家提示词声明六个技能 | 读取专家提示词 liyuanfinder.md 的 skills 列表 | liyuanfinder.md 存在且 skills 列表包含全部六个技能 | 通过 | 未声明：无 | ✅ 通过 |

### 2.2 register-lost · 校园失物登记（10 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| R1 | 信息不足时追问且不写入 | `register_lost.py`，text=“在图书馆丢了手机”，confirm=true | status=needs_more_info，记录数不变 | 通过 | status=needs_more_info，missing_fields=['campus', 'event_time']，记录数=1 | ✅ 通过 |
| R2 | 未传 confirm:true 时拒绝写入 | 字段完整但不传 confirm | error.code=confirmation_required，记录数不变 | 通过 | error.code=confirmation_required，记录数=1 | ✅ 通过 |
| R3 | 完整信息登记并核验落盘（含中文无乱码） | 字段完整 + confirm=true（从项目外的临时目录调用），再读取 tests/data/lost_items.json 核对 | success=true、status=registered、文件中存在同编号 type=lost 记录、关键字段一致 | 通过 | 编号=L000002，落盘=是，type=lost，description一致=是 | ✅ 通过 |
| R4 | 结构化字段中的旧版类目名归一为知识库标准名 | 同 R3，但 category 传旧版类目名「数码产品」、subcategory 传「水杯」 | category 存储为知识库标准名「生活用品」（与子类「水杯」一致），subcategory 为「水杯」 | ❌ 不通过：category=数码产品，subcategory=水杯 | category=生活用品，subcategory=水杯 | ✅ 通过 |
| R5 | 描述含手机号时拒绝登记 | description 含 11 位手机号样式的数字 | error.code=sensitive_data_rejected，记录数不变 | 通过 | error.code=sensitive_data_rejected，记录数=2 | ✅ 通过 |
| R6 | 非法校区被拒绝 | campus=“深圳校区” | error.code=invalid_campus | 通过 | error.code=invalid_campus | ✅ 通过 |
| R7 | 非法时间被拒绝 | event_time=“2026-13-45T25:00:00+08:00” | error.code=invalid_datetime | 通过 | error.code=invalid_datetime | ✅ 通过 |
| R8 | 仅给日期时不补造钟点，校区别名归一 | event_time=“2026-11-25”（只有日期），campus=“丽湖” | event_time 原样保存为 2026-11-25，campus=丽湖校区 | 通过 | 编号=L000003，event_time=2026-11-25，campus=丽湖校区 | ✅ 通过 |
| R9 | 图片路径校验（目录外、不存在） | image_path=“README.md” 与 “images/not_exist.png” | README.md→invalid_image_location；不存在→invalid_image | 通过 | README.md→invalid_image_location；images/not_exist.png→invalid_image | ✅ 通过 |
| R10 | 自然语言缺时间/校区/地点时集中追问 | text=“昨天在图书馆丢了一个东西” | status=needs_more_info 且给出 questions | 通过 | status=needs_more_info，missing_fields=['campus'] | ✅ 通过 |

### 2.3 register-found · 校园拾物登记（6 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| F1 | 拾物登记：公开记录与私有验证分离保存 | `register_found.py`：只有日期的拾取时间 + 2 项模拟隐藏验证特征 + images/mock_item.png | registered；公开记录无验证字段/答案；私有条目 2 项；返回计数=2；图片路径已保存 | 通过 | 编号=F000003，公开记录验证字段=无，私有条目数=2，返回计数=2，答案泄露=否 | ✅ 通过 |
| F2 | 隐藏验证特征数量/空答案校验 | verification_features 给 6 项；以及 answer 为空白 | 超过 5 项与空答案均返回 invalid_verification | 通过 | 6 项→invalid_verification；空答案→invalid_verification | ✅ 通过 |
| F3 | 无隐藏特征时计数为 0 且不创建私有条目 | verification_features=[] | registered，verification_feature_count=0，私有文件无该编号 | 通过 | 编号=F000004，计数=0 | ✅ 通过 |
| F4 | images/ 内非图片格式被拒绝 | 在 images/ 临时放入一个 .txt 作为 image_path（用后删除） | error.code=invalid_image_type | 通过 | error.code=invalid_image_type | ✅ 通过 |
| F5 | 只有图片没有文字描述时不登记并追问 | 只传 image_path，不传任何文字描述 | status=needs_more_info，记录数不变 | 通过 | status=needs_more_info，记录数=4 | ✅ 通过 |
| F6 | 拾物登记时间冲突样本 + 测试数据标记 | 登记拾取时间为 11-23 的雨伞（作为时间冲突样本），并检查全部拾物的 data_label | 登记成功；tests/data 所有拾物均带模拟数据标记 | 通过 | 编号=F000005，全部带模拟标记=是 | ✅ 通过 |

### 2.4 match-items · 多维度智能物品匹配（8 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| M1 | 失物 L000001 匹配拾物 | `match_items.py` item_type=lost，item_id=L000001，min_score=0 | 首选 F000001、高度匹配；已归还的 F000002 被排除；分数降序 | 通过 | status=completed，候选=['F000001', 'F000004']，首选分数=98.09，等级=高度匹配，按状态排除=1 | ✅ 通过 |
| M2 | 拾取记录只有日期（与丢失同日）不应被判为时间冲突 | item_type=lost，item_id=新登记的有具体钟点的失物（11-24 12:30）；候选应含同日仅日期的拾物 | 候选包含 F000003；时间冲突排除数=1（仅样本 F000005） | ❌ 不通过：候选=['F000004', 'F000001']，时间冲突排除=2，按状态排除=1 | 候选=['F000003', 'F000004', 'F000001']，时间冲突排除=1，按状态排除=1 | ✅ 通过 |
| M3 | 失物只有日期时按区间相容计分 | item_type=found，item_id=有具体钟点的拾物（11-25 18:05）；候选应含仅登记日期的失物（11-25） | 候选包含 L000003 且时间相似度≥0.99 | ❌ 不通过：候选=['L000003', 'L000001', 'L000002']，L000003 时间相似度=0.7779 | 候选=['L000003', 'L000001', 'L000002']，L000003 时间相似度=1.0 | ✅ 通过 |
| M4 | 拾取时间早于丢失时间的记录被排除 | item_type=lost，item_id=仅登记日期的失物（11-25）；11-24、11-23 的拾物应被排除 | F000005 不在候选中，时间冲突排除数=2 | 通过 | 候选=['F000004', 'F000001']，时间冲突排除=2 | ✅ 通过 |
| M5 | 匹配参数校验 | L999999 / item_type=found+L 编号 / item_type=all / 不传编号 / top_n=0 | L999999→item_not_found；类型不符→item_not_found；all→invalid_item_type；缺编号→missing_item；top_n=0→invalid_match_parameter | 通过 | L999999→item_not_found；found+L 编号→item_not_found；all→invalid_item_type；缺编号→missing_item；top_n=0→invalid_match_parameter | ✅ 通过 |
| M6 | 正式与测试数据不混用 | data_mode=formal，item_id=L000001（正式库为空） | formal 模式查不到 test 模式记录 | 通过 | formal 模式 L000001→item_not_found | ✅ 通过 |
| M7 | 短编号自动补足（与 search 脚本一致） | item_id=“L1”（短编号） | item_id=L1 等价于 L000001 | ❌ 不通过：L1→item_not_found | L1→L000001 | ✅ 通过 |
| M8 | 输出结构与文档一致 | 检查返回的 weights、breakdown.location 分项字段名、ownership_determination、候选字段集合 | weights=类别0.30/颜色0.15/地点0.20/时间0.15/品牌0.10/描述0.10；地点分项为 campus/zone/building/floor；归属恒为 not_determined；候选无私有字段 | 通过 | weights={'category': 0.3, 'color': 0.15, 'location': 0.2, 'time': 0.15, 'brand': 0.1, 'description': 0.1}，地点分项键=['building_similarity', 'campus_similarity', 'zone_similarity']，ownership=not_determined，候选私有字段=无 | ✅ 通过 |

### 2.5 search-items · 校园失物招领查询（10 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| S1 | 短编号 F001 自动补为 F000001 | `search_items.py` item_id=“F001”，status=all | 返回 F000001 | 通过 | 结果=['F000001']，applied_filters.item_id=F000001 | ✅ 通过 |
| S2 | 自然语言 + 结构化条件 + 时间范围查询 | 自然语言 query + item_name/color/campus/status + 时间范围 11-24 00:00 至 11-26 23:59:59 | 仅返回 F000001，条件全部生效 | 通过 | 结果=['F000001']，applied_filters={'item_name': '手机', 'category': '电子产品', 'color': '黑色', 'campus': '粤海校区', 'status': 'open'} | ✅ 通过 |
| S3 | 纯关键词模糊查询 | query=“透明保护壳”，infer_filters=false，fuzzy=true | 命中 L000001 与 F000001 | 通过 | 结果=['L000001', 'F000001']，query_mode=text | ✅ 通过 |
| S4 | 正式库为空时返回“无结果”而非执行失败 | data_mode=formal（正式库为空），status=all | success=true、status=completed、result_count=0、data_mode=formal | 通过 | success=True，status=completed，result_count=0 | ✅ 通过 |
| S5 | 查询结果隐私（不含联系方式/验证信息） | status=all，limit=100，检查结果项的字段集合 | 结果项只含公开字段 | 通过 | 非公开字段=无 | ✅ 通过 |
| S6 | 状态过滤：已归还记录默认不出现在结果中 | item_name=“背包”，分别用 status=all 与默认 open | status=all 含 F000002；默认 open 不含 | 通过 | all→['F000002']；open→[] | ✅ 通过 |
| S7 | 查询参数校验 | 起止时间倒置 / limit=500 / item_type=everything / 11 月 31 日 | 起止倒置→invalid_date_range；limit=500→invalid_limit；item_type=everything→invalid_item_type；无效日期→invalid_datetime | 通过 | 起止倒置→invalid_date_range；limit=500→invalid_limit；item_type=everything→invalid_item_type；无效日期→invalid_datetime | ✅ 通过 |
| S8 | 旧版类目名可作为查询条件 | category=“数码产品”（旧版类目名） | category=数码产品 能命中类目为「电子产品」的失物 | 通过 | result_count=1，结果=['L000001'] | ✅ 通过 |
| S9 | limit 生效并报告总数 | status=all，limit=2 | 返回 2 条且 result_count>2 | 通过 | 返回=2，result_count=8 | ✅ 通过 |
| S10 | 半天时间范围的查询兼顾仅日期记录 | item_type=lost，时间范围 11-25 12:00–18:00（半天范围） | 命中 L000001（11-25 14:30）与仅登记日期的 L000003（11-25），不含 11-24 的 L000002 | ❌ 不通过：结果=['L000001']，result_count=1 | 结果=['L000003', 'L000001']，result_count=2 | ✅ 通过 |

### 2.6 verify-claim · 校园物品认领辅助验证（11 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| V1 | 获取验证问题（不含答案） | `verify_claim.py` found_item_id=带 2 项隐藏特征的拾物（只取问题，不提交答案） | status=verification_required，2 个问题，剩余 5 次，输出无 answer 字段 | 通过 | status=verification_required，问题数=2，剩余=5，私有字段=无 | ✅ 通过 |
| V2 | 提交答案后生成待人工审核记录 | 提交 2 个正确的模拟答案 + lost_item_id + claimant_alias + confirm=true | status=pending_human_review；C 开头编号已落盘；归属=not_determined；claims.json 无 answer 字段与答案原文；拾物状态仍为 open | 通过 | status=pending_human_review，申请编号=C000001，落盘=是，得分=100.0，归属=not_determined，拾物状态=open，得分100=是 | ✅ 通过 |
| V3 | 未传 confirm:true 时拒绝写入 | 提交答案但不传 confirm | error.code=confirmation_required，认领记录数不变 | 通过 | error.code=confirmation_required，认领记录数=1 | ✅ 通过 |
| V4 | 答案数量不符被拒绝 | answers 只给 1 个（问题有 2 个） | error.code=invalid_answers | 通过 | error.code=invalid_answers | ✅ 通过 |
| V5 | 称呼含疑似手机号被拒绝 | claimant_alias 含 11 位数字 | error.code=sensitive_data_rejected | 通过 | error.code=sensitive_data_rejected | ✅ 通过 |
| V6 | 已归还物品不能发起认领 | found_item_id=已归还的 F000002 | error.code=item_not_claimable | 通过 | error.code=item_not_claimable | ✅ 通过 |
| V7 | 编号校验 | F999999 / 把 L000001 当拾物编号 / 不传编号 | 不存在→item_not_found；L 编号当拾物→item_not_found；缺编号→missing_found_item | 通过 | F999999→item_not_found；L000001 当拾物→item_not_found；缺编号→missing_found_item | ✅ 通过 |
| V8 | 无隐藏验证特征时转人工 | found_item_id=没有隐藏特征的拾物 | error.code=verification_not_available | 通过 | error.code=verification_not_available | ✅ 通过 |
| V9 | 24 小时内最多 5 次验证 | 同一拾物连续提交 6 次答案 | 第 2–5 次返回 pending_human_review；第 6 次→verification_attempt_limit_reached；之后剩余次数=0；低分同样不自动拒绝 | 通过 | 第2–5次=['pending_human_review', 'pending_human_review', 'pending_human_review', 'pending_human_review']；第6次→verification_attempt_limit_reached；剩余次数=0，认领记录数=5 | ✅ 通过 |
| V10 | 短编号自动补足 | found_item_id=“F3”（短编号） | found_item_id=F3 等价于 F000003 | ❌ 不通过：F3→item_not_found | F3→verification_required | ✅ 通过 |
| V11 | 正式与测试数据不混用 | data_mode=formal（正式库为空） | formal 模式查不到 test 模式拾物 | 通过 | formal 模式 F000003→item_not_found | ✅ 通过 |

### 2.7 analyze-items · 校园失物招领数据分析（4 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| A1 | test 模式分析报告（含模拟数据声明） | `analyze_items.py` data_mode=test，output_name=integration_test_test.png | 8 个产出文件存在且非空；JSON/MD 数字与数据文件一致；含「模拟数据声明」；不含联系方式与验证答案 | 通过 | status=completed，缺失/空文件=无，数字一致=是，模拟声明=有，隐私泄露=否，totals={'lost': 3, 'found': 5, 'all': 8} | ✅ 通过 |
| A2 | formal 模式（正式库为空）不编造数据 | data_mode=formal，output_name=integration_test_formal.png（正式库为空） | 成功产出 8 个文件；totals 全为 0；标注「数据范围说明」而非「模拟数据声明」；含「暂无数据」 | 通过 | status=completed，缺失/空文件=无，totals={'lost': 0, 'found': 0, 'all': 0}，模拟声明=无 | ✅ 通过 |
| A3 | 输出文件名校验 | output_name=“../escape.png” 与 “report.jpg” | ../escape.png 与 report.jpg 均→invalid_output_name | 通过 | ../escape.png→invalid_output_name；report.jpg→invalid_output_name | ✅ 通过 |
| A4 | PNG 文件有效性 | 检查 6 个 PNG 文件的文件头 | 6 张 PNG 均有合法文件头 | 通过 | 合法=6/6 | ✅ 通过 |

### 2.8 技能文档与脚本一致性（4 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| D1 | 登记技能的类目示例与知识库一致 | 读取 register-lost、register-found 的 SKILL.md，检查类目示例与调用命令中的取值 | 示例与调用命令使用标准类目名「电子产品」「箱包」，不再以「数码产品」「服饰箱包」作为取值 | ❌ 不通过：仍作为取值的旧名：`category: 数码产品`、`category: 服饰箱包`、"category":"数码产品" | 仍作为取值的旧名：无 | ✅ 通过 |
| D2 | 匹配规则说明与脚本一致 | 读取 match-items 的 SKILL.md，检查地点分项权重、类别相似度取值、分项字段名 | 地点分项=校区40%/区域20%/建筑30%/楼层10%；同大类不同子类=0.5；分项字段为 building_similarity | ❌ 不通过：含 35%=是，含 place_similarity=是，含 building_similarity=否，含 0.8 子类说明=是 | 含 35%=否，含 place_similarity=否，含 building_similarity=是，含 0.8 子类说明=否 | ✅ 通过 |
| D3 | 类目示例与知识库一致 | 读取 search-items 的 SKILL.md，检查类目示例 | 以标准类目名作为示例，不以旧版类目名作为示例 | ❌ 不通过：示例仍用旧名「数码产品」=是 | 示例仍用旧名「数码产品」=否 | ✅ 通过 |
| D4 | 编号说明与脚本行为一致 | 读取 verify-claim 的 SKILL.md，检查短编号说明 | 说明脚本会自动补足短编号，且不再写「脚本要求六位编号」 | ❌ 不通过：仍写「脚本要求六位编号」=是，已说明自动补足=否 | 仍写「脚本要求六位编号」=否，已说明自动补足=是 | ✅ 通过 |

### 2.9 跨技能一致性（3 项）

| 编号 | 测试项 | 测试方法 | 预期结果 | 修复前 | 修复后实际结果 | 是否通过 |
|---|---|---|---|---|---|---|
| X1 | 正式数据 data/ 未被测试写入 | 对 data/ 下 5 个正式数据文件计算 SHA-256，测试前后比对 | 5 个正式数据文件哈希前后一致 | 通过 | 一致 | ✅ 通过 |
| X2 | 命令行 JSON 输出为 UTF-8 | 每次调用后把输出按 UTF-8 解码，检查是否出现替换符 | 所有脚本输出无乱码 | 通过 | 无乱码 | ✅ 通过 |
| X3 | 统一 JSON 输入输出格式 | 每次调用检查 success / status / error.code 与退出码的对应关系 | 成功=success/status/退出码0；失败=error.code/退出码1 | 通过 | 全部符合 | ✅ 通过 |

## 三、补充测试记录（工具级与人工检查）

| 编号 | 项目 | 方法 | 预期结果 | 实际结果 | 是否通过 |
|---|---|---|---|---|---|
| T1 | 技能能否被调用 | 用 Skill 工具逐个加载 6 个技能；修改文档后再次加载 5 个改动技能（其中 search-items 在最后一次改动后又单独加载一次） | 每个技能都返回“Base directory + 完整 SKILL.md 正文” | 修改前 6/6 成功；修改后 5/5 成功 | ✅ 通过 |
| T2 | 通过 Bash 工具按文档原样调用（内联中文 JSON） | 在 Git Bash 中直接执行 6 条文档写法的命令，全部 `data_mode: test` | 退出码 0、中文无乱码、落盘正确 | register_lost：登记 **L000004**，类目「电子产品」，描述中文完整；register_found：登记 **F000006**，`verification_feature_count=2`，返回内容不含验证字段；match：L000004 → **F000006（96.75，高度匹配，有效权重 100%）**、F000001（57.25，低度匹配），按状态排除 1 条、时间冲突排除 2 条；search：result_count=1（F000006）；verify：`verification_required`，2 个问题，剩余 5 次；analyze（test）：失物 4、拾物 6、归还率 16.67%、匹配通知 1 | ✅ 通过 |
| T3 | 私有验证记录只核对数量 | 执行 register-found 文档中“只输出数量”的核对命令 | 只打印一个整数 | 输出 `2`，未输出任何问题或答案 | ✅ 通过 |
| T4 | 图像识别能力（register-found 依赖模型视觉） | 用 matplotlib 绘制合成测试图（蓝色保温杯 + 一张带**模拟**学号的校园卡图形），用 ViewImage 按技能要求识别物品并检查敏感信息，用后删除 | 能说出物品名称/颜色/可见外观；能发现卡面上的姓名与学号属于敏感信息 | 识别出蓝色保温杯（深色杯盖、白色环带印有“SZU”）；发现右侧卡片含模拟姓名与 11 位模拟学号，按规则不得登记为公开图片；文字渲染清晰 | ✅ 通过（仅限合成图，见第六节） |
| T5 | 项目自带单元测试回归 | `python -m unittest discover -s tests` | 全部通过 | **65 个全部通过**（修复前 50 个；新增 tests/test_integration_fixes.py 15 个） | ✅ 通过 |
| T6 | 技能安装包与已安装文档一致 | 逐个读取项目根目录 6 个 zip，与 `~/.workbuddy/skills/<技能>/SKILL.md` 逐字节比对 | 完全一致 | 6/6 一致（5 个改动技能的 zip 已用 Python zipfile 重建） | ✅ 通过 |

## 四、逐项检查结论（对应检查清单）

| 检查项 | 结论 | 说明 |
|---|---|---|
| 技能是否存在 | **是** | 6 个技能目录及 SKILL.md 均位于 `C:/Users/luoyang/.workbuddy/skills/`（E1） |
| SKILL.md 配置是否正确 | **frontmatter 正确；正文曾有 4 处与脚本不符，已修正** | name 与目录一致、含 description（E2）；正文问题见 D1–D4 |
| 技能能否调用对应 Python 脚本 | **能** | 62 项 CLI 用例 + T2 的 6 次真实调用全部成功；信息不足、未确认、非法参数均被正确拒绝 |
| Python 依赖是否完整 | **完整** | Python 3.14.3；唯一第三方依赖 matplotlib 3.11.2（`requirements.txt` 要求 `>=3.8,<4.0`）；其余只用标准库，Windows 下用到 `msvcrt`（E4） |
| 文件路径是否正确 | **正确** | 脚本用 `__file__` 定位项目根目录，在项目之外的临时目录调用全部成功；6 份技能文档只引用 `D:/LiyuanFinder`（E5） |
| 是否共享同一个项目目录 | **是** | 全部为 `D:/LiyuanFinder`；专家提示词声明的 6 个技能与安装的技能一致（E6） |
| JSON 输入输出格式是否一致 | **框架一致；3 处不一致已修复** | 输出统一为 `{success, status, ...}` / `{success:false, error:{code,message}}`，退出码 0/1（X3）。已修复：短编号（M7、V10）、类目取值（R4）、仅日期时间语义（M2、M3、S10）。仍保留的有意差异见 4.1 |
| 模拟数据与正式数据是否混用 | **未发现混用** | 正式库 `data/` 在整个测试过程中保持为空且哈希未变（X1）；test 模式记录全部带“模拟数据”标记（F6）；formal 模式查不到 test 记录（M6、V11）；test 模式报告含“模拟数据声明”，formal 模式报告标注“数据范围说明”且数字全为 0、不编造（A1、A2） |
| 是否存在隐私泄露风险 | **未发现实际泄露；文档中 2 处可加固点已加固；仍有 3 项设计层面的风险未消除** | 查询、匹配、认领、分析输出均不含联系方式或验证答案（S5、M8、V1、V2、F1、A1）；答案原文不写入认领记录；24 小时 5 次限制有效（V9）。已加固：P8、P9。未消除的风险见第七节 |

### 4.1 各脚本接口一览

| 脚本 | 输入关键参数 | 成功输出 | 是否写数据 |
|---|---|---|---|
| `register_lost.py` | `data_mode`、`confirm`、`category`/`subcategory`/`color`/`brand`/`campus`/`location`/`event_time`/`description`/`image_path`（也支持自然语言 `text`） | `status: registered` + `item`；信息不足时 `status: needs_more_info` + `missing_fields`/`questions` | 是（`lost_items.json`） |
| `register_found.py` | 同上 + `verification_features` | `registered` + `item` + `verification_feature_count` | 是（`found_items.json` + `private/verification.json`） |
| `match_items.py` | `data_mode`、`item_type`（`lost`/`found`）、`item_id`、`min_score`、`top_n` | `completed` + `candidates[]`/`source_item`/`weights`/`excluded_*` | 否 |
| `search_items.py` | `data_mode`、`item_type`（`all`/`lost`/`found`）、`query` 或 `item_id`/`item_name`/`category`/`color`/`brand`/`campus`/`location`/`status`/`date_from`/`date_to`/`limit` | `completed` + `results[]`/`result_count`/`applied_filters` | 否 |
| `verify_claim.py` | `data_mode`、`found_item_id`；提交时加 `answers`、`confirm`、可选 `lost_item_id`/`claimant_alias` | 只取问题时 `verification_required` + `questions`；提交后 `pending_human_review` + `claim` | 是（`claims.json`） |
| `analyze_items.py` | `data_mode`、`output_name` | `completed` + 统计字段 + 产出文件路径 | 否（只写 `reports/`） |

所有脚本失败时统一返回 `{"success": false, "error": {"code": ..., "message": ...}}` 且退出码为 1。保留的有意差异：`item_type` 的取值集合在 match（仅 `lost`/`found`）与 search（多一个 `all`）不同；verify 使用 `found_item_id` 而不是 `item_id`。两者都已在技能文档中写明，不构成缺陷。

## 五、发现的问题与修复

| 编号 | 类别 | 问题 | 严重程度 | 影响 | 修复 | 对应用例 | 复测 |
|---|---|---|---|---|---|---|---|
| P1 | 脚本缺陷 | **只登记了日期的拾取记录被误判为“时间冲突”**：脚本把 `2026-11-24` 当成当天 00:00，只要丢失时间晚于 02:00 就被排除 | **高** | 技能规定用户只说“昨天”就登记为仅日期，因此**同一天丢失并拾到的物品会匹配不到**；失物只有日期时时间相似度也被压低（0.78） | `match_items.py`：仅日期按当天整天区间处理；只有日期早于丢失日期（前一日或更早）才判冲突 | M2、M3、M4 | ✅ |
| P2 | 脚本缺陷 | **半天时间范围的查询漏掉仅日期记录**：查询“11-25 下午”时，只登记了“11-25”的记录被排除 | **中** | “昨天下午丢的”这类查询会漏掉同类记录 | `search_items.py`：仅日期记录按整天与查询范围求交集 | S10 | ✅ |
| P3 | 数据不一致 | **结构化字段里的旧版类目名原样入库**：技能文档示例让智能体传「数码产品」「服饰箱包」，知识库已改用「电子产品」「箱包」，统计按原始值分组会把同类物品拆成两类 | **中** | 分析报告类别统计失真 | `common.py` 的 `build_draft` 按知识库把类别与子类归一为标准名 | R4 | ✅ |
| P4 | 行为不一致 | **短编号只有 search 支持**：`L1`、`F001` 在 match、verify、auto_match 中报 `item_not_found` | 低 | 同一编号在不同脚本里行为不同 | 新增公共函数 `normalize_item_id`，在 `get_record`、`verify_claim.py`、`auto_match.py` 入口统一规范；`search_items.py` 改为复用 | M7、V10 | ✅ |
| P5 | 文档不符 | **match-items 技能的匹配规则说明与脚本不符**：写的是地点=校区 35%+地点 65%、子类不同记 0.8、字段名 `place_similarity`；脚本实际是校区 40%/区域 20%/建筑 30%/楼层 10%、同大类不同子类 0.5、字段名 `building_similarity` | **中** | 智能体会按错误的权重和字段去解释匹配结果 | 重写对应段落 | D2 | ✅ |
| P6 | 文档不符 | **登记技能与查询技能的类目示例使用旧版类目名**（P3 的根源） | 中 | 诱导智能体写入旧名 | 示例改为标准类目名，并列出 8 个标准类目 | D1、D3 | ✅ |
| P7 | 文档不符 | verify-claim 写“脚本要求六位编号”，与修复后的行为不符 | 低 | — | 改为“脚本会自动补足短编号” | D4 | ✅ |
| P8 | 隐私加固 | **register-found 要求“读取私有验证文件”来核对条目数**，会让所有隐藏答案进入模型上下文，只靠模型自觉不外泄 | 中 | 潜在泄露面 | 改为只输出数量的核对命令，答案不进入对话 | 文档审查（T3） | ✅ |
| P9 | 隐私加固 | 登记技能核验落盘时需要读取含 `contact_alias` 的记录文件，原文没有提醒 | 低 | 联系别名可能被复述 | 加入“`contact_alias` 属于内部联络线索，不得复述”的约束 | 文档审查 | ✅ |
| P10 | 环境依赖（未修改） | 命令行中文输出的编码取决于 Python 默认编码 | 低 | 本 WorkBuddy 环境已设置 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`，输出正常（X2）；在未设置的 GBK 终端里以 UTF-8 解码会乱码 | **不修改脚本**：强制 UTF-8 反而会让 GBK 控制台直接显示乱码 | X2 | 记录 |

### 5.1 修复带来的行为变化

1. 入库的类别与子类可能与传入值不同，**以知识库为准**：例如「数码产品」+「手机」存为「电子产品」+「手机」，「数码产品」+「水杯」存为「生活用品」+「水杯」；知识库不认识的类别原样保留。
2. `L1`、`F001`、小写的 `f001` 这类短编号在 match、verify、auto_match 中也会被接受并补足为六位。
3. 仅含日期的事件时间统一表示“当天未知时刻”：匹配时与丢失同日不会因缺少钟点被排除；查询时与该日有交集的时间范围都会命中。

## 六、受 WorkBuddy 版本或模型能力限制的功能（如实说明）

1. **图像识别完全依赖当前模型的视觉能力**，脚本本身不做任何图像识别。本次只用**合成图**验证了“识别物品特征”和“发现敏感信息”两个环节可用；**真实照片的识别准确率、模糊或遮挡场景未验证**。生成真实感测试图会消耗图像生成点数，未获授权，因此没有执行。如果模型不具备视觉能力，register-found 只能退回“请用户文字描述”。
2. **图片中的敏感信息只能靠模型视觉判断**。脚本只对描述文本中的手机号、身份证号做正则拦截，对图片内容无任何检查能力。
3. **自然语言理解分两层**：脚本内的时间、地点、类别提取是关键词规则；口语化表达的理解依赖模型。本次没有测试复杂口语表达。
4. **命令行输出编码依赖环境变量**（见 P10）。本环境已正确设置，其他终端不保证。
5. **未测试“技能内再触发技能”的自动链路**：register-lost、register-found 的文档要求登记后调用 match-items 技能，本次只分别验证了各技能对脚本的调用。
6. **多轮对话确认流程无法自动验证**：草稿表格、等待用户确认、用户修改后重新确认，属于对话行为；本次只验证了脚本层的 `confirm: true` 强制校验（R2、V3）。
7. **本次未覆盖的内容**：`--input-file` 与标准输入两种传参方式（技能文档未使用，本次没有测试，也没有在项目单元测试中找到对应用例）；并发登记与损坏 JSON 文件的处理（项目单元测试中有按名称对应的 `test_12`、`test_10`，随 65 个用例一起通过，但不是在命令行层面验证的）；大数据量性能；真实归还流程。
8. **“修复前”结果的取得方式**：把备份的原始 5 个脚本与原始 6 份技能文档复制到临时目录，用同一套 62 项用例重跑得到，原始文件本身未被改动。`register_lost.py`、`register_found.py`、`analyze_items.py` 本次没有改动，基线运行时直接使用当前文件，因此 register-lost 在“修复前”列的不通过（R4）来自它调用的公共模块 `common.py`，而不是脚本自身。

## 七、遗留风险与建议

1. **隐藏验证答案以明文 JSON 保存**（`data/private/verification.json`）。任何有文件读取权限的进程或模型都能读到，现有防护只是“技能文档约束 + 脚本不输出”。建议：答案只存哈希；或把私有文件移到模型不可读的目录。
2. **验证答案会经过命令行参数**（`--input '{...}'`），因此出现在会话的工具调用记录里。用户本来就在对话中输入过答案，这不是新的泄露面，但会话记录会留存。建议正式系统改为表单直接写入。
3. **`contact_alias` 与公开记录存放在同一个文件**，智能体核验落盘时需要读取该文件，联系别名会进入模型上下文。已加入“不得复述”的约束（P9），但建议核验改用 `search_items.py` 按编号查询。
4. **`tests/data/` 不是持久存储**：单元测试和集成脚本都会重置它，test 模式下登记的记录随时会消失。
5. **`auto_match.py` 没有被任何技能直接使用**，本次只通过单元测试回归，没有做 CLI 级集成测试。
6. **认领验证的分数是文字相似度**，答对不代表就是失主；系统始终不自动认定归属，这一点已验证（V2、V9），但人工交接环节不在系统内。

## 八、变更文件清单与备份

**修改前文件已完整备份**到 `D:/LiyuanFinder/.workbuddy/backup/integration_test_20261126/`（`scripts/`、`skills/`、`zips/`、`README.md`）。

| 类别 | 文件 | 改动 |
|---|---|---|
| 脚本 | `scripts/common.py` | 新增 `normalize_item_id`；`get_record` 规范编号；`build_draft` 归一类别与子类 |
| 脚本 | `scripts/match_items.py` | `_time_window` 仅日期按整天；`_time_relation` 仅日期拾取早于丢失日期判冲突；更新模块注释 |
| 脚本 | `scripts/search_items.py` | 复用公共 `normalize_item_id`；时间范围过滤兼顾仅日期记录 |
| 脚本 | `scripts/verify_claim.py` | 入口统一规范编号（私有特征查找与次数统计使用同一编号） |
| 脚本 | `scripts/auto_match.py` | 规范 `item_id` |
| 技能文档 | `~/.workbuddy/skills/` 下 register-lost、register-found、match-items、search-items、verify-claim 的 `SKILL.md` | 见 P5–P9；**analyze-items 未改动** |
| 安装包 | 项目根目录 5 个同名 zip | 用 Python zipfile 重建，与已安装 SKILL.md 逐字节一致（T6） |
| 项目文档 | `README.md`、`knowledge/lost_found_rules.md` | 补充类目归一、仅日期时间、短编号、集成测试用法的说明 |
| 新增测试 | `tests/integration_cli_check.py` | 62 项 CLI 级集成用例，可重复运行，自动重置 `tests/data/` 基线 |
| 新增测试 | `tests/test_integration_fixes.py` | 15 个回归单元用例，防止 P1–P4 被改回 |
| 新增工具 | `tests/build_integration_report.py` | 根据两次结果 JSON 生成本报告 |
| 报告产物 | `reports/integration_test_results_baseline.json`、`reports/integration_test_results_final.json` | 两次测试的逐项原始结果 |
| 报告产物 | `reports/integration_test_test.*`、`reports/integration_test_formal.*`（各 6 张 PNG + JSON + MD） | 修复后 A1、A2 用例的真实产出 |

**未改动**：正式数据目录 `data/`、`tests/fixtures/`、`knowledge/*.json`、`scripts/register_lost.py`、`scripts/register_found.py`、`scripts/analyze_items.py`、analyze-items 技能、专家提示词 `liyuanfinder.md`。

## 九、如何复现

修复后测试与单元测试：

```bash
cd D:/LiyuanFinder
python -m unittest discover -s tests
python tests/integration_cli_check.py final
```

修复前基线（用备份中的原始脚本与原始技能文档副本，结果写入副本自己的 reports/）：

```bash
cd D:/LiyuanFinder
OLD=.workbuddy/backup/integration_test_20261126/old_tree; BK=.workbuddy/backup/integration_test_20261126
mkdir -p $OLD/scripts $OLD/knowledge $OLD/data $OLD/images
cp $BK/scripts/*.py scripts/register_lost.py scripts/register_found.py scripts/analyze_items.py scripts/__init__.py $OLD/scripts/
cp knowledge/*.json $OLD/knowledge/ && cp images/mock_item.png $OLD/images/
LIYUAN_TEST_PROJECT_ROOT="D:/LiyuanFinder/$OLD" LIYUAN_TEST_SKILL_ROOT="D:/LiyuanFinder/$BK/skills" \
    python tests/integration_cli_check.py baseline
cp $OLD/reports/integration_test_results_baseline.json reports/ && rm -rf $OLD
```

重新生成本报告：`python tests/build_integration_report.py`。

---

本报告基于 `data_mode: test` 的模拟数据与项目脚本的真实输出，**不代表深圳大学真实失物情况**；本系统为课程演示原型，不是深圳大学官方失物招领系统。
