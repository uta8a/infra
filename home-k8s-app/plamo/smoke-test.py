#!/usr/bin/env python3
"""PLaMo OpenAI互換APIの認証、モデル一覧、英日・日英翻訳を確認する。"""
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


BASE_URL = os.environ.get("PLAMO_BASE_URL", "").rstrip("/")
API_KEY = os.environ.get("PLAMO_API_KEY", "")
MODEL = os.environ.get("TRANSLATION_MODEL", "plamo-3-translate")


def request(path, payload=None, api_key=API_KEY):
    body = None if payload is None else json.dumps(payload).encode()
    headers = {"Authorization": f"Bearer {api_key}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request(BASE_URL + path, data=body, headers=headers), timeout=180) as response:
        return response.status, json.load(response)


def translate(text, target_lang):
    _, result = request("/chat/completions", {
        "model": MODEL,
        "messages": [{"role": "user", "content": text}],
        "chat_template_kwargs": {"target_lang": target_lang},
        "temperature": 0,
        "max_tokens": 256,
        "stop": ["<|plamo:tag|>", "<|plamo:bos|>"],
    })
    output = result["choices"][0]["message"]["content"].strip()
    if not output:
        raise RuntimeError("translation is empty")
    return output


def main():
    if not BASE_URL or not API_KEY:
        raise SystemExit("PLAMO_BASE_URL and PLAMO_API_KEY are required")
    try:
        request("/models", api_key="invalid-smoke-test-key")
    except HTTPError as error:
        if error.code not in (401, 403):
            raise
    else:
        raise RuntimeError("invalid API key was accepted")

    _, models = request("/models")
    if MODEL not in {item["id"] for item in models["data"]}:
        raise RuntimeError(f"model {MODEL!r} is absent from /models")
    en_ja = translate("The deployment completed without downtime.", "ja")
    ja_en = translate("デプロイは停止時間なしで完了しました。", "en")
    print(json.dumps({"models": [MODEL], "en_ja": en_ja, "ja_en": ja_en}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (HTTPError, KeyError, TimeoutError, RuntimeError) as error:
        print(f"smoke test failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
