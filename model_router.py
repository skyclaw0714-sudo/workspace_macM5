#!/usr/bin/env python3
"""模型路由腳本：依任務類型自動選擇本地模型。

分工：
  general  一般事務              → Qwen4-35B-A3B-zh-TW-MLX
  code     程式碼生成            → Qwen3.8-27B-4bit
  vision   生圖監控／搜尋／摘要  → Llama-3.2-1B-Instruct-4bit

預設透過 OpenAI 相容 API（如 LM Studio、mlx_lm.server）呼叫。
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_MODELS = {
    "general": "Qwen4-35B-A3B-zh-TW-MLX",
    "code": "Qwen3.8-27B-4bit",
    "vision": "Llama-3.2-1B-Instruct-4bit",
}

DEFAULT_BASE_URL = os.environ.get("LLM_BASE_URL", "http://localhost:1234/v1")

CODE_KEYWORDS = [
    "程式", "程式碼", "程式碼生成", "寫一個", "寫個", "函式", "函數", "函式庫",
    "除錯", "重構", "補丁", "腳本", "原始碼", "實作", "演算法", "資料庫",
    "程式設計", "程式開發", "套件", "函式庫", "套件管理",
    "code", "function", "script", "refactor", "debug", "implement",
    "python", "javascript", "typescript", "rust", "golang", "java",
    "c++", "c#", "sql", "html", "css", "regex", "api 串接",
]

VISION_KEYWORDS = [
    "監控", "影像", "影像監控", "生圖", "圖片", "圖生圖", "偵測", "辨識",
    "搜尋", "摘要", "重點整理", "條列", "歸納", "翻譯網頁",
    "monitor", "surveillance", "image", "screenshot", "search",
    "summarize", "summary", "transcribe", "caption",
]


def classify(text: str) -> str:
    lowered = text.lower()

    def count(keys):
        return sum(1 for k in keys if k in lowered)

    code_score = count(CODE_KEYWORDS)
    vision_score = count(VISION_KEYWORDS)

    if code_score or vision_score:
        if code_score >= vision_score:
            return "code"
        return "vision"
    return "general"


def load_models(args):
    models = dict(DEFAULT_MODELS)
    env_prefix = "LLM_MODEL_"
    for task, env_name in (
        ("general", env_prefix + "GENERAL"),
        ("code", env_prefix + "CODE"),
        ("vision", env_prefix + "VISION"),
    ):
        if os.environ.get(env_name):
            models[task] = os.environ[env_name]
    if args.model:
        models[args.task or classify(args.message or "")] = args.model
    return models


def chat(base_url: str, model: str, message: str, temperature: float, timeout: int) -> str:
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": message}],
        "temperature": temperature,
    }).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]
    except urllib.error.URLError as e:
        sys.exit(f"錯誤：無法連線到 {base_url}（{e.reason}）\n"
               f"請確認本地模型伺服器已啟動，或用 --base-url 指定正確位址。")
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        sys.exit(f"錯誤：API 回應格式異常（{e}）")


def main():
    parser = argparse.ArgumentParser(
        description="依任務類型自動選擇本地模型（OpenAI 相容 API）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "任務類型：\n"
            "  general  一般事務             預設模型：Qwen4-35B-A3B-zh-TW-MLX\n"
            "  code     程式碼生成           預設模型：Qwen3.8-27B-4bit\n"
            "  vision   生圖監控／搜尋／摘要  預設模型：Llama-3.2-1B-Instruct-4bit\n"
        ),
    )
    parser.add_argument("-m", "--message", help="要送給模型的訊息（或從標準輸入讀取）")
    parser.add_argument("-t", "--task", choices=list(DEFAULT_MODELS),
                        help="手動指定任務類型，不指定則自動分類")
    parser.add_argument("--model", help="強制指定模型名稱，覆寫自動路由結果")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL,
                        help=f"OpenAI 相容 API 位址（預設：{DEFAULT_BASE_URL}，"
                             f"或環境變數 LLM_BASE_URL）")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--timeout", type=int, default=120,
                        help="請求逾時秒數（預設 120）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只顯示會選哪個模型，不實際呼叫")
    parser.add_argument("--list", action="store_true", help="顯示路由表後離開")
    args = parser.parse_args()

    if args.list:
        for task, model in DEFAULT_MODELS.items():
            print(f"{task:8s} → {model}")
        return

    message = args.message
    if message is None and not sys.stdin.isatty():
        message = sys.stdin.read().strip()
    if not message:
        parser.error("請用 -m 提供訊息，或從標準輸入讀取")

    task = args.task or classify(message)
    models = load_models(args)
    model = models[task]

    if args.dry_run:
        print(f"任務類型：{task}")
        print(f"選擇模型：{model}")
        print(f"API 位址：{args.base_url}")
        return

    print(chat(args.base_url, model, message, args.temperature, args.timeout))


if __name__ == "__main__":
    main()