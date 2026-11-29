# 荔园寻物通 · 部署文档（DEPLOY.md）

面向腾讯云轻量应用服务器（Ubuntu 22.04 / 2核2GB / 3Mbps）的生产部署指南。

## 1. 环境要求

| 项 | 值 |
|---|---|
| 操作系统 | Ubuntu 22.04 LTS |
| Python | 3.10（优先）|
| 网页框架 | Streamlit |
| 端口 | 8501 |
| 数据库 | SQLite（WAL 模式，唯一生产业务数据源）|
| 大模型 | DeepSeek 官方 API（deepseek-flash）|
| 后台运行 | systemd |
| 部署目录 | /home/ubuntu/liyuan-finder |

> 本地大模型依赖（torch / sentence-transformers / transformers）已在 requirements.txt 中移除。
> 文本语义与图片理解由 DeepSeek API 承担，本地保留确定性匹配算法。

## 2. 上传与准备

```bash
# 1) 上传部署包（本地打包，见文末）
scp liyuan-finder.zip ubuntu@<服务器IP>:/home/ubuntu/

# 2) 解压
cd /home/ubuntu && unzip liyuan-finder.zip -d liyuan-finder
cd liyuan-finder
```

## 3. 安装依赖（Python 3.10 虚拟环境）

```bash
sudo apt update
sudo apt install -y python3.10 python3.10-venv python3-pip

# 创建虚拟环境
python3.10 -m venv .venv
source .venv/bin/activate

# 安装依赖
pip install --upgrade pip
pip install -r requirements.txt
```

## 4. 配置环境变量（API Key 与访问口令）

```bash
# 复制示例配置并填入真实值（严禁把 .env 提交到版本库）
cp .env.example .env
nano .env
```

`.env` 至少包含：

```
DEEPSEEK_API_KEY=<你的真实密钥>
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
APP_ACCESS_PASSWORD=<强口令>
STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
AGENT_MAX_STEPS=6
AGENT_MAX_HISTORY_MESSAGES=20
AGENT_MAX_OUTPUT_TOKENS=1200
CLAIM_HANDOVER_LOCATION=<人工核验与线下交接地点>
```

> 密钥只写在服务器上的 `.env`（已被 .gitignore 排除），不写入代码、日志或部署包。

## 5. 初始化数据库（幂等）

```bash
# 初始化 SQLite 库（建表，幂等）
python scripts/init_db.py

# 迁移已有 JSON 数据到 SQLite（幂等，可重复执行）
python scripts/migrate_to_sqlite.py
```

迁移后 **SQLite 是唯一生产业务数据源**；`data/*.json` 保留为只读参考，业务读写全部走 SQLite。

## 6. 启动方式

启动后默认进入“智能助手”页。助手使用 DeepSeek Function Calling 调用项目内白名单业务工具；
登记和认领只会先生成确认卡片，用户点击确认后才写入 SQLite。聊天记录仅保存在当前
Streamlit 浏览器会话，刷新或服务重启后不会恢复。

### 6.1 本地 / 前台快速启动

```bash
source .venv/bin/activate
streamlit run app.py --server.port 8501 --server.address 0.0.0.0 --server.headless true
```

浏览器访问 `http://<服务器IP>:8501`，输入共享测试口令进入。

### 6.2 systemd 后台运行（推荐）

```bash
sudo cp liyuan-finder.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now liyuan-finder

# 查看状态与日志
sudo systemctl status liyuan-finder
journalctl -u liyuan-finder -f
```

## 7. 安全组 / 防火墙（腾讯云控制台）

在腾讯云轻量应用服务器「防火墙」中放行 TCP 8501 端口（建议仅对课堂测试网段开放，避免公网暴露管理功能）。

```bash
# 服务器本地防火墙（如启用 ufw）
sudo ufw allow 8501/tcp
```

## 8. 访问控制

- 课堂测试口令从 `APP_ACCESS_PASSWORD` 读取，未通过验证的用户无法进入页面，也不会触发大模型调用或数据库写入。
- 认领审核、交接等管理功能默认不向公网开放，必须持线下发放的员工令牌（见 `claim_review.py`）。
- 普通用户页面只展示当前浏览器会话自行提交的认领申请；正式接入统一身份认证后应改为按账号查询。
- 拾物没有私有验证特征时仍可提交人工核验申请，页面展示 `CLAIM_HANDOVER_LOCATION`。

## 9. 数据库备份与恢复

```bash
# 在线备份（生成一致性快照到 backups/）
python scripts/init_db.py --backup

# 恢复：停止服务后，用备份文件替换 data/liyuan.db 即可（保留 -wal/-shm 时先停止服务）
```

## 10. API 自检

```bash
source .venv/bin/activate
python test_api.py                 # 检查配置与连通性
python test_api.py --extract       # 测试结构化信息提取
python test_api.py --image images/xxx.png   # 测试图片理解
```

## 11. 常见问题排查

| 现象 | 原因与解决 |
|---|---|
| `llm_not_configured` | `.env` 未配置 `DEEPSEEK_API_KEY`，或密钥为占位符 `your_api_key_here` |
| 智能助手显示不可用 | 检查 DeepSeek 配置、调用限额与网络；可继续使用原登记、查询、匹配页面 |
| `agent_max_steps_reached` | 单轮请求过于复杂或模型重复规划；缩小请求范围后重试 |
| 端口无法访问 | 腾讯云防火墙未放行 8501；或 `--server.address` 未设为 0.0.0.0 |
| `database is locked` | SQLite 并发写冲突，已启用 WAL + busy_timeout=5000ms；如频繁出现请降低并发 |
| systemd 起不来 | `journalctl -u liyuan-finder -n 50` 查看堆栈；检查虚拟环境路径与 `.env` 权限 |
| 图片理解失败 | DeepSeek 未配置，或图片超过 10 MiB / 非 jpg/png/webp 格式 |
| 内存不足 | 已移除本地大模型；若仍紧张，减少 `--server.maxUploadSize` 或限制会话数 |

## 12. 本地打包（生成部署压缩包）

在本地项目根目录执行：

```bash
python scripts/backup_project.py --label deploy   # 或使用下方命令自行打包
```

打包时 **务必排除**：`.env`、`.venv/`、`data/*.db`、`backups/`、`.cache/`、`reports/`（可选）、真实图片（可选）。
部署包只保留必要代码、配置示例与模拟测试数据。

## 13. 更新与回滚

```bash
# 更新：备份旧库 → 替换代码 → 重启
python scripts/init_db.py --backup
sudo systemctl restart liyuan-finder

# 回滚：git checkout 或还原备份包；数据库还原见第 9 节
```
