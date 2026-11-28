"""DeepSeek API 接入自检脚本。

运行方式：
    python test_api.py                 # 检查配置与连通性
    python test_api.py --extract       # 测试结构化信息提取
    python test_api.py --image <路径>  # 测试图片理解

不打印 API Key；所有密钥仅从环境变量 / .env 读取。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR / "scripts"))

import llm  # noqa: E402


def _mask(value: str) -> str:
    if not value:
        return "(未配置)"
    return value[:4] + "..." + value[-4:] if len(value) > 8 else "***"


def check_config() -> dict:
    llm._load_dotenv()
    import os

    key = os.environ.get("DEEPSEEK_API_KEY", "")
    return {
        "available": llm.llm_available(),
        "model": llm._model(),
        "base_url": os.environ.get("LLM_BASE_URL", llm.DEFAULT_BASE_URL),
        "api_key": _mask(key),
        "rate_limit_per_minute": llm.RATE_LIMIT_PER_MINUTE,
        "global_call_limit": llm.GLOBAL_CALL_LIMIT,
        "error": llm._lazy_client_error,
    }


def test_extract() -> dict:
    if not llm.llm_available():
        return {"ok": False, "reason": "LLM 未配置，跳过提取测试"}
    sample = "2026年11月28日15:00在粤海校区图书馆三楼丢失一部黑色华为手机，带蓝色保护壳。"
    result = llm.extract_item(sample, kind="lost")
    return {"ok": True, "input": sample, "extracted": result}


def test_image(image_path: str) -> dict:
    if not llm.llm_available():
        return {"ok": False, "reason": "LLM 未配置，跳过图片理解测试"}
    description = llm.describe_image(image_path)
    return {"ok": bool(description), "image": image_path, "description": description}


def main() -> int:
    parser = argparse.ArgumentParser(description="DeepSeek API 接入自检")
    parser.add_argument("--extract", action="store_true", help="测试结构化信息提取")
    parser.add_argument("--image", help="测试图片理解（传入项目内图片路径）")
    args = parser.parse_args()

    config = check_config()
    print("=== 配置状态 ===")
    print(json.dumps(config, ensure_ascii=False, indent=2))

    if args.extract:
        print("\n=== 结构化提取测试 ===")
        print(json.dumps(test_extract(), ensure_ascii=False, indent=2))
    if args.image:
        print("\n=== 图片理解测试 ===")
        print(json.dumps(test_image(args.image), ensure_ascii=False, indent=2))
    if not (args.extract or args.image):
        print("\n提示：使用 --extract 测试提取、--image <路径> 测试图片理解。")

    print("\n=== 用量统计 ===")
    print(json.dumps(llm.usage(), ensure_ascii=False, indent=2))
    return 0 if config["available"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
