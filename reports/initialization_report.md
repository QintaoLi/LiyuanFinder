# 荔园寻物通项目初始化报告

## 一、初始化结论

- 初始化时间：2026-11-26（UTC+8）。
- 项目位置：`D:/LiyuanFinder`。
- 环境：Windows，Python 3.14.3，Matplotlib 3.11.2。
- 状态：核心程序、知识库、正式/测试数据隔离、模拟样本、自动化测试、统计图与使用文档均已完成。
- 正式数据：`data/` 中失物、拾物、认领和通知均为空，未写入模拟业务记录。
- 演示数据：`tests/data/` 保留 3 条失物、3 条拾物和 2 条待人工核查通知，全部标注为模拟数据。

## 二、交付文件

### 数据与知识库

- `data/lost_items.json`
- `data/found_items.json`
- `data/claims.json`
- `data/private/verification.json`
- `data/notifications.json`
- `knowledge/campus_locations.json`
- `knowledge/item_categories.json`
- `knowledge/lost_found_rules.md`

### Python 程序

- `scripts/common.py`：项目路径限制、文件锁、原子写入、JSON CLI、自然语言提取、公开字段过滤。
- `scripts/register_lost.py`：失物提取、校验、追问和登记。
- `scripts/register_found.py`：文字/图片辅助拾物登记。
- `scripts/match_items.py`：类别、颜色、品牌、地点、时间、描述六维加权匹配。
- `scripts/search_items.py`：自然语言、模糊和组合查询。
- `scripts/verify_claim.py`：隐藏特征辅助验证，认领始终待人工审核。
- `scripts/auto_match.py`：历史记录主动匹配和通知去重。
- `scripts/analyze_items.py`：统计分析与 Matplotlib 图表。
- `scripts/__init__.py`。

### 测试与演示

- `tests/test_liyuanfinder.py`：14 项自动化测试。
- `tests/fixtures/mock_records.json`：明确标注的模拟输入样本。
- `tests/fixtures/search_input.json`：JSON 文件查询参数示例。
- `tests/data/`：独立测试业务数据及私有验证数据。
- `images/mock_item.png`：1×1 像素非敏感格式测试图。
- `reports/mock_unit_test.png`、`reports/mock_unit_test.json`：测试生成的统计结果。
- `reports/mock_campus_analysis.png`、`reports/mock_campus_analysis.json`：6 条模拟记录的演示统计结果。

### 项目文档与依赖

- `requirements.txt`
- `README.md`
- `reports/initialization_report.md`

## 三、实际执行结果

1. 完成 Python 和 Matplotlib 环境检查。
2. 创建全部指定目录与数据文件。
3. 运行 `python -m compileall -q scripts tests`，语法编译检查通过。
4. 首轮运行发现 4 项失败：测试类初始化错误、通用地点校区推断、短关键词相关度及两处测试预期问题。
5. 修复后运行 `python -m unittest discover -s tests -v`：**14/14 通过，0 失败，0 错误**；最终回归耗时约 3.99 秒。
6. 额外实测 JSON 命令行查询与匹配：模拟失物 `L000001` 和拾物 `F000001` 得分 **97.34**，输出明确标注不认定归属。
7. 已检查 PNG：中文正常，类别、地点、时段和校区四个子图完整。

## 四、安全验证

- 未提供 `confirm: true` 时业务写入被拒绝。
- 6 线程并发登记产生 `L000001`–`L000006`，编号唯一且 JSON 完整。
- 损坏 JSON 会停止读写，不会被默认空数组覆盖。
- 路径穿越、项目外图片、疑似手机号/身份证号描述会被拒绝。
- 查询和匹配结果不包含联系方式、验证答案或私有字段。
- 认领记录不保存答案原文，不自动批准认领。
- 主动通知按失物—拾物组合去重，状态为待人工审核。
- 所有测试写操作仅针对 `tests/data/`，正式目录保持为空。

## 五、尚未解决的问题与使用边界

1. 自然语言理解采用本地确定性规则，复杂指代、同义表达和自由对话能力有限。
2. 图片登记未实现视觉识别，必须配合人工文字描述。
3. 文件锁不保证跨机器网络文件系统的一致性。
4. 未实现用户认证、角色权限、站外消息推送、人工审核界面和真实归还闭环。
5. 本地 JSON 原型不适合大量并发或生产部署；实际使用需数据库、权限控制和隐私审计。
