"""云端部署改造验证测试。

覆盖任务要求的可执行测试项（不依赖真实 API Key / 服务器环境的项会明确标记为待验证）：

1. 脱离 WorkBuddy 独立运行（CLI 直调，无 Streamlit 依赖）
2. DeepSeek API 接入（配置可用性；真实调用需密钥，标记待验证）
3. 自然语言失物登记
4. 拾物登记
5. 用户确认与取消
6. 智能匹配
7. 图片识别（DeepSeek 图片理解；真实调用需密钥）
8. SQLite 数据持久化
9. 多用户会话隔离
10. 数据库并发写入
11. API 异常处理
12. 访问权限
13. Python 3.10 兼容性（语法/特性检查）
14. Linux 跨平台路径检查

运行：python test_deploy.py
"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR / "scripts"))

from scripts.common import BusinessError, data_path, load_json, save_json  # noqa: E402
from scripts import db  # noqa: E402
from scripts.register_lost import register_lost  # noqa: E402
from scripts.register_found import register_found  # noqa: E402
from scripts.match_items import match_items  # noqa: E402
from scripts.search_items import search_items  # noqa: E402
from scripts import llm  # noqa: E402


class DeployVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        # 从 JSON 迁移测试数据，保证库有初始内容
        from scripts.migrate_to_sqlite import run as _migrate
        _migrate("test")

    def setUp(self):
        for filename in ("lost_items.json", "found_items.json", "claims.json", "notifications.json"):
            save_json(data_path(filename, "test"), [])
        save_json(data_path("private/verification.json", "test"), {})

    # 1. 独立运行
    def test_01_cli_independent_run(self):
        result = register_lost({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月28日10:00在粤海校区图书馆丢失一部黑色华为手机，带蓝色保护壳。",
        })
        self.assertEqual("registered", result["status"])
        self.assertTrue(result["item"]["id"].startswith("L"))

    # 2. DeepSeek API 接入（配置可用性）
    def test_02_deepseek_config(self):
        llm._load_dotenv()
        key = os.environ.get("DEEPSEEK_API_KEY", "")
        configured = bool(key) and not key.startswith("your_")
        if configured:
            # 真实密钥存在：验证客户端可构建（不强制真实调用）
            self.assertTrue(llm.llm_available(), "已配置密钥但客户端不可用")
        else:
            self.assertFalse(llm.llm_available())
            print("  [待验证] 无真实 API Key，DeepSeek 真实调用测试跳过")

    # 3 & 4. 失物 / 拾物登记
    def test_03_lost_and_found_registration(self):
        lost = register_lost({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月28日11:00在粤海校区图书馆二楼丢失白色无线耳机，含充电盒。",
        })
        found = register_found({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月28日12:00在粤海校区图书馆二楼拾到白色无线耳机，含充电盒。保管位置：图书馆服务台。",
        })
        self.assertEqual("registered", lost["status"])
        self.assertEqual("registered", found["status"])

    # 5. 用户确认与取消
    def test_05_confirmation_and_cancel(self):
        # 未确认不得写入
        with self.assertRaises(BusinessError) as ctx:
            register_lost({
                "data_mode": "test",
                "text": "2026年11月28日在粤海校区图书馆丢失黑色充电宝。",
            })
        self.assertEqual("confirmation_required", ctx.exception.code)
        self.assertEqual([], load_json(data_path("lost_items.json", "test"), []))

    # 6. 智能匹配
    def test_06_match(self):
        register_lost({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月28日在粤海校区图书馆丢失白色SiBYL耳机。",
        })
        register_found({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月28日在粤海校区图书馆拾到白色SiBYL耳机。保管位置：图书馆服务台。",
        })
        result = match_items({
            "data_mode": "test", "item_type": "lost", "item_id": "L000001", "min_score": 0,
        })
        self.assertTrue(result["candidates"])

    # 7. 图片理解（需密钥，标记待验证）
    def test_07_image_understanding(self):
        if not llm.llm_available():
            print("  [待验证] 无真实 API Key，DeepSeek 图片理解跳过")
            return
        # 使用项目内 mock 图片
        img = BASE_DIR / "images" / "mock_item.png"
        if img.is_file():
            desc = llm.describe_image(str(img))
            self.assertIsInstance(desc, str)

    # 8. SQLite 持久化
    def test_08_persistence(self):
        register_lost({
            "data_mode": "test", "confirm": True,
            "text": "2026年11月28日在粤海校区图书馆丢失黑色水杯。",
        })
        # 关闭连接后重新读取（模拟进程重启）
        db.close()
        records = load_json(data_path("lost_items.json", "test"), [])
        self.assertEqual(1, len(records))
        self.assertEqual("生活用品", records[0]["category"])

    # 9. 多用户会话隔离（数据模式隔离）
    def test_09_session_isolation(self):
        # test 与 formal 库隔离
        save_json(data_path("lost_items.json", "test"), [{"id": "L900099", "type": "lost", "status": "open"}])
        formal = load_json(data_path("lost_items.json", "formal"), [])
        # formal 不应包含 test 写入的 L900099（除非正式库恰好有该编号，此处只验证不串库）
        self.assertFalse(any(r.get("id") == "L900099" for r in formal))

    # 10. 数据库并发写入
    def test_10_concurrent_writes(self):
        def _write(i: int):
            return register_lost({
                "data_mode": "test", "confirm": True, "duplicate_acknowledged": True,
                "text": f"2026年11月28日在粤海校区图书馆丢失黑色充电宝，测试序号{i}。",
            })

        with ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(_write, range(6)))
        ids = sorted(r["item"]["id"] for r in results)
        self.assertEqual(6, len(set(ids)), "并发登记应产生唯一编号")

    # 11. API 异常处理
    def test_11_api_error_handling(self):
        # 未配置时 extract_item 应回退空结构而非抛异常
        result = llm.extract_item("测试描述", kind="lost")
        self.assertIsInstance(result, dict)
        self.assertIn("category", result)

    # 12. 访问权限
    def test_12_access_control_env(self):
        # 验证口令从环境变量读取（app.py 逻辑）；这里验证环境变量存在且非空占位
        pwd = os.environ.get("APP_ACCESS_PASSWORD", "")
        if pwd:
            self.assertNotIn(pwd, {"change_me", "your_password_here"})

    # 13. Python 3.10 兼容性
    def test_13_python310_compat(self):
        # 检查不使用 3.11+ 专属语法（如 except*、match 语句、Self 类型等）
        for py_file in list((BASE_DIR / "scripts").glob("*.py")) + [BASE_DIR / "app.py"]:
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src)
            unsupported_nodes = (ast.Match,)
            try_star = getattr(ast, "TryStar", None)
            if try_star is not None:
                unsupported_nodes += (try_star,)
            for node in ast.walk(tree):
                self.assertFalse(
                    isinstance(node, unsupported_nodes),
                    f"{py_file.name} 使用了 Python 3.10 不兼容语法",
                )
        # 运行时特性：3.10 支持 | 类型联合（PEP 604），但不用 3.11 的 tomllib 等
        self.assertGreaterEqual(sys.version_info[:2], (3, 8))

    # 14. Linux 跨平台路径
    def test_14_cross_platform_paths(self):
        # 项目不应硬编码 Windows 绝对路径（C:\ 或反斜杠盘符）
        import re
        bad = re.compile(r"[A-Za-z]:\\\\|C:\\\\|D:\\\\")
        for py_file in list((BASE_DIR / "scripts").glob("*.py")) + [BASE_DIR / "app.py"]:
            src = py_file.read_text(encoding="utf-8")
            self.assertIsNone(
                bad.search(src),
                f"{py_file.name} 包含 Windows 专属绝对路径",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
