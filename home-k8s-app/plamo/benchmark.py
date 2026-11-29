#!/usr/bin/env python3
"""PLaMo APIの再現可能な逐次翻訳ベンチマーク。"""
import json
import os
import statistics
import time
from urllib.request import Request, urlopen


BASE_URL = os.environ.get("PLAMO_BASE_URL", "").rstrip("/")
API_KEY = os.environ.get("PLAMO_API_KEY", "")
MODEL = os.environ.get("TRANSLATION_MODEL", "plamo-3-translate")
CASES = {
    "short": "A rolling update replaces application instances gradually while keeping the service available.",
    "paragraphs": (
        "A controller continuously compares the desired state with the observed state. "
        "When the two differ, it takes actions that move the system toward the declaration.\n\n"
        "This reconciliation loop makes transient failures recoverable. Operators still need "
        "clear ownership boundaries, bounded retries, and observable failure signals."
    ),
    "article": "\n\n".join([
        "Distributed systems fail in partial and sometimes surprising ways. A timeout does not prove "
        "that an operation failed; it only proves that the caller did not observe a response in time.",
        "Safe retry behavior therefore starts with an explicit idempotency contract. The server records "
        "a stable request identifier and returns the prior result when the same operation is submitted again.",
        "Queues help separate ingestion from processing, but they do not remove failure. Consumers should "
        "checkpoint durable progress only after output is committed and should expose dead-lettered work.",
        "Operational readiness depends on measurements. Track queue age, throughput, error classes, retry "
        "counts, and resource saturation, then test recovery with realistic payloads before an incident.",
    ]),
}


def call(text, source_lang, target_lang):
    payload = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": text}],
        "chat_template_kwargs": {"source_lang": source_lang, "target_lang": target_lang},
        "temperature": 0,
        "max_tokens": 4096,
        "stop": ["<|plamo:tag|>", "<|plamo:bos|>"],
    }).encode()
    start = time.monotonic()
    with urlopen(Request(
        BASE_URL + "/chat/completions", data=payload,
        headers={"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"},
    ), timeout=900) as response:
        result = json.load(response)
    elapsed = time.monotonic() - start
    usage = result.get("usage", {})
    output = result["choices"][0]["message"]["content"]
    completion_tokens = usage.get("completion_tokens")
    return {
        "seconds": round(elapsed, 3),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": completion_tokens,
        "tokens_per_second": round(completion_tokens / elapsed, 3) if completion_tokens else None,
        "finish_reason": result["choices"][0].get("finish_reason"),
        "output_characters": len(output),
        "empty": not output.strip(),
        "output": output,
    }


def main():
    if not BASE_URL or not API_KEY:
        raise SystemExit("PLAMO_BASE_URL and PLAMO_API_KEY are required")
    results = {name: call(text, "en", "ja") for name, text in CASES.items()}
    results["ja_en"] = call("障害からの復旧手順は、平常時に繰り返し検証する必要があります。", "ja", "en")
    latencies = [item["seconds"] for item in results.values()]
    report = {
        "model": MODEL,
        "sequential_requests": len(results),
        "latency_seconds": {
            "mean": round(statistics.mean(latencies), 3),
            "max": max(latencies),
        },
        "cases": results,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
