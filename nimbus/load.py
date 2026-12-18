"""Нагрузочный прогон: прогрев и измеряемые запросы через SSE."""
import argparse
import asyncio
import json
import statistics
import time
import uuid
from pathlib import Path

import httpx

from nimbus.config import ROOT, set_preset

BASE = "http://localhost:8000"
_MIX = [
    ("alice", "Какой максимальный размер одного файла на тарифе Team?"),
    ("boris", "Сейчас есть сбой загрузки в нашей организации?"),
    ("alice", "Проверь мой фактический тариф."),
    ("boris", "Сколько дней хранится корзина на Business?"),
]


async def _one(client: httpx.AsyncClient, user: str, text: str) -> dict:
    import os
    headers = {"Authorization": f"Bearer {os.environ['TOKEN_' + user.upper()]}"}
    started = time.monotonic()
    ttft = None
    status = "error"
    try:
        async with client.stream("POST", "/v1/chat", json={
                "dialog_id": f"load-{uuid.uuid4()}", "text": text,
                "idempotency_key": str(uuid.uuid4())}, headers=headers) as r:
            if r.status_code != 200:
                await r.aread()
                return {"error": f"http {r.status_code}", "duration_ms": int((time.monotonic() - started) * 1000)}
            event = None
            async for line in r.aiter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    data = json.loads(line[6:])
                    if event == "text" and ttft is None and data["delta"].strip():
                        ttft = int((time.monotonic() - started) * 1000)
                    elif event == "finish":
                        status = data["status"]
    except Exception as exc:
        return {"error": str(exc), "duration_ms": int((time.monotonic() - started) * 1000)}
    return {"status": status, "ttft_ms": ttft,
            "duration_ms": int((time.monotonic() - started) * 1000)}


async def run(concurrency: int, config_name: str) -> dict:
    set_preset(config_name)
    sem = asyncio.Semaphore(concurrency)

    async def guarded(user, text):
        async with sem:
            return await _one(client, user, text)

    async with httpx.AsyncClient(base_url=BASE, timeout=httpx.Timeout(180.0)) as client:
        for i in range(2):
            await _one(client, *_MIX[i % len(_MIX)])
        tasks = [guarded(*_MIX[i % len(_MIX)]) for i in range(10)]
        rows = await asyncio.gather(*tasks)
    ok = [r for r in rows if "error" not in r and r.get("status") == "completed"]
    ttfts = [r["ttft_ms"] for r in ok if r["ttft_ms"] is not None]
    durations = [r["duration_ms"] for r in ok]
    summary = {
        "config": config_name, "concurrency": concurrency, "requests": len(rows),
        "errors": len(rows) - len(ok),
        "error_rate": round((len(rows) - len(ok)) / len(rows), 3),
        "ttft_median_ms": int(statistics.median(ttfts)) if ttfts else None,
        "duration_median_ms": int(statistics.median(durations)) if durations else None,
    }
    out = {"summary": summary, "requests": rows}
    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)
    (results_dir / f"load_{config_name}_c{concurrency}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return out


def main() -> None:
    """Запускает нагрузочный прогон."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="baseline")
    parser.add_argument("--concurrency", type=int, default=1)
    args = parser.parse_args()
    asyncio.run(run(args.concurrency, args.config))


if __name__ == "__main__":
    main()
