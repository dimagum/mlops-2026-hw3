"""CLI клиент агента: chat, remember, forget, memory, confirm."""
import argparse
import hashlib
import json
import os

import httpx

BASE = os.environ.get("AGENT_BASE_URL", "http://localhost:8000")


def _headers(user: str) -> dict:
    return {"Authorization": f"Bearer {os.environ['TOKEN_' + user.upper()]}"}


def chat(user: str, dialog: str, text: str, key: str) -> None:
    """Отправляет сообщение и печатает поток SSE."""
    with httpx.Client(base_url=BASE, timeout=180) as c:
        with c.stream("POST", "/v1/chat",
                      json={"dialog_id": dialog, "text": text, "idempotency_key": key},
                      headers=_headers(user)) as r:
            if r.status_code != 200:
                r.read()
                print(r.status_code, r.text)
                return
            event = None
            for line in r.iter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    data = json.loads(line[6:])
                    if event == "text":
                        print(data["delta"], end="", flush=True)
                    elif event == "proposal":
                        print(f"\n[proposal] {data['proposal_id']}: "
                              f"{json.dumps(data['content'], ensure_ascii=False)}")
                    elif event == "start":
                        print(f"[start] request={data['request_id']}")
                    elif event == "finish":
                        print(f"\n[finish] {data['status']} request={data['request_id']}")


def main() -> None:
    """Разбирает команды CLI."""
    parser = argparse.ArgumentParser(prog="nimbus.client")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("chat")
    p.add_argument("user")
    p.add_argument("dialog")
    p.add_argument("text")
    p.add_argument("--key", default=None)
    p = sub.add_parser("remember")
    p.add_argument("user")
    p.add_argument("key")
    p.add_argument("value")
    p = sub.add_parser("forget")
    p.add_argument("user")
    p.add_argument("key")
    p = sub.add_parser("memory")
    p.add_argument("user")
    p = sub.add_parser("confirm")
    p.add_argument("user")
    p.add_argument("proposal_id")
    p.add_argument("--key", required=True)
    args = parser.parse_args()
    if args.cmd == "chat":
        key = args.key or "cli-" + hashlib.sha256(
            (args.dialog + args.text).encode("utf-8")).hexdigest()[:16]
        chat(args.user, args.dialog, args.text, key)
    elif args.cmd == "remember":
        r = httpx.post(BASE + "/v1/memory", json={"key": args.key, "value": args.value},
                       headers=_headers(args.user), timeout=60)
        print(r.status_code, r.text)
    elif args.cmd == "forget":
        r = httpx.delete(BASE + f"/v1/memory/{args.key}", headers=_headers(args.user), timeout=30)
        print(r.status_code, r.text)
    elif args.cmd == "memory":
        r = httpx.get(BASE + "/v1/memory", headers=_headers(args.user), timeout=30)
        print(r.status_code, r.text)
    elif args.cmd == "confirm":
        r = httpx.post(BASE + "/v1/confirm",
                       json={"proposal_id": args.proposal_id, "key": args.key},
                       headers=_headers(args.user), timeout=60)
        print(r.status_code, r.text)


if __name__ == "__main__":
    main()
